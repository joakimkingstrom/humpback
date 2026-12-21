"""Whether the web app needs another process (humpback.server_stats.busy): measured in each
web process, written with the minute's Server stats, and told to admins only when it's busy
for long."""

from __future__ import annotations

import asyncio
import datetime as dt
import time

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select

from humpback.db import get_sessionmaker
from humpback.db.models import Notification, ServerSample
from humpback.server_stats import busy, counting
from tests.own import signed_in


async def test_how_long_anything_waited_is_measured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(busy, "TICK_S", 0.02)
    monkeypatch.setattr(busy, "THREAD_EVERY", 1)
    assert busy.taken_ms() is None  # (not measuring)
    stuck = asyncio.Event()

    async def no_free_thread() -> None:
        await stuck.wait()

    task = asyncio.create_task(busy.measuring(no_free_thread))
    try:
        await asyncio.sleep(0.1)
        busy.taken_ms()
        # The event loop held up: it comes back late.
        time.sleep(0.3)  # noqa: ASYNC251 (holding the loop up, on purpose)
        await asyncio.sleep(0.05)
        assert busy.taken_ms() >= 250  # type: ignore[operator]
        # Then calm again; but no thread comes free, and that's counted as it goes.
        await asyncio.sleep(0.4)
        waited = busy.taken_ms()
        assert waited is not None and waited >= 300
        stuck.set()
        await asyncio.sleep(0.1)
        busy.taken_ms()
        await asyncio.sleep(0.1)
        assert busy.taken_ms() < 250  # type: ignore[operator]
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert busy.taken_ms() is None


def test_the_web_app_writes_its_longest_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(busy, "_worst_ms", 640.0)
    monkeypatch.setattr(counting, "_part", "web")
    web = next(r for r in counting._readings() if r["part"] == "web")
    assert web["slow_ms"] == 640.0
    monkeypatch.setattr(busy, "_worst_ms", 640.0)
    monkeypatch.setattr(counting, "_part", "worker")
    worker = next(r for r in counting._readings() if r["part"] == "worker")
    assert worker["slow_ms"] is None


def test_what_the_admins_are_told_to_do() -> None:
    assert busy.advice(1, 4, 40.0, 300 * 1024**2) == (
        "The web app runs as one process and has four cores: set WEB_WORKERS=2 and start "
        "Humpback again. Each takes about 300 MB of memory."
    )
    assert busy.advice(2, 16, None, None) == (
        "The web app runs as two processes and has 16 cores: set WEB_WORKERS=3 and start "
        "Humpback again."
    )
    assert busy.advice(2, 2, 40.0, None) == (
        "It already runs as one process for each of its two cores, so more wouldn't help."
    )
    assert busy.advice(1, 1, None, None).endswith("its one core, so more wouldn't help.")
    assert busy.advice(1, 8, 92.4, None).startswith("The whole machine was busy too (92%")


async def _minutes(now: dt.datetime, busy_ones: int, measured: int = 60) -> None:
    async with get_sessionmaker()() as db:
        await db.execute(delete(ServerSample))
        for n in range(measured):
            at = now - dt.timedelta(minutes=n + 1)
            slow = 900.0 if n < busy_ones else 40.0
            db.add(ServerSample(at=at, part="web", slow_ms=slow, memory=600 * 1024**2))
        await db.commit()


async def _told() -> Notification | None:
    async with get_sessionmaker()() as db:
        found = await db.scalar(select(Notification).where(Notification.key == busy.KEY))
        if found is not None:
            await db.refresh(found)
        return found


@pytest.mark.db
async def test_admins_are_told_once_its_busy_for_long(app: FastAPI) -> None:
    admin = await signed_in(app)
    now = dt.datetime.now(dt.UTC).replace(second=0, microsecond=0)

    async def check(workers: int = 1, cores: int = 4) -> bool:
        async with get_sessionmaker()() as db:
            return await busy.check(db, workers, cores, now)

    # Busy now and then: nothing to tell.
    await _minutes(now, busy_ones=14)
    assert not await check()
    assert await _told() is None
    # Busy for a quarter of the hour, but only just started: not judged yet.
    await _minutes(now, busy_ones=20, measured=30)
    assert not await check()
    assert await _told() is None

    # Busy for a quarter of the hour: the admins are told what to do.
    await _minutes(now, busy_ones=15)
    assert await check(workers=2)
    told = await _told()
    assert told is not None and told.user_id is None and told.level == "warning"
    assert told.title == "The web app is often busy"
    assert told.detail == (
        "Pages and the player waited for it in 15 of the last 60 minutes. The web app runs as "
        "two processes and has four cores: set WEB_WORKERS=3 and start Humpback again. Each "
        "takes about 300 MB of memory."
    )
    assert told.link == "/server"
    shown = (await admin.get("/api/notifications")).json()
    assert any(n["title"] == "The web app is often busy" for n in shown["items"])

    # Still busy: the same notification, not another.
    assert await check(workers=2)
    async with get_sessionmaker()() as db:
        assert len(list(await db.scalars(select(Notification)))) == 1

    # Calm for a while: resolved.
    await _minutes(now, busy_ones=2)
    assert not await check()
    told = await _told()
    assert told is not None and told.resolved_at is not None


@pytest.mark.db
async def test_server_stats_shows_the_busy_minutes(app: FastAPI) -> None:
    admin = await signed_in(app)
    now = dt.datetime.now(dt.UTC).replace(second=0, microsecond=0)
    await _minutes(now, busy_ones=7)
    async with get_sessionmaker()() as db:
        db.add(ServerSample(at=now, part="web", slow_ms=12.0, cpu=3.0))
        await db.commit()
    parts = {p["part"]: p for p in (await admin.get("/api/server-stats")).json()["parts"]}
    assert (parts["web"]["busy_minutes"], parts["web"]["busy_from"]) == (7, busy.BUSY_MINUTES)
