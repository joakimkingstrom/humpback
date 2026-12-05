"""What the web app's processes (WEB_WORKERS) and the worker share by way of the database:
locks, turns at outside services, who does the start-up chores, a share link's counts, the
pool, and the Tailscale address."""

from __future__ import annotations

import asyncio
import datetime as dt
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from plekstender import cli, db, origins, shared, sharing
from plekstender.config import get_settings
from plekstender.db.instance import set_tailscale_url
from plekstender.db.models import ShareLink
from plekstender.player.queues import queue_lock
from tests.fakes import CSRF, FakePlex
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db


async def held_elsewhere(name: str) -> bool:
    """Whether another process (here: another connection) would find `name` taken."""
    async with db.get_engine().connect() as other:
        key = shared._key(name)
        free = await other.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": key})
        if free:
            await other.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})
        return not free


async def test_a_lock_is_one_holders_across_processes(migrated_db: None) -> None:
    assert not await held_elsewhere("thing")
    async with shared.lock("thing"):
        assert await held_elsewhere("thing")
        assert not await held_elsewhere("another thing")
    assert not await held_elsewhere("thing")
    # Let go of however the block ends.
    with pytest.raises(RuntimeError):
        async with shared.lock("thing"):
            raise RuntimeError("went wrong")
    assert not await held_elsewhere("thing")
    # A queue's writer holds its queue's, and only that one.
    async with queue_lock("7", 42):
        assert await held_elsewhere("queue:7:42")
        assert not await held_elsewhere("queue:7:43")
    assert not await held_elsewhere("queue:7:42")


