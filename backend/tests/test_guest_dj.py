"""The DJs that play along with anything (Plekstender's bridge, and the Plex DJs as Plexamp has
them), and the Plex DJs on a station."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from plekstender.db import get_sessionmaker
from plekstender.db.models import Album
from tests.fakes import CSRF, FakePlex, sign_in
from tests.test_sync import connect, owner_with_library, run_queued_syncs

pytestmark = pytest.mark.db

# The fake library: 300-301 Radiohead's OK Computer (1997), 302-303 its OKNOTOK (2017),
# 304 Portishead's Dummy (1994), 305 Secret Band (2020, hidden from the friend).


async def test_a_dj_on_what_plays(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/radio/dj"

    close: list[bool] = []

    async def dj(name: str, after: int, **more: Any) -> list[int]:
        got = await owner.post(url, json={"dj": name, "after": after, **more}, headers=CSRF)
        assert got.status_code == 200, got.text
        songs = got.json()["songs"]
        assert all(s["bridge"] for s in songs)  # (all put in by the DJ)
        close.append(got.json()["close"])
        return [s["rating_key"] for s in songs]

    plex.library.nearest[300] = [301, 302, 304]
    # Gemini: one of the closest-sounding (not one in the queue); freeze: two like it, in
    # order of closeness (any of the closest few: not the same ones each time).
    assert await dj("gemini", 300) in ([301], [302], [304])
    assert await dj("gemini", 300, avoid=[301]) in ([302], [304])
    frozen = await dj("freeze", 300)
    assert len(frozen) == 2 and frozen == [k for k in [301, 302, 304] if k in frozen]
    # Groupie: another by the same artist (Portishead have only the one).
    assert await dj("groupie", 300) in ([301], [302], [303])
    assert await dj("groupie", 304) == []
    # Contempo: one from the same era (give or take two years), by someone else.
    assert await dj("contempo", 300) == []
    async with get_sessionmaker()() as db:
        await db.execute(update(Album).where(Album.rating_key == 202).values(year=1996))
        await db.commit()
    assert await dj("contempo", 300) == [304]
    # The bridge: only when the next is far; stretch: a path to the next, always.
    plex.library.paths[(300, 305)] = [300, 303, 304, 302, 305]
    assert await dj("bridge", 300, next=301) == []  # (301 sounds like it)
    assert close[-1] is True  # (said, so the queue can show it)
    assert await dj("bridge", 300, next=305) in ([303], [304], [302])
    assert close[-1] is False
    assert await dj("stretch", 300, next=305) in ([303], [304], [302])
    assert await dj("bridge", 300) == []  # (nothing after it)
    assert close[-1] is False
    # The person's range for the bridge: always two here (the path has three).
    me = (await owner.get("/api/auth/me")).json()["preferences"]
    two = me | {"player": me["player"] | {"bridge_min": 2, "bridge_max": 2}}
    assert (await owner.put("/api/auth/me/preferences", json=two, headers=CSRF)).status_code == 200
    bridged = await dj("bridge", 300, next=305)
    assert len(bridged) == 2 and bridged == [k for k in [303, 304, 302] if k in bridged]
    # The fewest can't be more than the most.
    wrong = me | {"player": me["player"] | {"bridge_min": 6, "bridge_max": 3}}
    assert (
        await owner.put("/api/auth/me/preferences", json=wrong, headers=CSRF)
    ).status_code == 422
    # Not the energy arc (it needs a station), nor a track that isn't there.
    bad = await owner.post(url, json={"dj": "arc", "after": 300}, headers=CSRF)
    assert bad.status_code == 422
    assert await dj("gemini", 999) == []

    # Only what the person's own Plex account can see.
    plex.library.nearest[301] = [305, 300]
    friend, _ = await sign_in(app, plex, "friend-token")
    friend_sid = await connect(friend)
    await run_queued_syncs()
    theirs = await friend.post(
        f"/api/servers/{friend_sid}/radio/dj", json={"dj": "gemini", "after": 301}, headers=CSRF
    )
    assert [s["rating_key"] for s in theirs.json()["songs"]] == [300]


async def test_the_plex_djs_on_a_station(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/radio/next"
    keys = [300, 301, 302, 303, 304, 305]
    for k in keys:
        plex.library.nearest[k] = [x for x in keys if x != k]
        for end in keys:
            if end != k:
                plex.library.paths[(k, end)] = [k, *[x for x in keys if x not in (k, end)], end]

    async def station(dj: str, count: int = 1) -> list[dict[str, Any]]:
        spec = {"source": {"kind": "library"}, "dj": dj}
        got = await owner.post(
            url, json={"station": spec, "history": [300], "count": count}, headers=CSRF
        )
        assert got.status_code == 200, got.text
        return list(got.json()["songs"])

    # Gemini: each pick, then the one most like it.
    songs = await station("gemini")
    assert [s["bridge"] for s in songs] == [False, True]
    # Freeze: each pick, then two like it.
    assert [s["bridge"] for s in await station("freeze")] == [False, True, True]
    # Stretch: the path leading there, then the pick.
    stretched = await station("stretch")
    assert stretched[-1]["bridge"] is False and stretched[0]["bridge"] is True
    # Groupie: after a pick, another by the same artist, when there is one.
    for _ in range(3):
        songs = await station("groupie", 2)
        for before, s in pairwise(songs):
            if s["bridge"]:
                assert s["artist"] == before["artist"]


async def test_the_djs_by_our_own_analysis(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """With the setting on, what sounds alike and the path between two come from our own
    analysis; from Plex's as before for a track that hasn't been analysed, and with it off."""
    from plekstender import sonic_file
    from plekstender.config import get_settings
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_library(app, plex)
    await _folder()
    # Everything analysed but Secret Band's track (305).
    results_file(tmp_path / "sonic.db", {k: v for k, v in ON_THE_WAY.items() if k != 305})
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    url = f"/api/servers/{sid}/radio/dj"

    async def dj(name: str, after: int, **more: Any) -> list[int]:
        got = await owner.post(url, json={"dj": name, "after": after, **more}, headers=CSRF)
        assert got.status_code == 200, got.text
        return [s["rating_key"] for s in got.json()["songs"]]

    # Plex: Paranoid Android's nearest is Lucky, and it knows a way to Karma Police.
    plex.library.nearest[300] = [303]
    plex.library.nearest[305] = [300]
    plex.library.paths[(300, 303)] = [300, 302, 303]
    assert await dj("freeze", 300) == [303]
    assert await dj("stretch", 300, next=303) == [302]

    me = (await owner.get("/api/auth/me")).json()["preferences"]
    ours = me | {"player": me["player"] | {"own_ears": True}}
    assert (await owner.put("/api/auth/me/preferences", json=ours, headers=CSRF)).status_code == 200
    # Ours: only Karma Police sounds like it (Lucky is the furthest of all), and Lucky is
    # reached by way of Glory Box (Karma Police is on the way too, but it's on Paranoid
    # Android's own album: a path doesn't linger there).
    assert await dj("freeze", 300) == [301]
    assert await dj("stretch", 300, next=303) == [304]
    assert await dj("bridge", 300, next=303) == [304]
    # A track that hasn't been analysed: Plex's, as before.
    assert await dj("freeze", 305) == [300]
