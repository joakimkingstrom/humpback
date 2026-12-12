"""The DJ that plays along with anything: the bridge."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from humpback.api.schemas import StationSpec
from humpback.db import get_sessionmaker
from tests.fakes import CSRF, FakePlex
from tests.test_sync import owner_with_library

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
    # The bridge: only when the next is far.
    plex.library.paths[(300, 305)] = [300, 303, 304, 302, 305]
    assert await dj("bridge", 300, next=301) == []  # (301 sounds like it)
    assert close[-1] is True  # (said, so the queue can show it)
    assert await dj("bridge", 300, next=305) in ([303], [304], [302])
    assert close[-1] is False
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
    # Not the energy arc (it needs a station), nor one of the DJs there were, nor a track
    # that isn't there.
    for gone in ("arc", "gemini"):
        bad = await owner.post(url, json={"dj": gone, "after": 300}, headers=CSRF)
        assert bad.status_code == 422
    assert await dj("bridge", 999, next=300) == []


def test_a_station_saved_with_a_dj_thats_gone_has_the_bridge() -> None:
    for gone in ("stretch", "gemini", "freeze", "contempo", "groupie"):
        assert StationSpec.model_validate({"dj": gone}).dj == "bridge"
    assert StationSpec.model_validate({"dj": "arc"}).dj == "arc"


async def test_the_bridge_by_our_own_analysis(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """With the setting on, what sounds alike and the path between two come from our own
    analysis; from Plex's as before for a track that hasn't been analysed, and with it off."""
    from humpback import sonic_file
    from humpback.config import get_settings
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

    # Plex knows a way from Paranoid Android to Lucky by Karma Police's remaster.
    plex.library.paths[(300, 303)] = [300, 302, 303]
    assert await dj("bridge", 300, next=303) == [302]

    me = (await owner.get("/api/auth/me")).json()["preferences"]
    ours = me | {"player": me["player"] | {"own_ears": True}}
    assert (await owner.put("/api/auth/me/preferences", json=ours, headers=CSRF)).status_code == 200
    # Ours: Lucky is reached by way of Glory Box (Karma Police is on the way too, but it's
    # on Paranoid Android's own album: a path doesn't linger there).
    assert await dj("bridge", 300, next=303) == [304]
