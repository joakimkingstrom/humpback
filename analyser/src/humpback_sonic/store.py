"""The results file: one SQLite database, laid out for anything to read (see FORMAT.md).

Records belong to the audio (`audio_id`), not to a file: a file that's renamed, moved or
retagged is recognised again, and two copies of the same audio share one record.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from humpback_sonic.mel import Floats

# 2: `vectors` holds a set of numbers for every model a track was analysed by (its key takes
# in the model), so a newer model's numbers don't replace an older one's.
FORMAT = 2
# Raised whenever the numbers an analysis gives would change (a model, a measurement): tracks
# analysed with an older one are analysed again.
ANALYSIS_VERSION = 1
# The tidying done to results already in a file (Store._tidy), with nothing analysed again.
# Tidying, and measures added to tracks analysed before (Store.put_measures), raise the file's
# `revision` in `meta`: a reader that keeps a copy takes it as a sign to read them again.
REVISION = 1

# Discogs's "K-pop" is what the styles model calls modern chart pop in any language (it gave it
# to Lady Gaga, Robyn and Taylor Swift), so that's what it's stored as: (the name kept, the
# model's).
MODERN_POP = ("Pop---Modern Pop", "Pop---K-pop")
# A file with no sound in it at all (a video cover): remembered, so it isn't opened again, and
# not counted among the files that couldn't be read.
NOT_AUDIO = "not audio"

# How much of a track an analysis heard (see humpback_sonic.analyse): each level gives everything
# the one before it does, so a track analysed at one needn't be done again for a lower one.
LEVELS = ("quick", "good", "thorough")


def at_least(level: str) -> tuple[str, ...]:
    """The levels that are as good as this one, or better."""
    return LEVELS[LEVELS.index(level) :]


_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tracks (
    audio_id TEXT PRIMARY KEY,
    duration_s REAL NOT NULL,
    sample_rate INTEGER NOT NULL,
    channels INTEGER NOT NULL,
    codec TEXT NOT NULL,
    truncated INTEGER NOT NULL DEFAULT 0,
    recording_mbid TEXT,
    track_mbid TEXT,
    release_mbid TEXT,
    acoustid TEXT,
    analysis_version INTEGER NOT NULL,
    analysed_at TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'thorough'
);
CREATE INDEX IF NOT EXISTS tracks_recording ON tracks (recording_mbid);
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    audio_id TEXT NOT NULL REFERENCES tracks (audio_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS files_audio ON files (audio_id);
CREATE TABLE IF NOT EXISTS measures (
    audio_id TEXT NOT NULL REFERENCES tracks (audio_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value REAL,
    text TEXT,
    PRIMARY KEY (audio_id, name)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS measures_name ON measures (name, value);
CREATE TABLE IF NOT EXISTS styles (
    audio_id TEXT NOT NULL REFERENCES tracks (audio_id) ON DELETE CASCADE,
    style TEXT NOT NULL,
    score REAL NOT NULL,
    PRIMARY KEY (audio_id, style)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS vectors (
    audio_id TEXT NOT NULL REFERENCES tracks (audio_id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    model TEXT NOT NULL,
    dims INTEGER NOT NULL,
    rows INTEGER NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (audio_id, kind, model)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS words (
    name TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    phrase TEXT NOT NULL,
    model TEXT NOT NULL,
    dims INTEGER NOT NULL,
    data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS same_audio (
    packets_id TEXT PRIMARY KEY,
    audio_id TEXT NOT NULL REFERENCES tracks (audio_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS failures (
    path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    error TEXT NOT NULL,
    at TEXT NOT NULL
);
"""


@dataclass
class Analysis:
    """Everything known about one track's audio, as it goes into the file."""

    audio_id: str
    duration_s: float
    sample_rate: int
    channels: int
    codec: str
    truncated: bool = False
    recording_mbid: str | None = None
    track_mbid: str | None = None
    release_mbid: str | None = None
    acoustid: str | None = None
    measures: dict[str, float | str] = field(default_factory=dict)
    styles: list[tuple[str, float]] = field(default_factory=list)
    # kind → (model, array): one row per track, or one per ten-second window.
    vectors: dict[str, tuple[str, Floats]] = field(default_factory=dict)
    level: str = "thorough"


