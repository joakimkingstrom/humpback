"""Sonic lookups in processes of their own: answers come back, and one that hangs or dies
holds up nobody (humpback.sonic_pool)."""

from __future__ import annotations

import math
import os
import time
from pathlib import Path

import pytest

from humpback import sonic_file, sonic_pool
from humpback.player.own_ears import OwnEars


async def test_a_lookup_is_answered() -> None:
    assert await sonic_pool.run(math.sqrt, 16.0) == 4.0


async def test_one_that_hangs_is_stopped_and_the_next_is_answered() -> None:
    await sonic_pool.run(math.sqrt, 1.0)  # (the processes started, so the limit is the sleep's)
    started = time.monotonic()
    with pytest.raises(sonic_pool.Unanswered):
        await sonic_pool.run(time.sleep, 60, limit_s=0.5)
    assert time.monotonic() - started < 5
    assert await sonic_pool.run(math.sqrt, 9.0) == 3.0


async def test_one_whose_process_dies_is_unanswered_and_the_next_is_answered() -> None:
    await sonic_pool.run(math.sqrt, 1.0)  # (answered here before: they do work)
    with pytest.raises(sonic_pool.Unanswered):
        await sonic_pool.run(os._exit, 1)
    assert await sonic_pool.run(math.sqrt, 25.0) == 5.0


async def test_where_processes_cant_start_lookups_run_in_threads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refused() -> None:
        raise PermissionError("no semaphores here")

    monkeypatch.setattr(sonic_pool, "_current", refused)
    monkeypatch.setattr(sonic_pool, "_unable", False)
    assert await sonic_pool.run(math.sqrt, 4.0) == 2.0
    assert sonic_pool._unable


async def test_unanswered_lookups_leave_the_dj_without_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    async def unanswered(fn: object, *args: object, **kwargs: object) -> object:
        raise sonic_pool.Unanswered("test")

    monkeypatch.setattr(sonic_pool, "run", unanswered)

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
