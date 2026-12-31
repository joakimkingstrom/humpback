"""A request gives its database connection back when its handler returns, so tracks being
played (a response open for minutes) can't use up the pool and stop the app for everyone."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from fastapi import FastAPI

from humpback import db, origins
from tests.fakes import CSRF, FakePlex, client_for
from tests.own import owner_with_own_library

pytestmark = pytest.mark.db

PLAYER = "test-player-0001"


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    """The address the test adds is forgotten after it, so the next test doesn't have it."""
    yield
    origins.forget()


@pytest.fixture
async def two_connections(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    """The app's pool is two connections, and a request that can't have one fails: not too
    soon, as on a busy machine the streams take a while to have had their turns."""
    real = db.create_async_engine
    await db.get_engine().dispose()
    monkeypatch.setattr(
        db,
        "create_async_engine",
        # (Over whatever size the settings give it.)
        lambda url, **kw: real(
            url, **{**kw, "pool_size": 2, "max_overflow": 0, "pool_timeout": 20}
        ),
    )
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()
    yield
    await db.get_engine().dispose()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()


async def test_open_streams_hold_no_connection(
    two_connections: None, app: FastAPI, plex: FakePlex
) -> None:
    owner, sid = await owner_with_own_library(app)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": 2000}
    assert (await owner.put("/api/admin/sharing", json=on, headers=CSRF)).status_code == 200
    made = await owner.post(
        f"/api/libraries/{sid}/shares",
        json={"kind": "album", "item_key": 200, "expiry": "never"},
        headers=CSRF,
    )
    assert made.status_code == 201, made.text

    # The media service sends the start of a file, then nothing more until it's told to.
    playing, finish = 0, asyncio.Event()

    async def file() -> AsyncIterator[bytes]:
        nonlocal playing
        yield b"start"
        playing += 1
        await finish.wait()
        yield b"end"

    for route in plex.router.routes:
        if route.pattern and "media:8081/file" in str(route.pattern):
            route.side_effect = lambda _request: httpx.Response(200, content=file())

    stranger = client_for(app)
    mine = f"/api/libraries/{sid}/player/tracks/300/stream"
    shared = f"/api/s/{made.json()['token']}/tracks/0/stream"
    streams = [
        *(asyncio.create_task(owner.get(mine, params={"player": PLAYER})) for _ in range(3)),
        # (Further into the track: not a new play, so nothing is written first.)
        *(
            asyncio.create_task(stranger.get(shared, headers={"Range": "bytes=5-"}))
            for _ in range(3)
        ),
    ]
    try:
        async with asyncio.timeout(40):
            while playing < len(streams):
                await asyncio.sleep(0.01)
                for s in streams:
                    if s.done():
                        pytest.fail(
                            f"A stream ended before its time: {s.exception() or s.result()}"
                        )
        # Six tracks playing, two connections: the rest of the app answers all the same.
        assert (await owner.get("/api/auth/me")).status_code == 200
        assert (await owner.get(f"/api/libraries/{sid}/library/tracks")).status_code == 200
    finally:
        finish.set()
    for resp in await asyncio.gather(*streams):
        assert resp.status_code == 200 and resp.content == b"startend"
    assert (await owner.get("/api/shares")).json()[0]["bytes_sent"] == 3 * len(b"startend")
