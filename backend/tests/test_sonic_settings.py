"""What's asked of the analyser, chosen in Settings and written beside its results file by
the worker: the level, quick first, how many at once, and the most played first."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
from fastapi import FastAPI
from sqlalchemy import text

from humpback import sonic_dials, sonic_file, sonic_own, sonic_settings, sonic_words
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from tests.fakes import FakePlex
from tests.own import owner_with_own_library
from tests.test_sonic_file import SOUNDS, _folder, results_file
from tests.test_sync import CSRF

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
                    " WHERE item_key = :k AND item_type = 'track'"
                ),
                {"k": key, "n": count},
            )
            assert done.rowcount == 1  # type: ignore[attr-defined]
        await db.commit()


async def test_the_choices_reach_the_analyser(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    owner, _ = await owner_with_own_library(app)
    await _folder()
    path = tmp_path / "sonic.db"

    # Nothing chosen: no settings file (how the analyser was started stands).
    assert (await owner.get(URL)).json() == {
        "level": None,
        "quick_first": None,
        "jobs": None,
        "on": None,
        "looked_at": None,
        "levels": {},
        "first": 0,
        "tracks": 6,
        "benchmark": None,
        "problem": None,
    }
    # (The tracks to analyse: a paired server's shared ones have no file here.)
    async with get_sessionmaker()() as db:
        await db.execute(text("UPDATE tracks SET section_key = 'shared' WHERE item_key = 305"))
        await db.commit()
    assert (await owner.get(URL)).json()["tracks"] == 5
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
    # Switched on (the analyser waits for that, as compose.yaml starts it), and off again.
    put = await owner.put(
        URL, json={"level": "quick", "quick_first": True, "on": True}, headers=CSRF
    )
    assert put.json()["on"] is True
    await _write(path)
    assert json.loads((tmp_path / "settings.json").read_text())["on"] is True
    await owner.put(URL, json={"level": "quick", "quick_first": True, "on": False}, headers=CSRF)
    await _write(path)
    assert json.loads((tmp_path / "settings.json").read_text())["on"] is False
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
    owner, _ = await owner_with_own_library(app)
    await _folder()
    # Lucky the most, then Glory Box (Portishead's only one played).
    await _played({303: 9, 304: 4, 300: 1})
    await _write(tmp_path / "sonic.db")
    listed = (tmp_path / "first.txt").read_text().splitlines()
    # The played tracks, the most played first, as the analyser sees them...
    assert listed[:3] == ["/music/303.flac", "/music/304.flac", "/music/300.flac"]
    # ...then the rest by the artists played (Radiohead's others), and nobody else's.
    async with get_sessionmaker()() as db:
        rows = await db.execute(text("SELECT item_key, artist_item_key FROM tracks"))
        artist = dict(rows.all())
    rest = {f"/music/{k}.flac" for k, a in artist.items() if a in (artist[303], artist[304])}
    assert set(listed) == rest and len(listed) == len(rest)
    assert (await owner.get("/api/sonic/analyser")).json()["first"] == len(listed)


async def test_a_folder_that_cant_be_written_to(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    owner, _ = await owner_with_own_library(app)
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


async def test_a_dials_first_guess_from_the_words_at_its_ends(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    """The worker asks the analyser for the words at each dial's ends, reads their numbers
    back, and the dial has its places from them before anyone has answered."""
    owner, sid = await owner_with_own_library(app)
    library_id = await _folder()
    path = tmp_path / "sonic.db"
    data_dir = get_settings().data_dir
    results_file(path, SOUNDS)
    async with get_sessionmaker()() as db:
        assert await sonic_file.read(db, path, data_dir) == {library_id: 4}
        await sonic_settings.write(db, path, data_dir)
    asked = json.loads((tmp_path / "words.json").read_text())["dial"]
    assert asked["heavy|low|0"] == "soft" and asked["heavy|high|1"] == "heavy music"
    assert asked["energy|high|4"] == "a energetic track"
    assert asked["happy|low|1"] == "sad music" and asked["electronic|high|0"] == "electronic"
    assert len(asked) == 5 * 2 * len(sonic_words.TEMPLATES)
    # Not worked out yet: no guess, no places.
    async with get_sessionmaker()() as db:
        assert await sonic_dials.place(db, data_dir, library_id) == {
            "heavy": 0,
            "energy": 0,
            **dict.fromkeys(sonic_own.PRESETS, 0),
        }

    # The analyser has worked out heavy's (soft sounds like Lucky, heavy like Paranoid Android).
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE words (name TEXT PRIMARY KEY, kind TEXT NOT NULL, phrase TEXT NOT NULL,"
        " model TEXT NOT NULL, dims INTEGER NOT NULL, data BLOB NOT NULL)"
    )
    for name, phrase in asked.items():
        if name.startswith("heavy|"):
            numbers = [1, 0, 0, 0] if "|high|" in name else [0, 0, 1, 0]
            data = np.asarray(numbers, dtype="<f2").tobytes()
            con.execute("INSERT INTO words VALUES (?, 'dial', ?, 'm', 4, ?)", (name, phrase, data))
    con.commit()
    con.close()
    async with get_sessionmaker()() as db:
        await sonic_settings.write(db, path, data_dir)
        assert sonic_words.start(data_dir, "heavy") is not None
        assert sonic_words.start(data_dir, "energy") is None
        assert await sonic_dials.place(db, data_dir, library_id) == {"heavy": 4}
        rows = await db.execute(text("SELECT item_key, heavy FROM track_analyses"))
        places = dict(rows.all())
        assert await sonic_dials.place(db, data_dir, library_id) == {}  # (nothing new)
    assert places[300] == 1.0 and places[303] == -1.0 and places[303] < places[301] < places[304]
    url = f"/api/libraries/{sid}/sonic"
    assert (await owner.get(url)).json()["dials"] == ["heavy"]
    result = (await owner.get(f"{url}/heavier")).json()
    assert (result["guess"], result["guess_from"], result["placed"]) == (True, "words", 4)
    assert (await owner.get(f"{url}/heavier", params={"dial": "energy"})).json()["guess"] is False

    # A dial of the server's own is asked for by its two names, as soon as it's made.
    made = await owner.post(f"{url}/dials", json={"low": "Dark", "high": "Bright"}, headers=CSRF)
    async with get_sessionmaker()() as db:
        await sonic_settings.write(db, path, data_dir)
    asked = json.loads((tmp_path / "words.json").read_text())["dial"]
    assert asked[f"{made.json()['slug']}|high|3"] == "music that sounds bright"
