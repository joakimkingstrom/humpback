"""A watchdog for each long-running process: web, media, worker and echo.

On 21 Dec staging's web app froze. One thread held the GIL for over ten minutes, so the
event loop never ran again, and the process stayed that way: Docker brings back a container
that exits, not one that only stops answering. It took a restart by hand, and a py-spy
snapshot to see why.

While the process is watched, its event loop re-arms faulthandler's timer every few
seconds. faulthandler waits in a thread of C's own that needs no GIL, so a frozen loop
can't stop it: when the loop hasn't come back for the limit, it writes every thread's
stack to stderr (the container's log, starting "Timeout (0:01:00)!") and ends the process.
Docker, or uvicorn for one of several web processes, then starts it again.

The web app and the media server also need their threads: routes written as plain functions,
and the files they read, run in anyio's threads, and `asyncio.to_thread` in another pool. When
every one of them is stuck (a file share that stopped answering, say), the loop still runs but
nothing that needs a thread is answered again. So, with `threads=True`, each beat also hands
both pools a piece of work that does nothing, and the process ends the same way when one of
them hasn't taken it for the limit. Until then `threads_waiting_s` says how long it has
waited, for the health check.

The timer is the process's only one, so nothing else in it may use
`faulthandler.dump_traceback_later`.
"""

import asyncio
import faulthandler
import logging
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress

import anyio.to_thread

log = logging.getLogger(__name__)

# How often the loop says it's still here, at most (a quarter of the limit when that's less).
BEAT_S = 5.0


def _nothing() -> None:
    pass


async def _anyio_threads() -> None:
    # (Given up on when the watchdog stops, rather than waiting for a thread to come free.)
    await anyio.to_thread.run_sync(_nothing, abandon_on_cancel=True)


async def _asyncio_threads() -> None:
    await asyncio.to_thread(_nothing)


# The pools the threads check hands its piece of nothing to, by name (for the log).
POOLS: dict[str, Callable[[], Awaitable[None]]] = {
    "anyio's threads (routes and files)": _anyio_threads,
    "asyncio.to_thread's threads": _asyncio_threads,
}

# After this long without a free thread, the health checks say so (503).
THREADS_LATE_S = 10.0

# The loop's time each pool was handed the piece it hasn't taken yet.
_waiting: dict[str, float] = {}


def threads_waiting_s() -> float:
    """How long the pool slowest to answer has been waiting for a free thread, in seconds:
    0 when both answered at the last beat, or when the threads aren't watched."""
    if not _waiting:
        return 0.0
    return asyncio.get_running_loop().time() - min(_waiting.values())


def threads_late() -> bool:
    """Whether a thread pool has waited over THREADS_LATE_S for a free thread."""
    return threads_waiting_s() > THREADS_LATE_S


@asynccontextmanager
async def watching(name: str, limit_s: float, *, threads: bool = False) -> AsyncIterator[None]:
    """Ends this process, with every thread's stack in the log, if its event loop stalls
    for `limit_s` seconds while inside, or with `threads`, if a thread pool doesn't take a
    piece of work for that long. 0 watches nothing."""
    if limit_s <= 0:
        yield
        return
    loop = asyncio.get_running_loop()
    beat = min(BEAT_S, limit_s / 4)
    probes: set[asyncio.Task[None]] = set()

    def arm(after_s: float) -> None:
        faulthandler.dump_traceback_later(after_s, exit=True, file=sys.stderr)

    async def probe(pool: str, run: Callable[[], Awaitable[None]]) -> None:
        _waiting[pool] = loop.time()
        try:
            await run()
        finally:
            _waiting.pop(pool, None)

    async def beating() -> None:
        warned: set[str] = set()
        while True:
            await asyncio.sleep(beat)
            now = loop.time()
            for pool, run in POOLS.items() if threads else ():
                since = _waiting.get(pool)
                if since is None:
                    warned.discard(pool)
                    task = asyncio.create_task(probe(pool, run), name=f"watchdog-{name}-threads")
                    probes.add(task)
                    task.add_done_callback(probes.discard)
                elif now - since >= limit_s / 4 and pool not in warned:
                    warned.add(pool)
                    log.warning(
                        "%s: no free thread in %s for %.0f s: stopped at %g s",
                        name,
                        pool,
                        now - since,
                        limit_s,
                    )
            # Due a limit after the loop's last beat, or after the oldest piece of nothing
            # was handed over, whichever is sooner.
            oldest = min(_waiting.values(), default=now)
            arm(max(limit_s - (now - oldest), 0.01))

    # Armed here, not first in the task: a thread taking the GIL straight away could keep
    # the task from ever starting.
    arm(limit_s)
    task = asyncio.create_task(beating(), name=f"watchdog-{name}")
    log.info(
        "%s: stopped if it %s for %g s, to be started again",
        name,
        "or its threads stall" if threads else "stalls",
        limit_s,
    )
    try:
        yield
    finally:
        task.cancel()
        for running in [task, *probes]:
            running.cancel()
            with suppress(asyncio.CancelledError):
                await running
        _waiting.clear()
        faulthandler.cancel_dump_traceback_later()
