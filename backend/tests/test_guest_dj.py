"""The DJ that plays along with anything: the bridge."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from humpback.api.schemas import GuestDj, QueueDjIn, StationSpec
from humpback.db import get_sessionmaker
from tests import pickers
from tests.fakes import CSRF, FakePlex
from tests.own import change, owner_with_own_library

pytestmark = pytest.mark.db

# The fake library: 300-301 Radiohead's OK Computer (1997), 302-303 its OKNOTOK (2017),
# 304 Portishead's Dummy (1994), 305 Secret Band (2020, hidden from the friend).


async def test_a_dj_on_what_plays(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """What sounds alike and the way between two come from our own analysis."""
    from humpback import sonic_file
    from humpback.config import get_settings
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_own_library(app)
    await _folder()
    # Everything analysed but Secret Band's track (305).
    results_file(tmp_path / "sonic.db", {k: v for k, v in ON_THE_WAY.items() if k != 305})
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    close: list[bool] = []

    async def dj(name: GuestDj, after: int, **more: Any) -> list[int]:
        got = await pickers.dj(owner, sid, name, after, **more)
        assert all(s.bridge for s in got.songs)  # (all put in by the DJ)
        close.append(got.close)
        return [s.item_key for s in got.songs]

    # The bridge: only when the next is far.
    assert await dj("bridge", 300, next=301) == []  # (Karma Police sounds like it)
    assert close[-1] is True  # (said, so the queue can show it)
    # Lucky is reached by way of Glory Box (Karma Police is on the way too, but it's on
    # Paranoid Android's own album: a path doesn't linger there).
    assert await dj("bridge", 300, next=303) == [304]
    assert close[-1] is False
    assert await dj("bridge", 300) == []  # (nothing after it)
    assert close[-1] is False
    # A track that hasn't been analysed: no way to it is known.
    assert await dj("bridge", 300, next=305) == []
    me = (await owner.get("/api/auth/me")).json()["preferences"]
    # The fewest can't be more than the most.
    wrong = me | {"player": me["player"] | {"bridge_min": 6, "bridge_max": 3}}
    assert (
        await owner.put("/api/auth/me/preferences", json=wrong, headers=CSRF)
    ).status_code == 422
    # Not the energy arc (it needs a station), nor one of the DJs there were, nor a track
    # that isn't there.
    for gone in ("arc", "gemini"):
        with pytest.raises(ValidationError):
            QueueDjIn.model_validate({"dj": gone})
    assert await dj("bridge", 999, next=300) == []


def test_a_station_can_have_any_dj() -> None:
    every = ("none", "bridge", "arc", "stretch", "freeze", "contempo", "twofer", "groupie")
    for dj in (*every, "friends"):
        assert StationSpec.model_validate({"dj": dj}).dj == dj
    # One there was while a Plex library could play, and isn't now: the bridge.
    assert StationSpec.model_validate({"dj": "gemini"}).dj == "bridge"


async def test_the_djs_that_put_one_in(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """The Stagehand, the Residency, the Revival Night, the Encore, the Groupie and the Plus
    One: one track after each of yours."""
    import datetime as dt

    from sqlalchemy import text

    from humpback import sonic_file
    from humpback.config import get_settings
    from humpback.db.models import BandMembers, SonicNeighbour
    from tests.own import RADIOHEAD
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_own_library(app)
    await _folder()
    results_file(tmp_path / "sonic.db", {k: v for k, v in ON_THE_WAY.items() if k != 305})
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)

    async def dj(name: GuestDj, after: int, **more: Any) -> list[int]:
        got = await pickers.dj(owner, sid, name, after, **more)
        assert got.close is False
        return [s.item_key for s in got.songs]

    # The Stagehand: one from the middle of the way (Glory Box, as the bridge has it).
    assert await dj("stretch", 300, next=303) == [304]
    assert await dj("stretch", 300) == []  # (nothing after it)
    # The Residency: what sounds like the one playing; nothing when that's in the queue.
    assert await dj("freeze", 300) == [301]
    assert await dj("freeze", 300, avoid=[301]) == []
    # The Revival Night: from the same few years (OK Computer, 1997: not Dummy, 1994).
    assert await dj("contempo", 300) == [301]
    # (OKNOTOK's year: but its Karma Police is on OK Computer too, and it's a compilation.)
    assert await dj("contempo", 303) == []
    assert await dj("contempo", 304) == []
    # The Encore: another of the same artist's, never the same track again.
    assert await dj("twofer", 300) in ([301], [302], [303])
    assert await dj("twofer", 300, avoid=[301, 302]) == [303]
    assert await dj("twofer", 304) == []  # (Portishead has one here)

    # The Groupie: nothing without a circle; then the artists who sound like them, the band's
    # members, and their other bands.
    assert await dj("groupie", 300) == []
    now = dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        db.add(SonicNeighbour(library_id=sid, artist_item_key=100, neighbour_item_key=101, rank=1))
        await db.commit()
    assert await dj("groupie", 300) == [304]
    async with get_sessionmaker()() as db:
        await db.execute(text("DELETE FROM sonic_neighbours"))
        # Secret Band: another band of one of Radiohead's members.
        await db.execute(
            text(
                "UPDATE artists SET mbid = 'secret-band' WHERE library_id = :sid AND item_key = 102"
            ),
            {"sid": sid},
        )
        thom = [{"mbid": "thom", "name": "Thom"}]
        db.add_all(
            BandMembers(mbid=band, is_group=True, checked_at=now, members=thom)
            for band in (RADIOHEAD, "secret-band")
        )
        await db.commit()
    assert await dj("groupie", 300) == [305]

    # The Plus One: none without a friend's library; then a friend's track by the same artist
    # (none of theirs sounds alike), or one of the circle's.
    assert await dj("friends", 300) == []
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "UPDATE tracks SET section_key = 'shared'"
                " WHERE library_id = :sid AND item_key IN (303, 305)"
            ),
            {"sid": sid},
        )
        await db.execute(
            text(
                "UPDATE library_connections"
                " SET music_section_keys = music_section_keys::jsonb || '[\"shared\"]'::jsonb"
            )
        )
        await db.commit()
    assert await dj("friends", 300, avoid=[303]) == [305]  # (Secret Band: the circle's)
    assert await dj("friends", 300) in ([303], [305])
    assert await dj("friends", 301, avoid=[303, 305]) == []


async def test_not_by_the_artists_just_heard(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The DJs leave out the artists of the last tracks heard (the one playing's too), while
    there's anything else to pick: in a library with as many artists as call for it."""
    from humpback import sonic_file
    from humpback.config import get_settings
    from humpback.player import guest_dj
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_own_library(app)
    await change("albums", 201, release_type="Album")  # (not a compilation: played from too)
    await _folder()
    results_file(tmp_path / "sonic.db", {k: v for k, v in ON_THE_WAY.items() if k != 305})
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)

    async def dj(name: GuestDj, after: int, **more: Any) -> list[int]:
        got = await pickers.dj(owner, sid, name, after, **more)
        return [s.item_key for s in got.songs]

    # Three artists: too few to leave any out (Paranoid Android or Glory Box after Karma Police).
    assert {(await dj("freeze", 301, avoid=[301]))[0] for _ in range(30)} == {300, 304}
    monkeypatch.setattr(guest_dj, "artist_gap", lambda _: 20)
    # Not Radiohead again after Karma Police.
    assert {(await dj("freeze", 301, avoid=[301]))[0] for _ in range(10)} == {304}
    # Unless there's nothing else: Glory Box already in the queue, Paranoid Android after all.
    assert await dj("freeze", 301, avoid=[304, 301]) == [300]
    assert await dj("contempo", 303, avoid=[303]) == [302]  # (OKNOTOK's years: Radiohead's)
    # The Encore is the same artist's by its nature.
    assert await dj("twofer", 300, avoid=[300]) in ([301], [302], [303])


