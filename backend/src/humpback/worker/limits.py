"""A time limit for every job, and a rest for a scheduled one that keeps failing.

Nothing stopped a job that never finished. It kept its place among the worker's few at
once, and a scheduled job also kept its queueing lock, so its schedule couldn't queue it
again: it stopped running, without a word, until the worker was restarted.

And nothing slowed down a scheduled job that failed every time. On staging the cover songs
job failed every ten minutes for a week (the database had too little shared memory), 144
times a day, each time a minute and a half of work before the same error.

The limits come from staging's own history (procrastinate's events, 14-21 Dec): nearly
every job takes seconds, the longest scheduled one 25 minutes; the long ones are on the
files, imports, sync and artwork queues (looking up a whole library's lyrics took 6.7
hours, a folder scan 71 minutes). A backup copies everything, to a slow disk perhaps.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from procrastinate import JobContext
    from procrastinate.middleware import AsyncCallNext
    from procrastinate.worker import Worker

log = logging.getLogger(__name__)

# How long a job may run (s): an hour, or twelve on the queues whose jobs go through a whole
# library (more than twice the longest seen).
USUAL_S = 60 * 60
LONG_S = 12 * 60 * 60
LONG_QUEUES = frozenset({"files", "imports", "sync", "artwork", "backups"})

# A scheduled job that has failed this many times in a row rests: its runs are skipped for
# an hour, then six, then a day at a time, until one succeeds.
FAILS_BEFORE_REST = 3
RESTS_S = (60 * 60, 6 * 60 * 60, 24 * 60 * 60)


def _now() -> float:
    return time.monotonic()


def limit_for(queue: str) -> float:
    return LONG_S if queue in LONG_QUEUES else USUAL_S


@dataclass
class _Failing:
    times: int = 0
    rest_until: float = 0.0


# By task, for scheduled jobs only, in this worker (a restart forgets: they're tried again).
_failing: dict[str, _Failing] = {}


def _scheduled(context: JobContext) -> bool:
    # (procrastinate gives each run of a scheduled task the time it was due, as `timestamp`.)
    return "timestamp" in context.job.task_kwargs


def _rest(times: int) -> float:
    return RESTS_S[min(times - FAILS_BEFORE_REST, len(RESTS_S) - 1)]


async def limited(call_next: AsyncCallNext, context: JobContext, worker: Worker) -> Any:
    """Runs the job within its time limit; skips a resting scheduled job."""
    job = context.job
    name = job.task_name.rsplit(".", 1)[-1]
    scheduled = _scheduled(context)
    failing = _failing.get(job.task_name) if scheduled else None
    if failing is not None and _now() < failing.rest_until:
        log.debug("%s is resting after failing %d times in a row: skipped", name, failing.times)
        return None
    limit = limit_for(job.queue)
    timeout = asyncio.timeout(limit)
    try:
        async with timeout:
            result = await call_next()
    except Exception as e:
        if timeout.expired():
            log.warning("%s took over %g h: stopped", name, limit / 3600)
        if scheduled:
            _failed(job.task_name, name)
        if timeout.expired():
            raise TimeoutError(f"{name} took over {limit / 3600:g} h") from e
        raise
    if failing is not None:
        del _failing[job.task_name]
        log.info("%s worked again, after failing %d times in a row", name, failing.times)
    return result


def _failed(task_name: str, name: str) -> None:
    failing = _failing.setdefault(task_name, _Failing())
    failing.times += 1
    if failing.times >= FAILS_BEFORE_REST:
        rest = _rest(failing.times)
        failing.rest_until = _now() + rest
        log.warning(
            "%s has failed %d times in a row (the error is above): resting %g h",
            name,
            failing.times,
            rest / 3600,
        )
