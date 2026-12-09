"""What's asked of the analyser, chosen in Settings and written beside its results file by
the worker: the level, quick first, how many at once, and the most played first."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi import FastAPI
from sqlalchemy import text

from plekstender import sonic_settings
from plekstender.db import get_sessionmaker
from tests.fakes import FakePlex
from tests.test_sonic_file import SOUNDS, _folder, results_file
from tests.test_sync import CSRF, owner_with_library

URL = "/api/sonic/analyser"


async def _write(path: Path) -> dict[str, object] | None:
    async with get_sessionmaker()() as db:
        return await sonic_settings.write(db, path)


async def _played(plays: dict[int, int]) -> None:
    async with get_sessionmaker()() as db:
        await db.execute(text("UPDATE user_item_state SET view_count = 0, listens = 0"))
        for key, count in plays.items():
            done = await db.execute(
                text(
                    "UPDATE user_item_state SET listens = :n"
                    " WHERE rating_key = :k AND item_type = 'track'"
                ),
                {"k": key, "n": count},
            )
            assert done.rowcount == 1  # type: ignore[attr-defined]
        await db.commit()


async def test_the_choices_reach_the_analyser(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    owner, _ = await owner_with_library(app, plex)
    await _folder()
    path = tmp_path / "sonic.db"

    # Nothing chosen: no settings file (how the analyser was started stands).
    assert (await owner.get(URL)).json() == {
        "level": None,
        "quick_first": None,
        "jobs": None,
        "looked_at": None,
        "levels": {},
        "first": 0,
        "benchmark": None,
        "problem": None,
    }
    await _played({})
    note = await _write(path)
    assert note is not None and note["problem"] is None
    assert not (tmp_path / "settings.json").exists()
    assert (tmp_path / "first.txt").read_text() == ""

    # Chosen: written as the analyser reads them, what isn't chosen left out.
    put = await owner.put(URL, json={"level": "quick", "quick_first": True}, headers=CSRF)
    assert put.status_code == 200, put.text
    assert (put.json()["level"], put.json()["quick_first"], put.json()["jobs"]) == (
        "quick",
        True,
        None,
    )
    await _write(path)
    assert json.loads((tmp_path / "settings.json").read_text()) == {
        "level": "quick",
        "quick_first": True,
    }
    assert (await owner.put(URL, json={"level": "best"}, headers=CSRF)).status_code == 422
    assert (await owner.put(URL, json={"jobs": 0}, headers=CSRF)).status_code == 422

    # How many tracks are at each level (a file from before there were levels: thorough).
    results_file(path, SOUNDS)
    await _write(path)
    assert (await owner.get(URL)).json()["levels"] == {"thorough": 4}
    db = sqlite3.connect(path)
    db.execute("ALTER TABLE tracks ADD COLUMN level TEXT NOT NULL DEFAULT 'thorough'")
    db.execute("UPDATE tracks SET level = 'quick' WHERE audio_id = ?", (f"flac-md5:{300:032x}",))
    db.commit()
    db.close()
    await _write(path)
    assert (await owner.get(URL)).json()["levels"] == {"quick": 1, "thorough": 3}

    # The analyser's timings, once it has made them (one it can't make sense of: none).
    assert (await owner.get(URL)).json()["benchmark"] is None
    timed = {
        "at": "2026-12-09T16:00:00+00:00",
        "tracks": 20,
        "files": 98000,
        "jobs": 5,
        "seconds": {"quick": 1.1, "good": 3.4, "thorough": 4.2},
    }
    (tmp_path / "benchmark.json").write_text(json.dumps(timed))
    await _write(path)
    got = (await owner.get(URL)).json()["benchmark"]
    assert (got["tracks"], got["files"], got["jobs"]) == (20, 98000, 5)
    assert got["seconds"] == timed["seconds"]
    (tmp_path / "benchmark.json").write_text('{"seconds": {"quick": 1}}')
    await _write(path)
    assert (await owner.get(URL)).json()["benchmark"] is None


async def test_the_most_played_first(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    owner, _ = await owner_with_library(app, plex)
    await _folder()
    # Lucky the most, then Glory Box (Portishead's only one played).
    await _played({303: 9, 304: 4, 300: 1})
    await _write(tmp_path / "sonic.db")
    listed = (tmp_path / "first.txt").read_text().splitlines()
    # The played tracks, the most played first, as the analyser sees them...
    assert listed[:3] == ["/music/303.flac", "/music/304.flac", "/music/300.flac"]
    # ...then the rest by the artists played (Radiohead's others), and nobody else's.
    async with get_sessionmaker()() as db:
        rows = await db.execute(text("SELECT rating_key, artist_rating_key FROM tracks"))
        artist = dict(rows.all())
    rest = {f"/music/{k}.flac" for k, a in artist.items() if a in (artist[303], artist[304])}
    assert set(listed) == rest and len(listed) == len(rest)
    assert (await owner.get("/api/sonic/analyser")).json()["first"] == len(listed)


async def test_a_folder_that_cant_be_written_to(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    owner, _ = await owner_with_library(app, plex)
    assert await _write(tmp_path / "none" / "sonic.db") is None  # (no analyser set up)
    folder = tmp_path / "ro"
    folder.mkdir()
    folder.chmod(0o500)
    try:
        note = await _write(folder / "sonic.db")
    finally:
        folder.chmod(0o700)
    assert note is not None and note["problem"] == "read-only"
    assert (await owner.get(URL)).json()["problem"] == "read-only"