async def test_in_dev_mode_the_djs_say_why(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dev mode (private/dev-mode.md): each DJ's choice, and why, in the person's DJ log."""
    from humpback import sonic_file
    from humpback.config import get_settings
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_own_library(app)
    await _folder()
    results_file(tmp_path / "sonic.db", {k: v for k, v in ON_THE_WAY.items() if k != 305})
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)

    async def dj(name: GuestDj, after: int, **more: Any) -> None:
        await pickers.dj(owner, sid, name, after, **more)

    # Outside dev mode: nothing noted, and nothing to ask.
    await dj("bridge", 300, next=303)
    assert (await owner.get("/api/dev/dj-log")).status_code == 404
    monkeypatch.setattr(get_settings(), "mode", "dev")
    assert (await owner.get("/api/dev/dj-log")).json() == []
    await dj("bridge", 300, next=301)
    await dj("bridge", 300, next=303)
    await dj("freeze", 300)
    lines = [line["text"] for line in (await owner.get("/api/dev/dj-log")).json()]
    assert lines[0].startswith("The Roadie, after ") and "Paranoid Android: nothing" in lines[0]
    assert "no bridge needed" in lines[0] and "the closest of" in lines[0]
    assert "Portishead · Glory Box" in lines[1] and "a sonic path of" in lines[1]
    assert lines[2].startswith("The Residency, after ") and "that sound alike" in lines[2]
    # (Anyone else's log is their own.)
    assert all(isinstance(line["at"], int) for line in (await owner.get("/api/dev/dj-log")).json())


@pytest.mark.db
async def test_a_dj_follows_the_radio_loosely(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """What a radio leaves out, its DJ does too; the way its dials are turned, it leans, but
    may stray when nothing else is as close."""
    from sqlalchemy import text

    from humpback import sonic_file
    from humpback.config import get_settings
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_own_library(app)
    await _folder()
    results_file(tmp_path / "sonic.db", {k: v for k, v in ON_THE_WAY.items() if k != 305})
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
        # (Lucky's heavy, the rest of Radiohead's soft.)
        await db.execute(
            text(
                "UPDATE track_analyses SET energy = 0,"
                " heavy = CASE WHEN item_key = 303 THEN 0.9 ELSE -0.9 END"
                " WHERE library_id = :sid"
            ),
            {"sid": sid},
        )
        await db.execute(text("UPDATE tracks SET popularity = 100"))
        await db.commit()

    async def dj(name: GuestDj, spec: dict[str, Any], **more: Any) -> list[int]:
        got = await pickers.dj(owner, sid, name, 300, spec=spec, **more)
        return [s.item_key for s in got.songs]

    assert await dj("stretch", {}, next=303) == [304]
    portishead = {"kind": "artist", "key": 101, "name": "Portishead"}
    assert await dj("stretch", {"left_out": [portishead]}, next=303) == []
    # Mostly the heavy one of the artist's, now and then another.
    heavy: dict[str, Any] = {"dials": {"heavy": 2}}
    picked = [await dj("twofer", heavy) for _ in range(40)]
    assert picked.count([303]) > 20
    # The only one that sounds alike is soft: it plays anyway.
    assert await dj("freeze", heavy) == [301]
