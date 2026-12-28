"""A copy of humpback-sonic's results file (SQLite) for a backup, and the file made again from it.

The analyser waits only a few seconds for the file, and while it's being read, nothing can be
written to it. So it isn't copied in one go (gigabytes, perhaps to a slow disk): it's read some
tracks at a time, and let go in between. Each piece is a small SQLite database of its own, with
the same tables. A track is written in one go, so it's whole in its piece; one analysed after
its place was passed isn't in the copy, and is analysed again after a restore.

Nothing here knows the tables by name, but `tracks`: those with an `audio_id` are cut by it, and
the others go whole into the first piece."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing
from pathlib import Path

TRACKS = 100  # a piece
# What SQLite may have left beside a file: it belongs to the old one, and would spoil the new.
BESIDE = ("-journal", "-wal", "-shm")


def _made_with(db: sqlite3.Connection, kind: str) -> list[tuple[str, str]]:
    return db.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = ? AND sql IS NOT NULL"
        " AND name NOT LIKE 'sqlite~_%' ESCAPE '~' ORDER BY rowid",
        (kind,),
    ).fetchall()


def _named(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _put(db: sqlite3.Connection, table: str, rows: Iterable[tuple[object, ...]]) -> None:
    for row in rows:
        marks = ",".join("?" * len(row))
        db.execute(f"INSERT INTO {_named(table)} VALUES ({marks})", row)  # noqa: S608


def pieces(path: Path) -> Iterator[bytes]:
    """The file, some tracks at a time. Raises sqlite3.Error when it can't be read."""
    uri = f"{path.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=30, isolation_level=None)) as db:
        tables, indexes = _made_with(db, "table"), _made_with(db, "index")
        by_track = {
            name
            for name, _ in tables
            if any(c[1] == "audio_id" for c in db.execute(f"PRAGMA table_info({_named(name)})"))
        }

        def piece(names: Iterable[str], where: str = "", args: tuple[str, ...] = ()) -> bytes:
            with closing(sqlite3.connect(":memory:")) as part:
                for _, sql in tables:
                    part.execute(sql)
                for name in names:
                    _put(part, name, db.execute(f"SELECT * FROM {_named(name)}{where}", args))  # noqa: S608
                if not where:
                    for _, sql in indexes:
                        part.execute(sql)
                part.commit()
                return part.serialize()

        yield piece(name for name, _ in tables if name not in by_track)
        after = ""
        while True:
            db.execute("BEGIN")
            try:
                last = db.execute(
                    "SELECT max(audio_id) FROM (SELECT audio_id FROM tracks"
                    " WHERE audio_id > ? ORDER BY audio_id LIMIT ?)",
                    (after, TRACKS),
                ).fetchone()[0]
                if last is None:
                    return
                found = piece(
                    sorted(by_track), " WHERE audio_id > ? AND audio_id <= ?", (after, last)
                )
            finally:
                db.execute("ROLLBACK")  # (let go of the file before it's written out)
            yield found
            after = last


def rebuild(found: Iterable[bytes], target: Path) -> None:
    """The file made again from its pieces, in place of the one that's there."""
    part = target.with_name(target.name + ".part")
    part.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(part)) as db:
            db.execute("PRAGMA journal_mode = OFF")
            db.execute("PRAGMA synchronous = OFF")
            indexes: list[tuple[str, str]] = []
            for n, data in enumerate(found):
                with closing(sqlite3.connect(":memory:")) as piece:
                    piece.deserialize(data)
                    tables = _made_with(piece, "table")
                    if n == 0:
                        indexes = _made_with(piece, "index")
                        for _, sql in tables:
                            db.execute(sql)
                    for name, _ in tables:
                        _put(db, name, piece.execute(f"SELECT * FROM {_named(name)}"))  # noqa: S608
                db.commit()
            for _, sql in indexes:
                db.execute(sql)
            db.commit()
        with part.open("rb") as f:
            os.fsync(f.fileno())
        for end in BESIDE:
            target.with_name(target.name + end).unlink(missing_ok=True)
        part.replace(target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
