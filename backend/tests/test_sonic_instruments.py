"""Which instruments the analysis hears in each track, from the analyser's words."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
from fastapi import FastAPI
from sqlalchemy import text

from humpback import sonic_file, sonic_instruments
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from tests.fakes import CSRF, FakePlex
from tests.own import connection, owner_with_own_library, signed_in
from tests.test_sonic_file import _folder, results_file
from tests.test_sonic_hear import taught
from tests.test_sync import run_queued_syncs

WORDS = """
CREATE TABLE words (name TEXT PRIMARY KEY, kind TEXT NOT NULL, phrase TEXT NOT NULL,
    model TEXT NOT NULL, dims INTEGER NOT NULL, data BLOB NOT NULL);
"""


def stretches(file: sqlite3.Connection, key: int, rows: list[list[float]]) -> None:
    file.execute(
        "UPDATE vectors SET rows = ?, data = ? WHERE kind = 'clap_windows' AND audio_id = ?",
        (len(rows), np.asarray(rows, dtype="<f2").tobytes(), f"flac-md5:{key:032x}"),
    )


def word(file: sqlite3.Connection, name: str, numbers: list[float]) -> None:
    file.execute(
        "INSERT OR REPLACE INTO words VALUES (?, 'instrument', ?, 'm', 4, ?)",
        (name, f"a {name.lower()}", np.asarray(numbers, dtype="<f2").tobytes()),
    )


async def test_instruments_are_heard_where_they_stand_out(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    owner, sid = await owner_with_own_library(app)
    friend = await signed_in(app, "friend", admin=owner)
    friend_sid = await connection(friend)
    await run_queued_syncs()
    library_id = await _folder()
    path = tmp_path / "sonic.db"
    results_file(path, {k: [1, 0, 0, 0] for k in (300, 301, 303, 304, 305)})
    url = f"/api/libraries/{sid}/sonic/instruments"
    async with get_sessionmaker()() as db:
        assert await sonic_file.read(db, path, get_settings().data_dir) == {library_id: 5}
        # An analyser that doesn't know the words yet: nothing to hear.
        assert await sonic_instruments.hear(db, path, library_id) == 0
        assert await sonic_instruments.hear(db, path, library_id) is None  # (nothing new)
    assert (await owner.get(url)).json() == []

    # Every stretch sounds a little like an organ (the phrase scores on everything); only
    # Lucky's second half, and one stretch in ten of Glory Box, stand out. The sax is all
    # over Karma Police and nowhere else.
    plain = [0.3, 0, 0, 1.0]
    file = sqlite3.connect(path)
    file.executescript(WORDS)
    word(file, "Hammond organ", [1, 0, 0, 0])
    word(file, "Saxophone", [0, 1, 0, 0])
    for key in (300, 305):
        stretches(file, key, [plain] * 10)
    stretches(file, 303, [plain] * 5 + [[1.0, 0, 0, 0.2]] * 5)
    stretches(file, 304, [plain] * 9 + [[1.0, 0, 0, 0.2]])
    stretches(file, 301, [[0.3, 1.0, 0, 0.3]] * 10)
    file.commit()
    file.close()
    async with get_sessionmaker()() as db:
        assert await sonic_instruments.hear(db, path, library_id) == 3
        rows = (
            await db.execute(
                text("SELECT name, audio_id, share, along FROM track_instruments ORDER BY 1, 2")
            )
        ).all()
    heard = {
        (name, int(audio.split(":")[1], 16)): (share, along) for name, audio, share, along in rows
    }
    assert set(heard) == {("Hammond organ", 303), ("Hammond organ", 304), ("Saxophone", 301)}
    share, along = heard[("Hammond organ", 303)]
    assert share == 0.5 and along[:5] == "00000" and min(along[5:]) >= "3"
    assert heard[("Hammond organ", 304)][0] == 0.1 and heard[("Saxophone", 301)][0] == 1.0

    # Listed with the tracks that have it in a fifth of them or more (so not Glory Box).
    assert (await owner.get(url)).json() == [
        {"name": "Hammond organ", "tracks": 1},
        {"name": "Saxophone", "tracks": 1},
    ]
    found = (await owner.get(f"{url}/Hammond organ")).json()
    assert [(f["track"]["item_key"], f["share"], f["along"]) for f in found] == [(303, 0.5, along)]
    assert found[0]["track"]["title"] == "Lucky"
    assert (await owner.get(f"{url}/Theremin")).json() == []
    # And with what else is known about a track, for anyone who can see it.
    sound = (await friend.get(f"/api/libraries/{friend_sid}/sonic/tracks/303")).json()
    assert sound["instruments"] == [{"name": "Hammond organ", "share": 0.5, "along": along}]
    sound = (await owner.get(f"/api/libraries/{sid}/sonic/tracks/304")).json()
    assert sound["instruments"] == []
    # Which tracks is for the server's owner, as the rounds are; the list is for everyone.
    theirs = f"/api/libraries/{friend_sid}/sonic/instruments"
    assert (await friend.get(f"{theirs}/Hammond organ")).status_code == 403
    assert [i["name"] for i in (await friend.get(theirs)).json()] == ["Hammond organ", "Saxophone"]

    # As a rule in a playlist: only the tracks it's heard in, as much as asked (a touch lets
    # Glory Box in). A track not analysed is left out; one chosen by hand stays.
    async def preview(**rule: object) -> set[int]:
        got = await friend.post(
            f"/api/libraries/{friend_sid}/playlists/preview",
            json={"whole_library": True, "limit": None, "rules": {"instrument": rule}},
            headers=CSRF,
        )
        assert got.status_code == 200, got.text
        return {s["item_key"] for s in got.json()["songs"]}

    assert await preview(name="Hammond organ") == {303}
    assert await preview(name="Hammond organ", much=0) == {303, 304}
    assert await preview(name="Hammond organ", much=4) == set()
    assert await preview(name="Theremin") == set()

    # An instrument radio plays nothing else, however long it goes on.
    station = {"source": {"kind": "library"}, "dj": "none", "instrument": {"name": "Saxophone"}}
    got = await friend.post(
        f"/api/libraries/{friend_sid}/radio/next",
        json={"station": station, "count": 5},
        headers=CSRF,
    )
    assert [s["item_key"] for s in got.json()["songs"]] == [301]
    station["instrument"] = {"name": "Hammond organ", "much": 0}
    got = await friend.post(
        f"/api/libraries/{friend_sid}/radio/next",
        json={"station": station, "count": 5},
        headers=CSRF,
    )
    assert {s["item_key"] for s in got.json()["songs"]} == {303, 304}

    # And any station can leave out what something is heard in, from that much up: Lucky
    # (half of it) goes at "some"; Glory Box (a tenth) only at "a touch".
    async def without(much: int) -> set[int]:
        station = {
            "source": {"kind": "library"},
            "dj": "none",
            "without": [{"name": "Hammond organ", "much": much}, {"name": "Theremin"}],
        }
        got = await friend.post(
            f"/api/libraries/{friend_sid}/radio/next",
            json={"station": station, "count": 9},
            headers=CSRF,
        )
        assert got.status_code == 200, got.text
        return {s["item_key"] for s in got.json()["songs"]}

    everything = await without(4)
    assert {303, 304} < everything
    assert await without(1) == everything - {303}
    assert await without(0) == everything - {303, 304}

    # Taught that a Hammond plays from a 6 up, it's heard again by that line: not in Lucky's
    # 5s, nor in Glory Box's one stretch, so in no track at all. The saxophone stays.
    assert along == "0000055555"
    await taught(library_id, "Hammond organ", [(6, True)] * 15 + [(5, False)] * 15)
    async with get_sessionmaker()() as db:
        assert await sonic_instruments.hear(db, path, library_id) == 1
        assert await sonic_instruments.hear(db, path, library_id) is None  # (nothing new)
    assert (await owner.get(url)).json() == [
        {"name": "Hammond organ", "tracks": 0},
        {"name": "Saxophone", "tracks": 1},
    ]
    assert await preview(name="Hammond organ", much=0) == set()
