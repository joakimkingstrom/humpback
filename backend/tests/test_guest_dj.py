"""The DJ that plays along with anything: the bridge."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from humpback.api.schemas import StationSpec
from humpback.db import get_sessionmaker
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library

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
    url = f"/api/libraries/{sid}/radio/dj"
    close: list[bool] = []

    async def dj(name: str, after: int, **more: Any) -> list[int]:
        got = await owner.post(url, json={"dj": name, "after": after, **more}, headers=CSRF)
        assert got.status_code == 200, got.text
        songs = got.json()["songs"]
        assert all(s["bridge"] for s in songs)  # (all put in by the DJ)
        close.append(got.json()["close"])
        return [s["rating_key"] for s in songs]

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
        bad = await owner.post(url, json={"dj": gone, "after": 300}, headers=CSRF)
        assert bad.status_code == 422
    assert await dj("bridge", 999, next=300) == []


def test_a_station_saved_with_a_dj_thats_gone_has_the_bridge() -> None:
    for gone in ("stretch", "gemini", "freeze", "contempo", "groupie"):
        assert StationSpec.model_validate({"dj": gone}).dj == "bridge"
    assert StationSpec.model_validate({"dj": "arc"}).dj == "arc"
