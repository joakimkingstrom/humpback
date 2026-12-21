"""Humpback's own sonic analysis, read from humpback-sonic's results file (analyser/; in compose,
the optional `sonic` service writes it and the worker mounts it read-only).

The worker looks at the file every hour. For each server with its music folder set up, the
file's tracks are matched to Plex's by where the files are, and what's known about each
(measurements, styles) is copied into the database. The numbers used to compare tracks are
big, so they go into plain numpy files under DATA_DIR/sonic instead, which the web app reads
straight from disk: at a hundred thousand tracks, comparing one against all takes a moment.

The results file is only ever read, a little at a time, so the analyser can keep writing."""

from __future__ import annotations

import asyncio
import datetime as dt
import functools
import hashlib
import json
import logging
import math
import sqlite3
import unicodedata
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders, notifications, sonic_pool
from humpback.artwork.folders import map_path
from humpback.db.models import Library, SonicImport, Track, TrackAnalysis

log = logging.getLogger(__name__)

# The sets of numbers kept for comparing tracks (see analyser/FORMAT.md), the default first.
KINDS = ("effnet_track", "effnet", "clap")
STYLES_KEPT = 5
CHUNK = 500
# The results file's layout this can read (its `meta.format`). 2: a track may have several
# models' numbers of a kind (the model is in the key); 1, with one model each, reads the same.
FORMAT = 2
# The library sections of what paired servers share (humpback.federation.shared.FRIENDS).
SHARED_SECTIONS = ("shared", "shared-hidden")


class Unreadable(Exception):
    """The results file can't be used (the reason is for the status)."""


def _open(path: Path) -> sqlite3.Connection:
    try:
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)
        found = db.execute("SELECT value FROM meta WHERE key = 'format'").fetchone()
    except sqlite3.Error as exc:
        raise Unreadable("unreadable") from exc
    if found is None or int(found[0]) > FORMAT:
        db.close()
        raise Unreadable("newer-format")
    return db


def changed(path: Path) -> float | None:
    """When the results file last changed; None when there isn't one."""
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _norm(path: str) -> str:
    # (Plex and the file system don't always spell accented letters the same way.)
    return unicodedata.normalize("NFC", path)


# --- the numbers for comparing tracks: DATA_DIR/sonic ----------------------------------


def _folder(data_dir: Path) -> Path:
    return data_dir / "sonic"


def _current(data_dir: Path) -> dict[str, Any] | None:
    try:
        found = json.loads((_folder(data_dir) / "current.json").read_text())
    except OSError, ValueError:
        return None
    return found if isinstance(found, dict) else None


# --- numbers a paired server gave for the tracks it shares (humpback.federation.analysis) --
#
# One file a pairing, DATA_DIR/sonic/peers/<pairing>.db: the results file's `meta` and
# `vectors` tables and nothing else, so it's read as the results file is.

PEER_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vectors (audio_id TEXT NOT NULL, kind TEXT NOT NULL,
    model TEXT NOT NULL, dims INTEGER NOT NULL, rows INTEGER NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (audio_id, kind));
"""


# --- numbers servers of the open network gave (humpback.federation.open_analysis) ---------
#
# One file, DATA_DIR/sonic/network.db, laid out as the results file's `vectors` is (format
# 2: a row for each track, kind and model), with each row's model named: only the model
# the app goes by is copied out.

NETWORK_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vectors (audio_id TEXT NOT NULL, kind TEXT NOT NULL,
    model TEXT NOT NULL, dims INTEGER NOT NULL, rows INTEGER NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (audio_id, kind, model));
"""


def network_file(data_dir: Path) -> Path:
    return _folder(data_dir) / "network.db"