def _now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")


def pack(array: Floats) -> bytes:
    """Vectors are stored as little-endian 16-bit floats, row after row."""
    return np.ascontiguousarray(array, dtype="<f2").tobytes()


def unpack(data: bytes, dims: int) -> Floats:
    return np.frombuffer(data, dtype="<f2").reshape(-1, dims).astype(np.float32)


class Store:
    def __init__(self, path: Path, *, readonly: bool = False):
        self.path = path
        if readonly:
            self.db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path)
            self.db.executescript(_SCHEMA)
            # (A file from before there were levels: all of it was analysed thoroughly.)
            if "level" not in {row[1] for row in self.db.execute("PRAGMA table_info(tracks)")}:
                self.db.execute(
                    "ALTER TABLE tracks ADD COLUMN level TEXT NOT NULL DEFAULT 'thorough'"
                )
            self.db.execute(
                "INSERT OR IGNORE INTO meta VALUES ('format', ?), ('made_by', 'humpback-sonic')",
                (str(FORMAT),),
            )
            self._several_models()
            self._tidy()
            self.db.commit()
        self.db.execute("PRAGMA foreign_keys = ON")
        found = self.db.execute("SELECT value FROM meta WHERE key = 'format'").fetchone()
        if found is None or int(found[0]) > FORMAT:
            raise RuntimeError(
                f"{path}: made by a newer humpback-sonic (format {found and found[0]})"
            )

    def _several_models(self) -> None:
        """A file from before a track could have several models' numbers (format 1): the
        table is made again with the model in its key. Every row is copied as it is, once;
        it needs about the table's size in free space while it's done."""
        found = self.db.execute("SELECT value FROM meta WHERE key = 'format'").fetchone()
        if found is None or int(found[0]) >= 2:
            return
        keyed = {row[1] for row in self.db.execute("PRAGMA table_info(vectors)") if row[5]}
        if "model" not in keyed:
            self.db.executescript(
                """
                BEGIN;
                CREATE TABLE vectors_2 (
                    audio_id TEXT NOT NULL REFERENCES tracks (audio_id) ON DELETE CASCADE,
                    kind TEXT NOT NULL,
                    model TEXT NOT NULL,
                    dims INTEGER NOT NULL,
                    rows INTEGER NOT NULL,
                    data BLOB NOT NULL,
                    PRIMARY KEY (audio_id, kind, model)
                ) WITHOUT ROWID;
                INSERT INTO vectors_2 SELECT audio_id, kind, model, dims, rows, data FROM vectors;
                DROP TABLE vectors;
                ALTER TABLE vectors_2 RENAME TO vectors;
                COMMIT;
                """
            )
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('format', '2')")

    def _tidy(self) -> None:
        """Put right, where they stand, results an earlier humpback-sonic got wrong, so nothing
        has to be analysed again for them. Each is done once (`tidied` in `meta`; before
        there was one, `revision` said)."""
        found = self.db.execute(
            "SELECT value FROM meta WHERE key IN ('tidied', 'revision') "
            "ORDER BY key = 'tidied' DESC"
        ).fetchone()
        revision = int(found[0]) if found else 0
        if revision >= REVISION:
            return
        if revision < 1:
            self.db.execute("UPDATE OR REPLACE styles SET style = ? WHERE style = ?", MODERN_POP)
            self.db.execute("DELETE FROM measures WHERE name = 'bright'")
            # A tempo at either end of what's looked for was no tempo found, only the end.
            self.db.execute(
                "DELETE FROM measures WHERE name IN ('tempo_bpm', 'tempo_strength') "
                "AND audio_id IN (SELECT audio_id FROM measures WHERE name = 'tempo_bpm' "
                "AND (value >= 249.9 OR value <= 40.4))"
            )
            self.db.execute(
                "UPDATE failures SET error = ? WHERE error = 'unreadable: no audio stream'",
                (NOT_AUDIO,),
            )
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('tidied', ?)", (str(REVISION),))
        self.raise_revision()

    def raise_revision(self) -> None:
        """Results already in the file have changed where they stand: readers that keep a copy
        read them all again."""
        found = self.db.execute("SELECT value FROM meta WHERE key = 'revision'").fetchone()
        now = max(int(found[0]) + 1 if found else 0, REVISION)
        self.db.execute("INSERT OR REPLACE INTO meta VALUES ('revision', ?)", (str(now),))

    def close(self) -> None:
        self.db.close()

    # --- what's already known -------------------------------------------------------

    def known_files(self, level: str = "quick") -> dict[str, tuple[int, float]]:
        """path → (size, mtime) of every file whose audio has a current analysis, at this
        level or a better one."""
        good = at_least(level)
        rows = self.db.execute(
            "SELECT f.path, f.size, f.mtime, t.level FROM files f JOIN tracks t USING (audio_id) "
            "WHERE t.analysis_version = ?",
            (ANALYSIS_VERSION,),
        )
        return {path: (size, mtime) for path, size, mtime, at in rows if at in good}

    def linked_files(self) -> set[str]:
        """Every file that's been analysed before, whatever it looks like now."""
        return {path for (path,) in self.db.execute("SELECT path FROM files")}

    def linked(self, path: str) -> tuple[int, str] | None:
        """A file as it was when its audio was last known: (size, audio id)."""
        row = self.db.execute("SELECT size, audio_id FROM files WHERE path = ?", (path,)).fetchone()
        return (int(row[0]), str(row[1])) if row else None

    def same_audio(self, packets_id: str) -> str | None:
        """The record of audio that's known under an older identity (see `call_same`)."""
        row = self.db.execute(
            "SELECT audio_id FROM same_audio WHERE packets_id = ?", (packets_id,)
        ).fetchone()
        return str(row[0]) if row else None

    def call_same(self, packets_id: str, audio_id: str) -> None:
        """Audio with this identity is what that record is of. (An identity used to take
        in the tags after an MP3's audio, so new tags made it another: the record keeps
        the identity it has, and the audio is known by both.)"""
        self.db.execute("INSERT OR REPLACE INTO same_audio VALUES (?, ?)", (packets_id, audio_id))

    def failed_files(self, *, retry: bool = False) -> dict[str, tuple[int, float]]:
        """The files not to try again: all that failed, or with `retry` only the ones with no
        sound in them (which another try wouldn't change)."""
        rows = self.db.execute(
            "SELECT path, size, mtime FROM failures WHERE error = ? OR NOT ?", (NOT_AUDIO, retry)
        )
        return {path: (size, mtime) for path, size, mtime in rows}

    def without(self, measure: str, paths: set[str]) -> list[tuple[str, str, float]]:
        """The current analyses that have no such measure, each with one of its files among
        `paths`: (audio id, path, duration)."""
        rows = self.db.execute(
            "SELECT t.audio_id, f.path, t.duration_s FROM tracks t JOIN files f USING (audio_id) "
            "WHERE t.analysis_version = ? AND NOT EXISTS (SELECT 1 FROM measures m "
            "WHERE m.audio_id = t.audio_id AND m.name = ?) ORDER BY f.path",
            (ANALYSIS_VERSION, measure),
        )
        out: dict[str, tuple[str, str, float]] = {}
        for audio_id, path, duration in rows:
            if path in paths and audio_id not in out:
                out[audio_id] = (audio_id, path, float(duration))
        return list(out.values())

    def is_current(self, audio_id: str, level: str = "quick") -> bool:
        found = self.db.execute(
            "SELECT level FROM tracks WHERE audio_id = ? AND analysis_version = ?",
            (audio_id, ANALYSIS_VERSION),
        ).fetchone()
        return found is not None and found[0] in at_least(level)

    # --- writing --------------------------------------------------------------------

    def link(self, path: str, size: int, mtime: float, audio_id: str) -> None:
        """This file holds that (already analysed) audio."""
        self.db.execute(
            "INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?)", (path, size, mtime, audio_id)
        )
        self.db.execute("DELETE FROM failures WHERE path = ?", (path,))

    def fail(self, path: str, size: int, mtime: float, error: str) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO failures VALUES (?, ?, ?, ?, ?)",
            (path, size, mtime, error[:500], _now()),
        )

    def save(self, a: Analysis) -> None:
        db = self.db
        db.execute(
            "INSERT INTO tracks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (audio_id) DO UPDATE SET duration_s = excluded.duration_s, "
            "sample_rate = excluded.sample_rate, channels = excluded.channels, "
            "codec = excluded.codec, truncated = excluded.truncated, "
            "recording_mbid = excluded.recording_mbid, track_mbid = excluded.track_mbid, "
            "release_mbid = excluded.release_mbid, acoustid = excluded.acoustid, "
            "analysis_version = excluded.analysis_version, analysed_at = excluded.analysed_at, "
            "level = excluded.level",
            (
                a.audio_id,
                a.duration_s,
                a.sample_rate,
                a.channels,
                a.codec,
                int(a.truncated),
                a.recording_mbid,
                a.track_mbid,
                a.release_mbid,
                a.acoustid,
                ANALYSIS_VERSION,
                _now(),
                a.level,
            ),
        )
        for table in ("measures", "styles"):
            db.execute(f"DELETE FROM {table} WHERE audio_id = ?", (a.audio_id,))  # noqa: S608
        # The numbers of the models this analysis used are replaced (all their kinds: a
        # lower level has fewer). Another model's numbers for the track stay where they are.
        for model in {model for model, _ in a.vectors.values()}:
            db.execute("DELETE FROM vectors WHERE audio_id = ? AND model = ?", (a.audio_id, model))
        db.executemany(
            "INSERT INTO measures VALUES (?, ?, ?, ?)",
            [
                (
                    a.audio_id,
                    name,
                    None if isinstance(v, str) else float(v),
                    v if isinstance(v, str) else None,
                )
                for name, v in a.measures.items()
            ],
        )
        db.executemany(
            "INSERT INTO styles VALUES (?, ?, ?)", [(a.audio_id, s, v) for s, v in a.styles]
        )
        db.executemany(
            "INSERT INTO vectors VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    a.audio_id,
                    kind,
                    model,
                    array.shape[-1],
                    int(np.atleast_2d(array).shape[0]),
                    pack(array),
                )
                for kind, (model, array) in a.vectors.items()
            ],
        )

    def put_measures(self, audio_id: str, values: Mapping[str, float | str]) -> None:
        """Measures added to a track analysed before (`raise_revision` once they're in)."""
        self.db.executemany(
            "INSERT OR REPLACE INTO measures VALUES (?, ?, ?, ?)",
            [
                (
                    audio_id,
                    name,
                    None if isinstance(v, str) else float(v),
                    v if isinstance(v, str) else None,
                )
                for name, v in values.items()
            ],
        )

    def forget_missing(self, seen: set[str], under: str) -> int:
        """Drop the files under a folder that are no longer there. Their analysis stays (the
        audio may turn up again elsewhere) unless `prune` is run."""
        gone = [
            (path,)
            for (path,) in self.db.execute("SELECT path FROM files")
            if path.startswith(under) and path not in seen
        ]
        self.db.executemany("DELETE FROM files WHERE path = ?", gone)
        return len(gone)

    def prune(self) -> int:
        """Drop the analysis of audio that no file holds any more."""
        cursor = self.db.execute(
            "DELETE FROM tracks WHERE audio_id NOT IN (SELECT audio_id FROM files)"
        )
        return cursor.rowcount

    def commit(self) -> None:
        self.db.commit()

    # --- reading --------------------------------------------------------------------

    def audio_id_of(self, path_or_id: str) -> str | None:
        row = self.db.execute(
            "SELECT audio_id FROM files WHERE path = ? UNION ALL "
            "SELECT audio_id FROM tracks WHERE audio_id = ? LIMIT 1",
            (path_or_id, path_or_id),
        ).fetchone()
        return row[0] if row else None

    def paths(self) -> dict[str, str]:
        """audio_id → one of its files."""
        return dict(self.db.execute("SELECT audio_id, min(path) FROM files GROUP BY audio_id"))

    def measures(self, audio_id: str) -> dict[str, float | str]:
        rows = self.db.execute(
            "SELECT name, value, text FROM measures WHERE audio_id = ? ORDER BY name", (audio_id,)
        )
        return {name: text if value is None else value for name, value, text in rows}

    def styles(self, audio_id: str) -> list[tuple[str, float]]:
        return list(
            self.db.execute(
                "SELECT style, score FROM styles WHERE audio_id = ? ORDER BY score DESC",
                (audio_id,),
            )
        )

    def models(self) -> dict[str, dict[str, int]]:
        """kind → {model: how many tracks have its numbers}."""
        out: dict[str, dict[str, int]] = {}
        for kind, model, count in self.db.execute(
            "SELECT kind, model, count(*) FROM vectors GROUP BY kind, model"
        ):
            out.setdefault(kind, {})[model] = count
        return out

    def vectors(self, kind: str, model: str | None = None) -> tuple[list[str], list[Floats]]:
        """Every track's vectors of one kind: the ids, and for each its (rows, dims) array.
        One model's (they're only comparable within a model): the one named, else the one
        most tracks have."""
        if model is None:
            held = self.models().get(kind, {})
            model = max(held, key=lambda name: (held[name], name)) if held else ""
        ids, arrays = [], []
        for audio_id, dims, data in self.db.execute(
            "SELECT v.audio_id, v.dims, v.data FROM vectors v JOIN tracks t USING (audio_id) "
            "WHERE v.kind = ? AND v.model = ? AND t.analysis_version = ?",
            (kind, model, ANALYSIS_VERSION),
        ):
            ids.append(audio_id)
            arrays.append(unpack(data, dims))
        return ids, arrays

    # --- words: what the windows can be asked ------------------------------------------

    def words(self, kind: str) -> dict[str, tuple[str, str, Floats]]:
        """name → (phrase, model, its numbers) for every word of a kind."""
        rows = self.db.execute(
            "SELECT name, phrase, model, dims, data FROM words WHERE kind = ?", (kind,)
        )
        return {
            name: (phrase, model, unpack(data, dims)[0]) for name, phrase, model, dims, data in rows
        }

    def put_word(self, name: str, kind: str, phrase: str, model: str, numbers: Floats) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO words VALUES (?, ?, ?, ?, ?, ?)",
            (name, kind, phrase, model, len(numbers), pack(numbers)),
        )

    def drop_word(self, name: str) -> None:
        self.db.execute("DELETE FROM words WHERE name = ?", (name,))

    def counts(self) -> dict[str, int]:
        def one(sql: str, *values: str) -> int:
            return int(self.db.execute(sql, values).fetchone()[0])

        return {
            "tracks": one("SELECT count(*) FROM tracks"),
            "files": one("SELECT count(*) FROM files"),
            "failures": one("SELECT count(*) FROM failures WHERE error != ?", NOT_AUDIO),
        }

    def levels(self) -> dict[str, int]:
        """How many tracks are analysed at each level (a file from before there were levels:
        all thorough)."""
        if "level" not in {row[1] for row in self.db.execute("PRAGMA table_info(tracks)")}:
            return {"thorough": self.counts()["tracks"]}
        return dict(self.db.execute("SELECT level, count(*) FROM tracks GROUP BY level"))
