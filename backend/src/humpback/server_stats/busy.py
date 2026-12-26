"""Whether the web app needs another process (WEB_WORKERS), told to admins only when it does.

WEB_WORKERS is 1 by default: one process, so one core at most, and a long piece of work in it
(or every one of its threads busy) keeps everything else waiting. More processes carry on
when one is busy, but each takes its own memory and share of the database's connections, so
they're only worth it when the one is busy for long.

Each web process measures, every second, how late its event loop comes back (work holding it
up), and every five seconds how long a thread takes to come free (routes written as plain
functions, and the files they read, need one). The minute's longest wait goes into the web
app's row of Server stats (`slow_ms`; the highest of the processes' when there are several).

A minute is busy when something waited over BUSY_MS in it. Every few minutes the web process
that does the start-up chores counts them: busy for BUSY_MINUTES of the last hour, and the
admins are told so once (a notification), with what to do: another process when the
container has a core to spare and the machine isn't busy as a whole, else why that wouldn't
help. It's resolved once the web app has been calm for CALM.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from collections.abc import Awaitable, Callable

import anyio.to_thread
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Notification, ServerSample
from humpback.notifications import Problem, raise_problem, resolve_others
from humpback.server_stats import machine

log = logging.getLogger(__name__)

TICK_S = 1.0  # how often the event loop is timed
THREAD_EVERY = 5  # ticks between two looks at the threads
BUSY_MS = 500.0  # a wait this long in a minute makes it a busy one
HOUR = dt.timedelta(hours=1)
BUSY_MINUTES = 15  # of the last hour: worth another process
MEASURED_MINUTES = 50  # of the last hour, at least, before it's judged (it may have just started)
CALM = dt.timedelta(hours=3)  # resolved once there were fewer than
CALM_MINUTES = 5  # busy minutes in this long
MACHINE_BUSY = 85.0  # the whole machine's CPU (percent, on average over the hour)
CHECK_EVERY_S = 300.0
KEY = "busy:web"

# --- measuring, in each web process ---------------------------------------------------------

_worst_ms: float | None = None  # this minute's longest wait; None: not measuring


def _note(ms: float) -> None:
    global _worst_ms
    if _worst_ms is not None and ms > _worst_ms:
        _worst_ms = ms


def taken_ms() -> float | None:
    """The longest anything waited since the last time this was asked (ms), and start again.
    None when this process doesn't measure."""
    global _worst_ms
    worst = _worst_ms
    if worst is not None:
        _worst_ms = 0.0
    return round(worst, 1) if worst is not None else None


def _nothing() -> None:
    pass


async def _a_thread() -> None:
    # (Given up on when measuring stops, rather than waiting for a thread to come free.)
    await anyio.to_thread.run_sync(_nothing, abandon_on_cancel=True)


async def measuring(thread: Callable[[], Awaitable[None]] = _a_thread) -> None:
    """Time the event loop and the threads until cancelled (see the module's notes)."""
    global _worst_ms
    loop = asyncio.get_running_loop()
    handed: float | None = None  # when the thread's piece of nothing was handed over
    probes: set[asyncio.Task[None]] = set()

    async def probe() -> None:
        nonlocal handed
        handed = loop.time()
        try:
            await thread()
        finally:
            _note((loop.time() - handed) * 1000)
            handed = None

    _worst_ms = 0.0
    tick = 0
    try:
        while True:
            before = loop.time()
            await asyncio.sleep(TICK_S)
            now = loop.time()
            _note((now - before - TICK_S) * 1000)
            if handed is not None:  # (still waiting: counted as it goes)
                _note((now - handed) * 1000)
            tick += 1
            if tick % THREAD_EVERY == 0 and handed is None:
                task = asyncio.create_task(probe(), name="busy-threads")
                probes.add(task)
                task.add_done_callback(probes.discard)
    finally:
        for task in list(probes):
            task.cancel()
        _worst_ms = None


# --- judging, in one web process ------------------------------------------------------------


async def minutes(db: AsyncSession, since: dt.datetime) -> tuple[int, int]:
    """The web app's busy minutes since then, and the minutes it measured."""
    busy, measured = (
        await db.execute(
            select(
                func.count().filter(ServerSample.slow_ms > BUSY_MS),
                func.count(ServerSample.slow_ms),
            ).where(ServerSample.part == "web", ServerSample.at >= since)
        )
    ).one()
    return int(busy), int(measured)


WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve")  # fmt: skip


def _n(n: int) -> str:
    return WORDS[n] if 0 <= n < len(WORDS) else str(n)


def advice(workers: int, cores: int, machine_cpu: float | None, memory_each: int | None) -> str:
    """What to do about it, for the notification."""
    if machine_cpu is not None and machine_cpu >= MACHINE_BUSY:
        return (
            f"The whole machine was busy too ({round(machine_cpu)}% on average), so another "
            "web process would only share the same cores. Server stats shows what's using them."
        )
    if cores > workers:
        each = (
            f" Each takes about {round(memory_each / 1024**2)} MB of memory." if memory_each else ""
        )
        return (
            f"The web app runs as {_n(workers)} process{'' if workers == 1 else 'es'} and has "
            f"{_n(cores)} cores: set WEB_WORKERS={workers + 1} and start Humpback again.{each}"
        )
    return (
        f"It already runs as one process for each of its {_n(cores)} "
        f"{'core' if cores == 1 else 'cores'}, so more wouldn't help."
    )


async def check(db: AsyncSession, workers: int, cores: int, now: dt.datetime) -> bool:
    """Tell the admins when the web app was busy for long in the last hour; resolve it once
    it's been calm. Whether it's busy now. Commits."""
    busy, measured = await minutes(db, now - HOUR)
    if measured >= MEASURED_MINUTES and busy >= BUSY_MINUTES:
        machine_cpu, memory = (
            await db.execute(
                select(
                    func.avg(ServerSample.cpu).filter(ServerSample.part == "machine"),
                    func.max(ServerSample.memory).filter(ServerSample.part == "web"),
                ).where(ServerSample.at >= now - HOUR)
            )
        ).one()
        await raise_problem(
            db,
            Problem(
                key=KEY,
                user_id=None,
                level="warning",
                title="The web app is often busy",
                detail=(
                    f"Pages and the player waited for it in {busy} of the last 60 minutes. "
                    + advice(
                        workers,
                        cores,
                        float(machine_cpu) if machine_cpu is not None else None,
                        int(memory) // workers if memory else None,
                    )
                ),
                link="/server",
            ),
            now,
        )
        await db.commit()
        return True
    open_one = await db.scalar(
        select(Notification.id).where(Notification.key == KEY, Notification.resolved_at.is_(None))
    )
    if open_one is not None and (await minutes(db, now - CALM))[0] < CALM_MINUTES:
        await resolve_others(db, KEY, set(), now)
    await db.commit()
    return False


async def watch(workers: int) -> None:
    """Check every few minutes, until cancelled."""
    from humpback.db import get_sessionmaker

    while True:
        await asyncio.sleep(CHECK_EVERY_S)
        try:
            async with get_sessionmaker()() as db:
                await check(db, workers, machine.own_cores(), dt.datetime.now(dt.UTC))
        except Exception:  # (never stops anything else)
            log.warning("Couldn't check how busy the web app is", exc_info=True)