def network_write(path: Path, rows: list[tuple[str, str, str, bytes]]) -> None:
    """Add tracks' numbers (audio id, kind, model, 16-bit floats) to the open network's file,
    made if it isn't there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    try:
        db.executescript(NETWORK_SCHEMA)
        db.execute("INSERT OR REPLACE INTO meta VALUES ('format', ?)", (str(FORMAT),))
        db.executemany(
            "INSERT OR REPLACE INTO vectors VALUES (?, ?, ?, ?, 1, ?)",
            [(audio, kind, model, len(data) // 2, data) for audio, kind, model, data in rows],
        )
        db.commit()
    finally:
        db.close()


def network_rename(path: Path, was: str, now: str) -> None:
    """A track's numbers in the open network's file, under another audio id (what was
    under that one goes)."""
    if not path.exists():
        return
    db = sqlite3.connect(path, timeout=30)
    try:
        db.execute("DELETE FROM vectors WHERE audio_id = ?", (now,))
        db.execute("UPDATE vectors SET audio_id = ? WHERE audio_id = ?", (now, was))
        db.commit()
    finally:
        db.close()


def network_drop(path: Path, audio_ids: list[str]) -> None:
    """Take tracks' numbers out of the open network's file."""
    if not audio_ids or not path.exists():
        return
    db = sqlite3.connect(path, timeout=30)
    try:
        for start in range(0, len(audio_ids), 500):
            part = audio_ids[start : start + 500]
            db.execute(
                f"DELETE FROM vectors WHERE audio_id IN ({','.join('?' * len(part))})",  # noqa: S608
                part,
            )
        db.commit()
    finally:
        db.close()


def network_numbers(path: Path, kind: str, audio_ids: list[str]) -> dict[str, tuple[str, Any]]:
    """What the open network's file has of one kind for these tracks: audio id → (model, its
    numbers)."""
    out: dict[str, tuple[str, Any]] = {}
    if not audio_ids or not path.exists():
        return out
    try:
        db = _open(path)
    except Unreadable:
        return out
    try:
        for start in range(0, len(audio_ids), 500):
            part = audio_ids[start : start + 500]
            for audio_id, model, data in db.execute(
                "SELECT audio_id, model, data FROM vectors WHERE kind = ? AND audio_id IN"  # noqa: S608
                f" ({','.join('?' * len(part))})",
                [kind, *part],
            ):
                out[audio_id] = (model, np.frombuffer(data, dtype="<f2").astype(np.float32))
    except sqlite3.Error:
        pass
    finally:
        db.close()
    return out


def held(path: Path) -> dict[str, dict[str, int]]:
    """Which models a file has numbers by: kind → {model: how many tracks}."""
    out: dict[str, dict[str, int]] = {}
    try:
        db = _open(path)
    except Unreadable:
        return out
    try:
        for kind, model, count in db.execute(
            "SELECT kind, model, count(*) FROM vectors GROUP BY kind, model"
        ):
            out.setdefault(kind, {})[model] = count
    except sqlite3.Error:
        pass
    finally:
        db.close()
    return out


def pick(choice: dict[str, str], kind: str, *held_by: dict[str, dict[str, int]]) -> str | None:
    """The model whose numbers of a kind the app goes by: the one chosen (Settings), if any
    of the files has it; else the one most tracks have in the first file that has any (our
    own results come first). None: no file has this kind."""
    wanted = choice.get(kind)
    if wanted and any(wanted in file.get(kind, {}) for file in held_by):
        return wanted
    for file in held_by:
        models = file.get(kind) or {}
        if models:
            return max(models, key=lambda name: (models[name], name))
    return None


def models(data_dir: Path) -> dict[str, Any]:
    """What was last copied out: {"models": {kind: the model gone by}, "held": {kind:
    {model: tracks}}} (empty before the first time)."""
    current = _current(data_dir) or {}
    return {"models": current.get("models") or {}, "held": current.get("held") or {}}


def peer_file(data_dir: Path, peer_id: int) -> Path:
    return _folder(data_dir) / "peers" / f"{peer_id}.db"


def peer_files(data_dir: Path) -> list[Path]:
    try:
        return sorted((_folder(data_dir) / "peers").glob("*.db"))
    except OSError:
        return []


def peer_version(path: Path) -> int | None:
    """Which version of the analysis a pairing's numbers were made by; None: it has none."""
    try:
        db = _open(path)
    except Unreadable:
        return None
    try:
        found = db.execute("SELECT value FROM meta WHERE key = 'analysis_version'").fetchone()
        return int(found[0]) if found else None
    except sqlite3.Error, ValueError:
        return None
    finally:
        db.close()


def peer_has(path: Path) -> dict[str, set[str]]:
    """The audio ids a pairing's file has numbers for, by kind."""
    out: dict[str, set[str]] = {}
    try:
        db = _open(path)
    except Unreadable:
        return out
    try:
        for audio_id, kind in db.execute("SELECT audio_id, kind FROM vectors"):
            out.setdefault(kind, set()).add(audio_id)
    except sqlite3.Error:
        pass
    finally:
        db.close()
    return out


