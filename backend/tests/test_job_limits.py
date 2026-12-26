"""Every job runs within a time limit, and a scheduled job that keeps failing rests
(humpback.worker.limits)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from humpback.worker import app, limits


def _context(task: str = "look_up", queue: str = "maintenance", scheduled: bool = True) -> Any:
    kwargs = {"timestamp": 1797878400} if scheduled else {}
    return SimpleNamespace(
        job=SimpleNamespace(task_name=f"humpback.worker.{task}", queue=queue, task_kwargs=kwargs)
    )


@pytest.fixture(autouse=True)
def _forgotten() -> None:
    limits._failing.clear()


def _failing() -> Any:
    async def fails() -> None:
        raise RuntimeError("could not resize shared memory segment")

    return fails


async def test_every_job_runs_within_its_limit() -> None:
    assert app.worker_defaults["worker_middleware"] == [limits.limited]

    async def quick() -> str:
        return "done"

    assert await limits.limited(quick, _context(), None) == "done"  # type: ignore[arg-type]


async def test_a_job_over_its_limit_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(limits, "USUAL_S", 0.1)

    async def never() -> None:
        await asyncio.sleep(60)

    with pytest.raises(TimeoutError, match="look_up took over"):
        await limits.limited(never, _context(), None)  # type: ignore[arg-type]


def test_whole_library_queues_have_longer() -> None:
    assert limits.limit_for("maintenance") == 60 * 60
    for queue in ("files", "imports", "sync", "artwork"):
        assert limits.limit_for(queue) == 12 * 60 * 60


async def test_a_scheduled_job_that_keeps_failing_rests_longer_each_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    monkeypatch.setattr(limits, "_now", lambda: now[0])
    ran = []

    async def fails() -> None:
        ran.append(now[0])
        raise RuntimeError("could not resize shared memory segment")

    for _ in range(3):
        with pytest.raises(RuntimeError):
            await limits.limited(fails, _context(), None)  # type: ignore[arg-type]
    # Three in a row: an hour off, its runs skipped.
    assert await limits.limited(fails, _context(), None) is None  # type: ignore[arg-type]
    assert len(ran) == 3
    now[0] += 60 * 60
    with pytest.raises(RuntimeError):
        await limits.limited(fails, _context(), None)  # type: ignore[arg-type]
    # Then six hours, then a day at a time.
    now[0] += 5 * 60 * 60
    assert await limits.limited(fails, _context(), None) is None  # type: ignore[arg-type]
    now[0] += 60 * 60
    with pytest.raises(RuntimeError):
        await limits.limited(fails, _context(), None)  # type: ignore[arg-type]
    assert limits._failing["humpback.worker.look_up"].rest_until == now[0] + 24 * 60 * 60

    # Once it works again, it's forgotten.
    async def works() -> str:
        return "done"

    now[0] += 24 * 60 * 60
    assert await limits.limited(works, _context(), None) == "done"  # type: ignore[arg-type]
    assert "humpback.worker.look_up" not in limits._failing


async def test_a_success_in_between_starts_the_count_again() -> None:
    async def works() -> None:
        return None

    for _ in range(2):
        with pytest.raises(RuntimeError):
            await limits.limited(_failing(), _context(), None)  # type: ignore[arg-type]
    await limits.limited(works, _context(), None)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError):
        await limits.limited(_failing(), _context(), None)  # type: ignore[arg-type]
    assert limits._failing["humpback.worker.look_up"].times == 1


async def test_jobs_asked_for_never_rest() -> None:
    # (A scan someone asked for runs when asked, however the last ones went.)
    for _ in range(5):
        with pytest.raises(RuntimeError):
            await limits.limited(_failing(), _context(scheduled=False), None)  # type: ignore[arg-type]
    assert limits._failing == {}


async def test_procrastinate_runs_jobs_through_it(monkeypatch: pytest.MonkeyPatch) -> None:
    from procrastinate import App
    from procrastinate.testing import InMemoryConnector

    monkeypatch.setattr(limits, "USUAL_S", 0.2)
    jobs = App(connector=InMemoryConnector(), worker_defaults=app.worker_defaults)

    @jobs.task(name="humpback.worker.stuck", queue="maintenance")
    async def stuck() -> None:
        await asyncio.sleep(60)

    async with jobs.open_async():
        await stuck.defer_async()
        await asyncio.wait_for(jobs.run_worker_async(wait=False), 10)
        rows = list(jobs.connector.jobs.values())  # type: ignore[attr-defined]
    assert [row["status"] for row in rows] == ["failed"]