async def test_turns_at_a_service_are_handed_out_one_interval_apart(
    migrated_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with db.get_sessionmaker()() as session:
        await session.execute(text("DELETE FROM rate_gates"))
        await session.commit()
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(shared.asyncio, "sleep", sleep)
    # Three callers at once (as three processes would be): the first goes now, the others
    # are given the next two turns.
    await asyncio.gather(*(shared.gate("example", 2.0) for _ in range(3)))
    assert len(waits) == 2
    assert 1.5 < min(waits) <= 2.0 and 3.5 < max(waits) <= 4.0
    # Another service has turns of its own; no interval, no waiting (and nothing asked).
    waits.clear()
    await shared.gate("another", 2.0)
    await shared.gate("example", 0)
    assert waits == []


async def test_one_process_does_the_start_up_chores(migrated_db: None) -> None:
    try:
        assert await shared.leading("chores")
        assert await shared.leading("chores")  # (it stays so)
        assert await held_elsewhere("chores")  # (another process is told no)
    finally:
        await shared.stop_leading()
    assert not await held_elsewhere("chores")
    # Someone else has it: this process doesn't lead.
    async with db.get_engine().connect() as other:
        key = shared._key("chores")
        assert await other.scalar(text("SELECT pg_try_advisory_lock(:k)"), {"k": key})
        try:
            assert not await shared.leading("chores")
        finally:
            await other.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": key})


async def test_a_share_links_counts_are_the_databases(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    origins.add("https://music.example.org")
    try:
        on = {"enabled": True, "expiry": "never", "bandwidth_mb": 2000}
        assert (await owner.put("/api/admin/sharing", json=on, headers=CSRF)).status_code == 200
        made = await owner.post(
            f"/api/servers/{sid}/shares",
            json={"kind": "album", "rating_key": 200, "expiry": "never"},
            headers=CSRF,
        )
        assert made.status_code == 201, made.text
    finally:
        origins.forget()
    link_id = made.json()["id"]
    settings = get_settings()

    async def starts(listener: str, byte_range: str | None = None) -> bool:
        async with db.get_sessionmaker()() as session:
            new = await sharing.is_new_play(session, settings, link_id, 0, listener, byte_range)
            await session.commit()
            return new

    # A play is counted once, though two processes see it start at the same moment.
    assert sorted(await asyncio.gather(starts("1.2.3.4"), starts("1.2.3.4"))) == [False, True]
    assert not await starts("1.2.3.4")
    assert await starts("5.6.7.8")  # (someone else)
    assert not await starts("9.9.9.9", "bytes=100-")  # (a seek isn't a start)
    # After a minute it's a play again.
    async with db.get_sessionmaker()() as session:
        await session.execute(
            text("UPDATE share_play_starts SET started_at = started_at - interval '61 seconds'")
        )
        await session.commit()
    assert await starts("1.2.3.4")

    async def opens(address: str) -> bool:
        async with db.get_sessionmaker()() as session:
            visitor = await sharing.seen(session, settings, link_id, address)
            new = await sharing.is_new_open(session, link_id, visitor)
            await session.commit()
            return new

    assert await opens("1.2.3.4")
    assert not await opens("1.2.3.4")  # (again within half an hour)
    assert await opens("5.6.7.8")

    # What it sent today counts towards its allowance, and yesterday's doesn't.
    async with db.get_sessionmaker()() as session:
        link = (await session.scalars(select(ShareLink))).one()
        assert not sharing.over_bandwidth(link, 1)
        await session.execute(sharing.sent(link_id, 600_000))
        await session.execute(sharing.sent(link_id, 600_000))
        await session.commit()
        await session.refresh(link)
        assert (link.bytes_sent, link.bytes_today) == (1_200_000, 1_200_000)
        assert sharing.over_bandwidth(link, 1) and not sharing.over_bandwidth(link, None)
        link.bytes_day = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=1)
        await session.commit()
        assert not sharing.over_bandwidth(link, 1)
        await session.execute(sharing.sent(link_id, 5))
        await session.commit()
        await session.refresh(link)
        assert (link.bytes_sent, link.bytes_today) == (1_200_005, 5)


@pytest.fixture
async def fresh_engine(monkeypatch: pytest.MonkeyPatch, migrated_db: None) -> AsyncIterator[None]:
    await db.get_engine().dispose()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()
    monkeypatch.setattr(db, "_processes", 1)
    yield
    await db.get_engine().dispose()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()


async def test_the_web_apps_processes_share_the_pool(fresh_engine: None) -> None:
    db.share_pool(4)
    pool: Any = db.get_engine().sync_engine.pool
    assert (pool.size(), pool._max_overflow) == (3, 5)  # (10 and 20 between four)
    await db.get_engine().dispose()
    db.get_engine.cache_clear()
    db.share_pool(32)
    pool = db.get_engine().sync_engine.pool
    assert (pool.size(), pool._max_overflow) == (2, 1)  # (never fewer)


def test_web_workers_starts_that_many_processes(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    started: list[dict[str, Any]] = []
    monkeypatch.setattr(uvicorn, "run", lambda *_a, **kw: started.append(kw))
    cli.cmd_web(None)  # type: ignore[arg-type]
    assert started[-1]["workers"] is None  # (one: uvicorn's own way)
    monkeypatch.setenv("WEB_WORKERS", "3")
    get_settings.cache_clear()
    try:
        cli.cmd_web(None)  # type: ignore[arg-type]
        assert started[-1]["workers"] == 3
    finally:
        monkeypatch.delenv("WEB_WORKERS")
        get_settings.cache_clear()


async def test_the_tailscale_address_is_learnt_from_the_database(
    clean_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The admin's Tailscale page was served by another process: this one finds the address
    in the database the first time a request comes from it."""
    origins.forget()
    monkeypatch.setattr(origins, "_asked", 0.0)
    try:
        assert not await origins.learnt("https://box.tailnet.ts.net")
        async with db.get_sessionmaker()() as session:
            await set_tailscale_url(session, "https://box.tailnet.ts.net")
            await session.commit()
        # (Asked a moment ago: not again at once, so a flood of strangers costs nothing.)
        assert not await origins.learnt("https://box.tailnet.ts.net")
        monkeypatch.setattr(origins, "_asked", 0.0)
        assert not await origins.learnt("https://elsewhere.example")
        # (One of the set, exactly: not a part of some longer address.)
        assert {"https://box.tailnet.ts.net"} <= origins.allowed(get_settings())
    finally:
        origins.forget()