def peer_write(path: Path, version: int, rows: list[tuple[str, str, bytes]]) -> None:
    """Add tracks' numbers (audio id, kind, 16-bit floats) to a pairing's file, made if it
    isn't there. Numbers from another version of the analysis than the file's replace it all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    try:
        db.executescript(PEER_SCHEMA)
        before = db.execute("SELECT value FROM meta WHERE key = 'analysis_version'").fetchone()
        if before is not None and int(before[0]) != version:
            db.execute("DELETE FROM vectors")
        db.execute("INSERT OR REPLACE INTO meta VALUES ('format', ?)", (str(FORMAT),))
        db.execute("INSERT OR REPLACE INTO meta VALUES ('analysis_version', ?)", (str(version),))
        db.executemany(
            "INSERT OR REPLACE INTO vectors VALUES (?, ?, 'shared', ?, 1, ?)",
            [(audio_id, kind, len(data) // 2, data) for audio_id, kind, data in rows],
        )
        db.commit()
    finally:
        db.close()


def peer_keep(path: Path, audio_ids: set[str]) -> None:
    """Take out of a pairing's file the numbers of tracks it no longer shares (the file is
    left alone, and so not copied out again, when there are none)."""
    have = set().union(*peer_has(path).values()) if path.exists() else set()
    gone = sorted(have - audio_ids)
    if not gone:
        return
    db = sqlite3.connect(path, timeout=30)
    try:
        for start in range(0, len(gone), 500):
            part = gone[start : start + 500]
            db.execute(
                f"DELETE FROM vectors WHERE audio_id IN ({','.join('?' * len(part))})",  # noqa: S608
                part,
            )
        db.commit()
    finally:
        db.close()


def raw(data_dir: Path, kind: str, audio_ids: list[str]) -> dict[str, bytes]:
    """These tracks' numbers of one kind as they're kept (little-endian 16-bit floats), to
    hand to a paired server; a track that has none is left out."""
    current = _current(data_dir)
    if not current or kind not in current.get("kinds", {}):
        return {}
    try:
        _ids, index, matrix = _load(str(_folder(data_dir)), current["name"], kind)
    except OSError, ValueError:
        return {}
    return {
        audio_id: np.asarray(matrix[index[audio_id]], dtype="<f2").tobytes()
        for audio_id in audio_ids
        if audio_id in index
    }


def export_vectors(
    path: Path, data_dir: Path, choice: dict[str, str] | None = None
) -> dict[str, int]:
    """Copy each kind's numbers out of the results file, out of what the open network's
    servers gave, and out of what paired servers gave for the tracks they share, one row a
    track, unless it's been done since any of them last changed. Of one model a kind
    (`pick`: numbers of different models can't be compared); the other models' numbers
    stay where they are. Returns how many tracks each kind has."""
    choice = {k: v for k, v in (choice or {}).items() if k in KINDS}
    own = changed(path)
    network = network_file(data_dir)
    given = changed(network)
    peers = peer_files(data_dir)
    current = _current(data_dir)
    if own is None and given is None and not peers:
        return {}
    # (With nothing from other servers and no model chosen, exactly as it was before.)
    stamp: Any = own if not peers else [own, [[file.name, changed(file)] for file in peers]]
    if given is not None or choice:
        stamp = [stamp, given, sorted(choice.items())]
    if current and current.get("stamp") == stamp:
        return dict(current["kinds"])
    folder = _folder(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    if peers or own is None or given is not None or choice:
        name = hashlib.sha256(json.dumps(stamp).encode()).hexdigest()[:16]
    else:
        name = f"{int(own * 1000)}"
    named = ([path] if own is not None else []) + ([network] if given is not None else [])
    sources = named + peers
    held_by = [held(file) for file in named]
    all_held: dict[str, dict[str, int]] = {}
    for file in held_by:
        for kind, counts in file.items():
            for model, count in counts.items():
                all_held.setdefault(kind, {})[model] = all_held.get(kind, {}).get(model, 0) + count
    picked: dict[str, str] = {}
    kinds: dict[str, int] = {}
    for kind in KINDS:
        going_by = pick(choice, kind, *held_by)
        if going_by is not None:
            picked[kind] = going_by
        # Which tracks each file brings: ours first, and a track once.
        dims: int | None = None
        seen: set[str] = set()
        brings: list[tuple[Path, set[str], str | None]] = []
        for source in sources:
            try:
                db = _open(source)
            except Unreadable:
                if source == path:
                    raise
                continue  # (a paired server's numbers that can't be read are left out)
            try:
                # (Each statement on its own: the file is never held for long.)
                # (Our own and the network's rows name their model: only the one gone by.
                # A paired server's are all of the version it was taken for.)
                only = going_by if source in named else None
                if dims is None:
                    (dims,) = db.execute(
                        "SELECT max(dims) FROM vectors WHERE kind = ? AND rows = 1"
                        " AND (? IS NULL OR model = ?)",
                        (kind, only, only),
                    ).fetchone()
                if dims is None:
                    continue
                ids = {
                    audio_id
                    for (audio_id,) in db.execute(
                        "SELECT audio_id FROM vectors WHERE kind = ? AND rows = 1 AND dims = ?"
                        " AND (? IS NULL OR model = ?)",
                        (kind, dims, only, only),
                    )
                } - seen
            except sqlite3.Error as exc:
                if source == path:
                    raise Unreadable("unreadable") from exc
                continue
            finally:
                db.close()
            seen |= ids
            brings.append((source, ids, only))
        if not seen or dims is None:
            continue
        matrix = np.lib.format.open_memmap(
            folder / f"{kind}-{name}.npy", mode="w+", dtype="<f2", shape=(len(seen), dims)
        )
        ids_out: list[str] = []
        try:
            for source, wanted, only in brings:
                db = _open(source)
                try:
                    after = ""
                    while True:
                        rows = db.execute(
                            "SELECT audio_id, data FROM vectors WHERE kind = ? AND rows = 1"
                            " AND dims = ? AND audio_id > ? AND (? IS NULL OR model = ?)"
                            " ORDER BY audio_id LIMIT 2000",
                            (kind, dims, after, only, only),
                        ).fetchall()
                        if not rows:
                            break
                        for audio_id, data in rows:
                            if audio_id in wanted and len(ids_out) < len(seen):
                                matrix[len(ids_out)] = np.frombuffer(data, dtype="<f2")
                                ids_out.append(audio_id)
                        after = rows[-1][0]
                finally:
                    db.close()
        except sqlite3.Error as exc:
            raise Unreadable("unreadable") from exc
        matrix.flush()
        del matrix
        (folder / f"{kind}-{name}.json").write_text(json.dumps(ids_out))
        kinds[kind] = len(ids_out)
    pointer = folder / "current.json.new"
    pointer.write_text(
        json.dumps(
            {"stamp": stamp, "name": name, "kinds": kinds, "models": picked, "held": all_held}
        )
    )
    pointer.replace(folder / "current.json")
    for old in folder.iterdir():  # (a reader that has one open keeps it until it's done)
        if (
            old.suffix in {".npy", ".json", ".npz"}
            and old.name != "current.json"
            and name not in old.name
        ):
            old.unlink(missing_ok=True)
    return kinds


@functools.lru_cache(maxsize=len(KINDS))
def _load(folder: str, name: str, kind: str) -> tuple[list[str], dict[str, int], Any]:
    ids: list[str] = json.loads((Path(folder) / f"{kind}-{name}.json").read_text())
    matrix = np.load(Path(folder) / f"{kind}-{name}.npy", mmap_mode="r")
    return ids, {audio_id: i for i, audio_id in enumerate(ids)}, matrix


def nearest(data_dir: Path, kind: str, audio_id: str, count: int) -> list[tuple[str, float]]:
    """The tracks whose numbers are most like this one's (1: the same, 0: nothing alike), the
    nearest first, without the track itself. Nothing when the track or the kind isn't there."""
    current = _current(data_dir)
    if not current or kind not in current.get("kinds", {}):
        return []
    try:
        ids, index, matrix = _load(str(_folder(data_dir)), current["name"], kind)
    except OSError, ValueError:
        return []
    row = index.get(audio_id)
    if row is None:
        return []
    query = np.asarray(matrix[row], dtype=np.float32)
    query /= max(float(np.linalg.norm(query)), 1e-9)
    scores = np.empty(len(ids), dtype=np.float32)
    for start in range(0, len(ids), 20_000):
        block = np.asarray(matrix[start : start + 20_000], dtype=np.float32)
        lengths = np.maximum(np.linalg.norm(block, axis=1), 1e-9)
        scores[start : start + len(block)] = (block @ query) / lengths
    scores[row] = -2
    count = min(count, len(ids) - 1)
    if count <= 0:
        return []
    top = np.argpartition(-scores, count - 1)[:count]
    top = top[np.argsort(-scores[top])]
    return [(ids[i], float(scores[i])) for i in top]


def vectors(data_dir: Path, kind: str, audio_ids: list[str]) -> dict[str, Any]:
    """These tracks' numbers of one kind, each scaled to length 1; a track that has none is
    left out."""
    current = _current(data_dir)
    if not current or kind not in current.get("kinds", {}):
        return {}
    try:
        _ids, index, matrix = _load(str(_folder(data_dir)), current["name"], kind)
    except OSError, ValueError:
        return {}
    out: dict[str, Any] = {}
    for audio_id in audio_ids:
        row = index.get(audio_id)
        if row is not None:
            numbers = np.asarray(matrix[row], dtype=np.float32)
            out[audio_id] = numbers / max(float(np.linalg.norm(numbers)), 1e-9)
    return out


@functools.lru_cache(maxsize=4)
def _windows_model(path: str, stamp: float | None) -> str | None:
    """The model most tracks' ten-second numbers are by (looked for once a change of the
    file: it reads through the table)."""
    found = held(Path(path)).get("clap_windows") or {}
    return max(found, key=lambda name: (found[name], name)) if found else None


def windows(path: Path, after: str, count: int, model: str | None = None) -> list[tuple[str, Any]]:
    """CLAP's numbers for every ten seconds of the next `count` tracks after this audio id
    (in the ids' order), straight from the results file: (audio id, one row a stretch). One
    model's: the one named, else the one most tracks have."""
    model = model or _windows_model(str(path), changed(path))
    db = _open(path)
    try:
        rows = db.execute(
            "SELECT audio_id, dims, rows, data FROM vectors WHERE kind = 'clap_windows'"
            " AND audio_id > ? AND (? IS NULL OR model = ?) ORDER BY audio_id LIMIT ?",
            (after, model, model, count),
        ).fetchall()
    except sqlite3.Error as exc:
        raise Unreadable("unreadable") from exc
    finally:
        db.close()
    return [
        (audio_id, np.frombuffer(data, dtype="<f2").reshape(stretches, dims).astype(np.float32))
        for audio_id, dims, stretches, data in rows
        if len(data) == 2 * dims * stretches
    ]


def words(path: Path, kind: str) -> list[tuple[str, Any]]:
    """The words of a kind the analyser has worked out (humpback-sonic's `words` table): (name,
    its numbers, of length 1), by name. None from an analyser that doesn't know them yet."""
    db = _open(path)
    try:
        rows = db.execute(
            "SELECT name, dims, data FROM words WHERE kind = ? ORDER BY name", (kind,)
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        db.close()
    out = []
    for name, dims, data in rows:
        if len(data) == 2 * dims:
            numbers = np.frombuffer(data, dtype="<f2").astype(np.float32)
            out.append((name, numbers / max(float(np.linalg.norm(numbers)), 1e-9)))
    return out


# How many of a track's nearest count towards how close it sits to the tracks around it.
AROUND = 5


def _centred(block: Any, mean: Any) -> Any:
    """Rows with the library's mean taken away, each scaled to length 1. (As they are, the
    numbers are bunched together: any two tracks come out 0.93 to 0.98 alike. Without what
    they all share, like and unlike stand apart.)"""
    rows = np.asarray(block, dtype=np.float32) - mean
    rows /= np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-9)
    return rows


def _around(matrix: Any, mean: Any) -> Any:
    """For each track, how alike its AROUND nearest tracks are to it, on average."""
    rows = _centred(matrix, mean)
    out = np.zeros(len(rows), dtype=np.float32)
    count = min(AROUND, len(rows) - 1)
    if count <= 0:
        return out
    for start in range(0, len(rows), 256):
        alike = rows[start : start + 256] @ rows.T
        alike[np.arange(len(alike)), np.arange(start, start + len(alike))] = -2  # not itself
        out[start : start + 256] = np.partition(alike, -count, axis=1)[:, -count:].mean(axis=1)
    return out


@functools.lru_cache(maxsize=len(KINDS))
def _surroundings(folder: str, name: str, kind: str) -> tuple[Any, Any]:
    """The mean of a kind's numbers, and how close each track sits to the tracks around it:
    worked out once for each copy of the numbers (it compares every track with every other,
    minutes for a big library) and kept beside them."""
    path = Path(folder) / f"{kind}-{name}.npz"
    try:
        with np.load(path) as kept:
            return kept["mean"], kept["around"]
    except OSError, ValueError, KeyError:
        pass
    _ids, _index, matrix = _load(folder, name, kind)
    mean = np.zeros(matrix.shape[1], dtype=np.float64)
    for start in range(0, len(matrix), 20_000):
        mean += np.asarray(matrix[start : start + 20_000], dtype=np.float64).sum(axis=0)
    mean = (mean / max(len(matrix), 1)).astype(np.float32)
    around = _around(matrix, mean)
    try:
        new = path.with_suffix(".new.npz")
        np.savez(new, mean=mean, around=around)
        new.replace(path)
    except OSError:
        pass  # (worked out again next time)
    return mean, around


# A path between two tracks: how many tracks it has says how far apart they are, as Plex's
# sonic path does (humpback.player.guest_dj.bridge_length reads it that way). Two tracks
# this alike (with the library's mean taken away) are neighbours, with next to nothing
# between them; each step less alike is this many more tracks, up to the most. (On a real
# library a track's 40th nearest is about 0.6 alike, and two taken at random about 0.)
PATH_CLOSE = 0.65
PATH_PER = 40
PATH_MOST = 32


@functools.lru_cache(maxsize=len(KINDS))
def _lengths(folder: str, name: str, kind: str) -> Any:
    """Each track's length once the library's mean is taken away (kept: every path needs it)."""
    _ids, _index, matrix = _load(folder, name, kind)
    mean, _around = _surroundings(folder, name, kind)
    out = np.empty(len(matrix), dtype=np.float32)
    for start in range(0, len(matrix), 20_000):
        block = np.asarray(matrix[start : start + 20_000], dtype=np.float32) - mean
        out[start : start + len(block)] = np.maximum(np.linalg.norm(block, axis=1), 1e-9)
    return out


def between(data_dir: Path, kind: str, start: str, end: str) -> list[str] | None:
    """The tracks on the way from one track's sound to another's, in order, without the two:
    for each point along the line between them, the track nearest it (when one is like it
    at all). The further apart the two are, the more tracks (PATH_CLOSE, PATH_PER,
    PATH_MOST). None when either track, or
    the kind, isn't there."""
    current = _current(data_dir)
    if not current or kind not in current.get("kinds", {}):
        return None
    folder = str(_folder(data_dir))
    try:
        ids, index, matrix = _load(folder, current["name"], kind)
        mean, _around = _surroundings(folder, current["name"], kind)
        lengths = _lengths(folder, current["name"], kind)
    except OSError, ValueError:
        return None
    a, b = index.get(start), index.get(end)
    if a is None or b is None or a == b:
        return None
    ends = _centred(np.stack([matrix[a], matrix[b]]), mean)
    alike = float(ends[0] @ ends[1])
    count = min(PATH_MOST, max(1, round((PATH_CLOSE - alike) * PATH_PER)), len(ids) - 2)
    if count <= 0:
        return []
    shares = (np.arange(count, dtype=np.float32) + 1) / (count + 1)
    points = (1 - shares)[:, None] * ends[0] + shares[:, None] * ends[1]
    points /= np.maximum(np.linalg.norm(points, axis=1, keepdims=True), 1e-9)
    # How alike every track is to every point (each track with the mean taken away).
    offset = points @ mean
    scores = np.empty((len(ids), count), dtype=np.float32)
    for at in range(0, len(ids), 20_000):
        block = np.asarray(matrix[at : at + 20_000], dtype=np.float32)
        scores[at : at + len(block)] = (block @ points.T - offset) / lengths[
            at : at + len(block), None
        ]
    scores[[a, b]] = -2
    out: list[str] = []
    for step in range(count):
        row = int(np.argmax(scores[:, step]))
        if scores[row, step] <= 0:
            continue  # (nothing left that's more like this point than any track is)
        out.append(ids[row])
        scores[row] = -2  # (each track once)
    return out


def surroundings(data_dir: Path, kind: str) -> bool:
    """Make sure a kind's surroundings are worked out (the worker does, after copying the
    numbers, so nobody waits for them). False when the kind isn't there."""
    current = _current(data_dir)
    if not current or kind not in current.get("kinds", {}):
        return False
    try:
        _surroundings(str(_folder(data_dir)), current["name"], kind)
    except OSError, ValueError:
        return False
    return True


def near_these(
    data_dir: Path, kind: str, these: list[str], not_these: list[str], at_least: float
) -> list[str]:
    """The tracks that sit about as close to `these` tracks as to the tracks around them.

    A track's closeness to a set is how alike its AROUND nearest of the set are, as a share
    of how alike its AROUND nearest of all tracks are: 1 when its nearest tracks are all in
    the set, less the further outside it sits. Returned: the tracks at `at_least` or more,
    that aren't closer still to `not_these`. (`these` and `not_these` themselves aren't
    listed.)"""
    current = _current(data_dir)
    if not current or kind not in current.get("kinds", {}):
        return []
    try:
        folder = str(_folder(data_dir))
        ids, index, matrix = _load(folder, current["name"], kind)
        mean, around = _surroundings(folder, current["name"], kind)
    except OSError, ValueError:
        return []
    if len(around) != len(ids):
        return []

    def rows(audio_ids: list[str]) -> Any:
        found = sorted({index[a] for a in audio_ids if a in index})
        return found, (_centred(matrix[found], mean) if found else None)

    inside, wanted = rows(these)
    outside, unwanted = rows(not_these)
    if wanted is None:
        return []

    def closeness(block: Any, to: Any) -> Any:
        count = min(AROUND, len(to))
        alike = block @ to.T
        return np.partition(alike, -count, axis=1)[:, -count:].mean(axis=1)

    skip = set(inside) | set(outside)
    out: list[str] = []
    for start in range(0, len(ids), 4000):
        block = _centred(matrix[start : start + 4000], mean)
        ours = closeness(block, wanted)
        keep = ours >= at_least * np.maximum(around[start : start + len(block)], 1e-6)
        if unwanted is not None:
            keep &= ours > closeness(block, unwanted)
        out.extend(ids[start + i] for i in np.flatnonzero(keep) if start + i not in skip)
    return out


# --- what's known about each track: the database -----------------------------------------


def _read_files(
    path: Path,
) -> tuple[dict[str, str], int, int, int, int, tuple[str, str] | None]:
    """Every analysed file's audio id by its path, how many tracks and unreadable files the
    results file has, its newest analysis, its revision (raised when the analyser has put
    results right where they stand: they're all read again then), and the first unreadable
    file with why."""
    db = _open(path)
    try:
        files = {
            _norm(p): audio_id for p, audio_id in db.execute("SELECT path, audio_id FROM files")
        }
        tracks, version = db.execute(
            "SELECT count(*), coalesce(max(analysis_version), 0) FROM tracks"
        ).fetchone()
        # (A file with no sound in it at all, a video cover, isn't one that couldn't be read.)
        (failures,) = db.execute(
            "SELECT count(*) FROM failures WHERE error != 'not audio'"
        ).fetchone()
        found = db.execute("SELECT value FROM meta WHERE key = 'revision'").fetchone()
        revision = int(found[0]) if found else 0
        first = db.execute(
            "SELECT path, error FROM failures WHERE error != 'not audio' ORDER BY path LIMIT 1"
        ).fetchone()
    except (sqlite3.Error, ValueError) as exc:
        raise Unreadable("unreadable") from exc
    finally:
        db.close()
    return files, tracks, failures, version, revision, (first[0], first[1]) if first else None


def _read_tracks(path: Path, audio_ids: list[str]) -> dict[str, tuple[dict[str, Any], list[Any]]]:
    """These tracks' measurements and likeliest styles."""
    marks = ",".join("?" * len(audio_ids))
    out: dict[str, tuple[dict[str, Any], list[Any]]] = {a: ({}, []) for a in audio_ids}
    db = _open(path)
    try:
        for audio_id, name, value, text in db.execute(
            f"SELECT audio_id, name, value, text FROM measures WHERE audio_id IN ({marks})",  # noqa: S608
            audio_ids,
        ):
            if text is not None:
                out[audio_id][0][name] = text
            elif value is not None and math.isfinite(value):
                out[audio_id][0][name] = round(value, 4)
        for audio_id, style, score in db.execute(
            f"SELECT audio_id, style, score FROM styles WHERE audio_id IN ({marks})"  # noqa: S608
            " ORDER BY score DESC",
            audio_ids,
        ):
            if len(out[audio_id][1]) < STYLES_KEPT:
                out[audio_id][1].append([style, round(score, 4)])
    except sqlite3.Error as exc:
        raise Unreadable("unreadable") from exc
    finally:
        db.close()
    return out


async def _note(db: AsyncSession, library_id: int, **values: Any) -> None:
    values["imported_at"] = dt.datetime.now(dt.UTC)
    await db.execute(
        insert(SonicImport)
        .values(library_id=library_id, **values)
        .on_conflict_do_update(index_elements=[SonicImport.library_id], set_=values)
    )
    await db.commit()


async def _tell_unreadable(db: AsyncSession, count: int, first: tuple[str, str] | None) -> None:
    """The admins are told of the files the analyser couldn't read: it tries each again only
    once the file changes, so fixing or replacing it is what does."""
    if not count or first is None:
        await notifications.unstuck(db, "sonic")
        return
    where, why = first
    await notifications.stuck(
        db,
        "sonic",
        "Some files couldn't be analysed",
        f"{count} {'file' if count == 1 else 'files'} couldn't be read by the analyser. It "
        f"tries each again once the file changes, so fixing or replacing it does. The first: "
        f"{where} ({why}).",
        "/settings/common/sonic/general",
        level="warning",
    )


async def import_library(
    db: AsyncSession, path: Path, server: Library, data_dir: Path | None = None
) -> int | None:
    """Match the results file's tracks to a server's and copy what's new. Returns how many of
    the server's tracks are analysed; None when there was nothing to go by (and the status
    says why)."""
    prefixes = await music_folders.prefixes(db, server)
    if not prefixes:
        await _note(db, server.id, problem="no-folder")
        return None
    try:
        files, in_file, unreadable, version, revision, first = await asyncio.to_thread(
            _read_files, path
        )
    except Unreadable as exc:
        await _note(db, server.id, problem=str(exc))
        return None
    await _tell_unreadable(db, unreadable, first)
    before = await db.get(SonicImport, server.id)
    again = before is None or (before.analysis_version, before.revision) != (version, revision)

    wanted: dict[int, str] = {}
    tracks = 0
    # (A track a paired server shares has no file here: its analysis comes from that server,
    # humpback.federation.analysis, and is left alone here.)
    shared: set[int] = set()
    for key, file_path, section in await db.execute(
        select(Track.item_key, Track.file_path, Track.section_key).where(
            Track.library_id == server.id
        )
    ):
        if section in SHARED_SECTIONS:
            shared.add(key)
            continue
        tracks += 1
        local = next(
            (
                at
                for shown, here in prefixes
                if file_path and (at := map_path(file_path, shown, here)) is not None
            ),
            None,
        )
        if local is not None and (audio_id := files.get(_norm(str(local)))):
            wanted[key] = audio_id
    have = dict(
        (
            await db.execute(
                select(TrackAnalysis.item_key, TrackAnalysis.audio_id).where(
                    TrackAnalysis.library_id == server.id
                )
            )
        ).all()
    )
    # (Nor is one a server of the open network gave an analysis for, until our own analyser
    # has heard the track: humpback.federation.open_analysis.)
    from humpback.db.models import NetworkAnalysis

    given = set(
        await db.scalars(
            select(NetworkAnalysis.item_key).where(NetworkAnalysis.library_id == server.id)
        )
    )
    gone = [key for key in have if key not in wanted and key not in shared and key not in given]
    for i in range(0, len(gone), 5000):
        await db.execute(
            delete(TrackAnalysis).where(
                TrackAnalysis.library_id == server.id,
                TrackAnalysis.item_key.in_(gone[i : i + 5000]),
            )
        )
    new = [key for key, audio_id in wanted.items() if again or have.get(key) != audio_id]
    for i in range(0, len(new), CHUNK):
        keys = new[i : i + CHUNK]
        try:
            known = await asyncio.to_thread(_read_tracks, path, sorted({wanted[k] for k in keys}))
        except Unreadable as exc:
            await db.commit()
            await _note(db, server.id, problem=str(exc))
            return None
        rows = [
            {
                "library_id": server.id,
                "item_key": key,
                "audio_id": wanted[key],
                "measures": known[wanted[key]][0],
                "styles": known[wanted[key]][1],
            }
            for key in keys
        ]
        statement = insert(TrackAnalysis).values(rows)
        await db.execute(
            statement.on_conflict_do_update(
                index_elements=[TrackAnalysis.library_id, TrackAnalysis.item_key],
                set_={
                    name: statement.excluded[name] for name in ("audio_id", "measures", "styles")
                },
            )
        )
        await db.commit()
    if given and data_dir is not None:
        # Tracks a server of the open network gave an analysis for, now heard by our own
        # analyser: what was given is held up against ours, and let go.
        from humpback.federation import open_analysis

        await open_analysis.check(db, data_dir, server.id, wanted)
        await db.commit()
    await _note(
        db,
        server.id,
        problem=None,
        file_changed=changed(path),
        analysis_version=version,
        revision=revision,
        in_file=in_file,
        unreadable=unreadable,
        tracks=tracks,
        matched=len(wanted),
    )
    return len(wanted)


MODELS_KEY = "sonic.models"


async def chosen_models(db: AsyncSession) -> dict[str, str]:
    """The model an admin chose to go by, for the kinds one was chosen for (Settings)."""
    from humpback.db.instance import get_instance_value

    found = await get_instance_value(db, MODELS_KEY)
    if not isinstance(found, dict):
        return {}
    return {k: v for k, v in found.items() if k in KINDS and isinstance(v, str)}


async def choose_model(db: AsyncSession, kind: str, model: str | None) -> dict[str, str]:
    """Go by this model for a kind (None: back to the one most tracks have). Nothing is
    thrown away: the numbers are copied out again at the worker's next look."""
    from humpback.db.instance import put_instance_value

    chosen = await chosen_models(db)
    if model is None:
        chosen.pop(kind, None)
    else:
        chosen[kind] = model
    await put_instance_value(db, MODELS_KEY, chosen)
    return chosen


async def read(db: AsyncSession, path: Path, data_dir: Path) -> dict[int, int]:
    """The worker's hourly look: the comparing numbers out to DATA_DIR, then each server's
    tracks. Returns how many tracks each server has analysed. Nothing without a results file
    (but what paired servers gave for the tracks they share is still copied out)."""
    nothing_given = changed(network_file(data_dir)) is None and not peer_files(data_dir)
    if changed(path) is None and nothing_given:
        return {}
    try:
        await asyncio.to_thread(export_vectors, path, data_dir, await chosen_models(db))
    except Unreadable:
        log.warning("sonic: %s can't be read", path)
    done: dict[int, int] = {}
    if changed(path) is None:
        return done
    for server in list(await db.scalars(select(Library).order_by(Library.id))):
        matched = await import_library(db, path, server, data_dir)
        if matched is not None:
            done[server.id] = matched
    return done


async def sounds_like(
    db: AsyncSession, data_dir: Path, library_id: int, item_key: int, kind: str, count: int
) -> list[tuple[int, float]]:
    """A server's tracks that sound most like one of them, by our own analysis: (rating key,
    how alike), the nearest first. Other copies of the same audio aren't listed."""
    audio_id = await db.scalar(
        select(TrackAnalysis.audio_id).where(
            TrackAnalysis.library_id == library_id, TrackAnalysis.item_key == item_key
        )
    )
    if audio_id is None:
        return []
    # (More than asked for: some of the nearest may be other servers' tracks. In a process
    # of its own: see humpback.sonic_pool. Too slow, and nothing sounds like it this time.)
    try:
        found = await sonic_pool.run(nearest, data_dir, kind, audio_id, count * 3 + 20)
    except sonic_pool.Unanswered:
        return []
    scores = dict(found)
    rows = await db.execute(
        select(func.min(TrackAnalysis.item_key), TrackAnalysis.audio_id)
        .where(TrackAnalysis.library_id == library_id, TrackAnalysis.audio_id.in_(scores))
        .group_by(TrackAnalysis.audio_id)
    )
    out = [(key, scores[other]) for key, other in rows]
    out.sort(key=lambda item: -item[1])
    return out[:count]
