"""What's asked of the analyser (humpback-sonic), chosen in Settings and written beside its
results file, where it looks every time it goes round: `settings.json` (the level, quick
first, how many tracks at once) and `first.txt` (the files to do before the rest: the most
played tracks, then the rest of the most played artists'). Only the worker has that folder,
so the choices are kept in the database and the worker writes them: when they change, and
every hour (the most played change too). What it found there (how many tracks are at each
level, whether the folder could be written to) is kept for Settings to show."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sonic_file, sonic_words
from humpback.artwork.folders import map_path
from humpback.db.instance import _get, _put

SETTING = "sonic_analyser"
FOUND = "sonic_analyser_found"
LEVELS = ("quick", "good", "thorough")
SETTINGS_FILE = "settings.json"
FIRST_FILE = "first.txt"
# The analyser's own: how long a track takes at each level on this machine (it times a few
# of the folder's tracks once; analyser/README.md).
BENCHMARK_FILE = "benchmark.json"
MOST_FIRST = 200_000


async def chosen(db: AsyncSession) -> dict[str, Any]:
    """The choices made in Settings; each one None until it's made (the analyser then goes
    by how it was started)."""
    kept = await _get(db, SETTING) or {}
    level = kept.get("level")
    jobs = kept.get("jobs")
    quick_first = kept.get("quick_first")
    on = kept.get("on")
    return {
        "level": level if level in LEVELS else None,
        "quick_first": quick_first if isinstance(quick_first, bool) else None,
        "on": on if isinstance(on, bool) else None,
        "jobs": jobs if isinstance(jobs, int) and not isinstance(jobs, bool) and jobs > 0 else None,
    }


async def choose(db: AsyncSession, **choices: Any) -> None:
    await _put(db, SETTING, choices)


async def found(db: AsyncSession) -> dict[str, Any]:
    """The worker's last look: `at`, `levels` (tracks at each), `problem` (read-only: the
    folder couldn't be written to), `benchmark` (the analyser's timings, once it has them)."""
    return await _get(db, FOUND) or {}


async def own_tracks(db: AsyncSession) -> int:
    """How many tracks the analyser has to do: those of the library of Humpback's own, a
    paired server's shared tracks left out (they have no file here)."""
    found = await db.scalar(
        text(
            """
            SELECT count(*) FROM tracks t JOIN libraries s ON s.id = t.library_id
            WHERE s.kind = 'own' AND t.section_key NOT IN :shared
            """
        ).bindparams(bindparam("shared", expanding=True)),
        {"shared": list(sonic_file.SHARED_SECTIONS)},
    )
    return int(found or 0)


async def more_folders(db: AsyncSession) -> list[str]:
    """The music folders of the library of Humpback's own after its first, as the worker
    sees them."""
    rows = await db.execute(
        text(
            """
            SELECT f.path FROM music_folders f JOIN libraries s ON s.id = f.library_id
            WHERE s.kind = 'own' ORDER BY f.position, f.id OFFSET 1
            """
        )
    )
    return [path for (path,) in rows]


async def first(db: AsyncSession) -> list[str]:
    """The files to analyse before the rest, as the analyser sees them: the tracks anyone has
    played, the most played first, then the other tracks by the artists played, the most
    played artist's first. (Plays are the play counts or the listens, scrobbles included,
    whichever is more.)"""
    rows = await db.execute(
        text(
            """
            SELECT library_id, file_path FROM (
                SELECT t.library_id, t.file_path, t.item_key, COALESCE(p.plays, 0) AS plays,
                       SUM(COALESCE(p.plays, 0))
                           OVER (PARTITION BY t.library_id, t.artist_item_key) AS artist_plays
                FROM tracks t
                LEFT JOIN (
                    SELECT library_id, item_key, SUM(GREATEST(listens, view_count)) AS plays
                    FROM user_item_state WHERE item_type = 'track'
                    GROUP BY library_id, item_key
                ) p ON p.library_id = t.library_id AND p.item_key = t.item_key
                WHERE t.file_path IS NOT NULL
            ) played
            WHERE artist_plays > 0
            ORDER BY plays DESC, artist_plays DESC, item_key
            LIMIT :most
            """
        ),
        {"most": MOST_FIRST},
    )
    prefixes = {}
    own = set()
    for library_id, kind, plex, local in await db.execute(
        text("SELECT id, kind, library_path_prefix, local_path_prefix FROM libraries")
    ):
        if kind == "own":
            own.add(library_id)
        elif plex and local:
            prefixes[library_id] = (plex, local)
    out: list[str] = []
    for library_id, file_path in rows:
        if library_id in own:
            out.append(file_path)  # (already where the file is, whichever folder it's in)
        elif library_id in prefixes:
            local = map_path(file_path, *prefixes[library_id])
            if local is not None:
                out.append(str(local))
    return out


