"""Heavy work in processes of its own: answers come back, and work that hangs or dies holds
up nobody (humpback.work_pool)."""

from __future__ import annotations

import asyncio
import math
import os
import time
from pathlib import Path

import pytest
from fastapi import FastAPI

from humpback import sonic_file, work_pool
from humpback.player.own_ears import OwnEars
from tests.fakes import client_for


async def test_a_lookup_is_answered() -> None:
    assert await work_pool.quick(math.sqrt, 16.0) == 4.0


async def test_one_that_hangs_is_stopped_and_the_next_is_answered() -> None:
    await work_pool.quick(math.sqrt, 1.0)  # (the processes started, so the limit is the sleep's)
    started = time.monotonic()
    with pytest.raises(work_pool.Unanswered):
        await work_pool.quick(time.sleep, 60, limit_s=0.5)
    assert time.monotonic() - started < 5
    assert await work_pool.quick(math.sqrt, 9.0) == 3.0


async def test_one_whose_process_dies_is_unanswered_and_the_next_is_answered() -> None:
    await work_pool.quick(math.sqrt, 1.0)  # (answered here before: they do work)
    with pytest.raises(work_pool.Unanswered):
        await work_pool.quick(os._exit, 1)
    assert await work_pool.quick(math.sqrt, 25.0) == 5.0


async def test_where_processes_cant_start_lookups_run_in_threads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused(self: object) -> None:
        raise PermissionError("no semaphores here")

    monkeypatch.setattr(work_pool.Pool, "_current", refused)
    monkeypatch.setattr(work_pool, "_unable", False)
    assert await work_pool.quick(math.sqrt, 4.0) == 2.0
    assert work_pool._unable


async def test_unanswered_lookups_leave_the_dj_without_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def unanswered(fn: object, *args: object, **kwargs: object) -> object:
        raise work_pool.Unanswered("test")

    monkeypatch.setattr(work_pool, "quick", unanswered)

    class Db:
        async def scalar(self, *args: object) -> str:
            return "audio-1"

        async def execute(self, *args: object) -> object:
            class Rows:
                def all(self) -> list[tuple[int, str]]:
                    return [(1, "audio-1"), (2, "audio-2")]

            return Rows()

    db = Db()
    # Nothing sounds like it, and there's no path between two, this time.
    assert await sonic_file.sounds_like(db, tmp_path, 1, 1, "effnet_track", 10) == []  # type: ignore[arg-type]
    assert await OwnEars(db, tmp_path, 1).path(1, 2) is None  # type: ignore[arg-type]


async def test_slow_work_stopped_holds_up_no_quick_work() -> None:
    await work_pool.quick(math.sqrt, 1.0)
    await work_pool.slow(math.sqrt, 1.0)
    with pytest.raises(work_pool.Unanswered):
        await work_pool.slow(time.sleep, 60, limit_s=0.5)
    # (The quick ones weren't stopped with it: their processes answer at once.)
    started = time.monotonic()
    assert await work_pool.quick(math.sqrt, 36.0) == 6.0
    assert time.monotonic() - started < 0.5


async def test_work_still_waiting_its_turn_doesnt_stop_what_runs_before_it() -> None:
    await work_pool.slow(math.sqrt, 1.0)
    running = asyncio.create_task(work_pool.slow(_slept, 1.0))
    await asyncio.sleep(0.2)
    # (Waits behind the second's sleep, and is given up on: the sleep goes on.)
    with pytest.raises(work_pool.Unanswered):
        await work_pool.slow(math.sqrt, 4.0, limit_s=0.3)
    assert await running == "slept"


def _slept(seconds: float) -> str:
    time.sleep(seconds)
    return "slept"


async def test_a_page_whose_work_was_stopped_is_asked_again_later(app: FastAPI) -> None:
    async def stopped() -> None:
        raise work_pool.Unanswered("teach")

    app.add_api_route("/api/test-stopped", stopped)
    answer = await client_for(app).get("/api/test-stopped")
    assert answer.status_code == 503
    assert answer.headers["retry-after"] == "30"
    assert answer.json() == {"detail": "That took too long. Try again in a moment."}
