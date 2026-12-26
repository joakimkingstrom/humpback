"""Tracks under 90 seconds (skits, intros, talk): never picked by a radio or a DJ, and their
ratings count for nothing; but played, shown, and put in playlists by hand like any other."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import update

from humpback import achievements, sonic_file
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Track, UserItemState
from humpback.history import insights
from humpback.library.queries import SHORT_MS, is_short
from tests import pickers
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library
from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

pytestmark = pytest.mark.db


async def lasts(ms: int | None, *keys: int) -> None:
    async with get_sessionmaker()() as db:
        await db.execute(update(Track).where(Track.item_key.in_(keys)).values(duration_ms=ms))
        await db.commit()


async def preview(client: httpx.AsyncClient, sid: int, **definition: Any) -> list[int]:
    url = f"/api/libraries/{sid}/playlists/preview"
    resp = await client.post(url, json=definition, headers=CSRF)
    assert resp.status_code == 200, resp.text
    return sorted(s["item_key"] for s in resp.json()["songs"])


def test_how_short() -> None:
    lengths = (None, 0, 1, SHORT_MS - 1, SHORT_MS)
    assert [is_short(ms) for ms in lengths] == [False, False, True, True, False]


async def test_radios(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    await lasts(80_000, 303)
    await lasts(None, 304)  # (its length isn't known: it isn't taken for short)
    library = {"source": {"kind": "library"}, "dj": "none"}
    picked = {s["item_key"] for s in await pickers.station(owner, sid, library, count=10)}
    assert 303 not in picked and {300, 304} <= picked
    # A radio started from a short track starts with it.
    from_it = {"source": {"kind": "song", "ref": 303}, "dj": "none"}
    first, *rest = await pickers.station(owner, sid, from_it, count=3)
    assert first["item_key"] == 303 and rest


async def test_djs_and_moar(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    owner, sid = await owner_with_own_library(app)
    await _folder()
    results_file(tmp_path / "sonic.db", ON_THE_WAY)
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    # Glory Box is the way from Paranoid Android to Lucky, until it's short.
    assert [s.item_key for s in (await pickers.dj(owner, sid, "bridge", 300, 303)).songs] == [304]
    await lasts(80_000, 301, 302, 304)
    assert (await pickers.dj(owner, sid, "bridge", 300, 303)).songs == []
    # The Encore and MOAR! have only Lucky left of Radiohead's others.
    for _ in range(5):
        encore = (await pickers.dj(owner, sid, "twofer", 300)).songs
        assert [s.item_key for s in encore] == [303]
    more = await pickers.moar_pick(owner, sid, 300)
    assert more is not None and more.item_key == 303
    assert await pickers.moar_pick(owner, sid, 300) is None


async def test_ratings(app: FastAPI, plex: FakePlex) -> None:
    """Paranoid Android, rated ten, turns out to be short."""
    owner, sid = await owner_with_own_library(app)
    user_id = (await owner.get("/api/auth/me")).json()["id"]
    rated: dict[str, Any] = {"min_rating": 8, "include_unrated": False}
    long_ago = dt.datetime.now(dt.UTC) - dt.timedelta(days=900)
    async with get_sessionmaker()() as db:
        await db.execute(
            update(UserItemState)
            .where(UserItemState.user_id == user_id, UserItemState.item_key == 300)
            .values(last_viewed_at=long_ago, last_listened_at=None)
        )
        await db.commit()

    async def forgotten() -> list[int]:
        async with get_sessionmaker()() as db:
            songs, _ = await insights.rediscover(db, user_id, sid, ["1"], "forgotten")
            return [s.item_key for s in songs]

    async def share() -> int:
        async with get_sessionmaker()() as db:
            return (await achievements.metrics(db, user_id))["rated_share"]

    async def to_rate() -> list[int]:
        body = {"kind": "track", "pool": "all", "order": "popular", "limit": 50}
        url = f"/api/libraries/{sid}/rate/queue"
        return [i["item_key"] for i in (await owner.post(url, json=body, headers=CSRF)).json()]

    assert await preview(owner, sid, artists=[100], rules=rated) == [300]
    assert 300 in await to_rate() and await share() > 0

    await lasts(80_000, 300)
    # Not where ratings decide, nor in a mix of the whole library...
    assert await preview(owner, sid, artists=[100], rules={"min_rating": 8}) == [301, 303]
    assert 300 not in await preview(owner, sid, whole_library=True)
    assert 300 not in await to_rate() and await share() == 0
    assert await forgotten() == []
    # ...but with the artist's tracks, and wherever it's chosen by hand.
    assert await preview(owner, sid, artists=[100]) == [300, 301, 303]
    assert await preview(owner, sid, tracks=[300], artists=[101], rules=rated) == [300]
    # Its own rating is there to see, and to change.
    seen = (await owner.get(f"/api/libraries/{sid}/ratings/300")).json()
    assert seen["user_rating"] == 10