def _replace(path: Path, body: str) -> None:
    """(All at once: the analyser may be reading. Only when it differs: the analyser starts
    its look again when one of these changes.)"""
    try:
        if path.read_text() == body:
            return
    except OSError:
        pass
    partial = path.with_name(path.name + ".partial")
    partial.write_text(body)
    os.replace(partial, path)


def _levels(path: Path) -> dict[str, int]:
    """How many tracks the results file has at each level (a file from before there were
    levels: all thorough; no file: none)."""
    if not path.is_file():
        return {}
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            if "level" not in {row[1] for row in db.execute("PRAGMA table_info(tracks)")}:
                return {"thorough": db.execute("SELECT count(*) FROM tracks").fetchone()[0]}
            return dict(db.execute("SELECT level, count(*) FROM tracks GROUP BY level"))
        finally:
            db.close()
    except sqlite3.Error:
        return {}


def _benchmark(folder: Path) -> dict[str, Any] | None:
    """The analyser's timings, when it has made them and they're as expected."""
    try:
        found = json.loads((folder / BENCHMARK_FILE).read_text())
        seconds = {level: float(found["seconds"][level]) for level in LEVELS}
        return {
            "at": str(found["at"]),
            "tracks": int(found["tracks"]),
            "files": int(found["files"]),
            "jobs": int(found["jobs"]),
            "seconds": seconds,
        }
    except OSError, ValueError, KeyError, TypeError:
        return None


def _write(
    folder: Path, settings: dict[str, Any] | None, paths: list[str], words: dict[str, str]
) -> None:
    if settings is not None:
        _replace(folder / SETTINGS_FILE, json.dumps(settings))
    # (The words at the dials' ends, for the analyser to work out: humpback.sonic_words.)
    _replace(folder / sonic_words.ASKED_FILE, json.dumps({sonic_words.KIND: words}))
    _replace(folder / FIRST_FILE, "".join(f"{p}\n" for p in paths if "\n" not in p))


def _directions(sonic_db: Path, dials: dict[str, tuple[str, str]]) -> dict[str, list[float]]:
    if not sonic_db.is_file():
        return {}
    try:
        return sonic_words.directions(sonic_file.words(sonic_db, sonic_words.KIND), dials)
    except sonic_file.Unreadable:
        return {}


async def write(
    db: AsyncSession, sonic_db: Path, data_dir: Path | None = None
) -> dict[str, Any] | None:
    """Write the choices, the most played and the words asked for beside the results file,
    and note what's there (with `data_dir`: the dials' directions from the words the analyser
    has worked out, kept there). None when there's no such folder (the analyser isn't set
    up)."""
    folder = sonic_db.parent
    if not folder.is_dir():
        return None
    dials = await sonic_words.ends(db)
    if data_dir is not None:
        found_words = await asyncio.to_thread(_directions, sonic_db, dials)
        await asyncio.to_thread(sonic_words.keep, data_dir, found_words)
    picked = {k: v for k, v in (await chosen(db)).items() if v is not None}
    # (The library's other music folders, for the analyser to read after the one it was
    # started with: each has to be mounted there at the same path.)
    if more := await more_folders(db):
        picked["folders"] = more
    paths = await first(db)
    problem = None
    try:
        # (Nothing chosen yet: how the analyser was started stands, so no settings file.)
        await asyncio.to_thread(_write, folder, picked or None, paths, sonic_words.phrases(dials))
    except OSError:
        problem = "read-only"
    note = {
        "at": dt.datetime.now(dt.UTC).isoformat(),
        "levels": await asyncio.to_thread(_levels, sonic_db),
        "first": len(paths),
        "benchmark": await asyncio.to_thread(_benchmark, folder),
        "problem": problem,
    }
    await _put(db, FOUND, note)
    await db.commit()
    return note
