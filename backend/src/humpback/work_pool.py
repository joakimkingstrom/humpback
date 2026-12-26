"""Heavy work in processes of their own, each piece with a time limit.

What sounds like a track, the path between two, teaching a dial, the levels along a track
and the like crunch numbers with numpy. On 21 Dec one lookup sat for over ten minutes inside
numpy without letting go of Python's lock, and the whole web app waited on it: no requests,
no health checks. In a process of its own, work like that holds up nobody else. Work that
takes too long is stopped: its pool's processes are killed, fresh ones start, and whoever
asked goes on without the answer (a radio picks from the whole station, say), or, for a page,
is told to try again (humpback.api.app answers Unanswered with 503).

Two pools, so the long work can't hold up the quick work, and stopping one doesn't stop the
other:
- `quick`: lookups the player and friends wait on, milliseconds each (10 s at most);
- `slow`: teaching and scoring dials, regions, the levels, comparisons (a minute or two).

Processes start with the first piece of work, and each keeps the numbers it has opened
(sonic_file's caches), so later work is as quick as in the web process itself. `fn` and its
arguments are sent to the process, so `fn` has to be a module's own function.
"""

from __future__ import annotations

import asyncio
import logging
import multiprocessing
import threading
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

log = logging.getLogger(__name__)


class Unanswered(Exception):
    """The work took too long (it was stopped), or its process died."""


# Whether a process has ever answered here, and whether they can't be had at all (then work
# runs in threads, as before).
_answered = False
_unable = False


def _context() -> multiprocessing.context.BaseContext:
    # (Not forked from a process with threads and an event loop running: started clean.)
    methods = multiprocessing.get_all_start_methods()
    return multiprocessing.get_context("forkserver" if "forkserver" in methods else "spawn")


class Pool:
    def __init__(self, name: str, workers: int, limit_s: float) -> None:
        self.name = name
        self.workers = workers
        self.limit_s = limit_s  # (its turn waited for included)
        self._pool: ProcessPoolExecutor | None = None
        self._lock = threading.Lock()
        # Turns at the processes, one for each: work is only handed over once a process is
        # free. (Handed over at once, a piece waiting its turn can't be taken back, so giving
        # up on it would mean stopping what runs in front of it.) One for each event loop.
        self._turns: tuple[asyncio.AbstractEventLoop, asyncio.Semaphore] | None = None

    def _current(self) -> ProcessPoolExecutor:
        with self._lock:
            if self._pool is None:
                self._pool = ProcessPoolExecutor(max_workers=self.workers, mp_context=_context())
            return self._pool

    def _turns_here(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._turns is None or self._turns[0] is not loop:
            self._turns = (loop, asyncio.Semaphore(self.workers))
        return self._turns[1]

    def _replace(self, pool: ProcessPoolExecutor) -> None:
        """Stop these processes (whatever they're doing); the next piece starts new ones."""
        with self._lock:
            if self._pool is pool:
                self._pool = None
        try:
            pool.kill_workers()
        except Exception:
            log.debug("The %s work's processes were already gone", self.name, exc_info=True)
        pool.shutdown(wait=False, cancel_futures=True)

    async def run[T](self, fn: Callable[..., T], *args: object, limit_s: float | None = None) -> T:
        limit = self.limit_s if limit_s is None else limit_s
        name = getattr(fn, "__name__", "work")
        if _unable:
            return await asyncio.to_thread(fn, *args)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + limit
        turns = self._turns_here()
        try:
            async with asyncio.timeout_at(deadline):
                await turns.acquire()
        except TimeoutError:
            # (Never handed over: whatever runs in front of it goes on.)
            log.warning(
                "%s (%s work) waited over %g s for its turn: not done", name, self.name, limit
            )
            raise Unanswered(name) from None
        try:
            return await self._handed(fn, args, name, limit, deadline - loop.time())
        finally:
            turns.release()

    async def _handed[T](
        self, fn: Callable[..., T], args: tuple[object, ...], name: str, limit: float, left: float
    ) -> T:
        global _unable, _answered
        try:
            pool = self._current()
            try:
                future = pool.submit(fn, *args)
            except BrokenProcessPool, RuntimeError:
                # (One that died since, or was just stopped: new processes.)
                self._replace(pool)
                pool = self._current()
                future = pool.submit(fn, *args)
        except OSError as e:
            # (Where processes can't be started at all: as before, in a thread, without a limit.)
            _unable = True
            log.warning("Work can't have processes of its own here (%s): in threads", e)
            return await asyncio.to_thread(fn, *args)
        try:
            answer = await asyncio.wait_for(asyncio.wrap_future(future), max(left, 0.0))
            _answered = True
            return answer
        except TimeoutError:
            log.warning(
                "%s (%s work) took over %g s: stopped, and its processes started again",
                name,
                self.name,
                limit,
            )
            self._replace(pool)
            raise Unanswered(name) from None
        except BrokenProcessPool:
            self._replace(pool)
            if not _answered:
                # (Never once answered: processes can't work here. From the next piece, work
                # runs in threads, as before; not this one, which may be what killed it.)
                _unable = True
                log.warning("Work's processes don't start here: in threads from now on")
            else:
                log.warning("%s (%s work): its process died; starting new ones", name, self.name)
            raise Unanswered(name) from None

    def shutdown(self) -> None:
        with self._lock:
            pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)


# Two quick ones at once: each takes milliseconds, so two are plenty for a home server, and
# each process holds its own copy of the track list. The first piece in a new process also
# starts it and opens the numbers: a second or two.
QUICK = Pool("quick", workers=2, limit_s=10.0)
# One slow one at a time: the rest wait their turn (which counts against their limit).
SLOW = Pool("slow", workers=1, limit_s=60.0)


async def quick[T](fn: Callable[..., T], *args: object, limit_s: float | None = None) -> T:
    """`fn(*args)` in one of the quick processes. Raises Unanswered when it takes over
    `limit_s` seconds (10 unless said), or its process dies."""
    return await QUICK.run(fn, *args, limit_s=limit_s)


async def slow[T](fn: Callable[..., T], *args: object, limit_s: float | None = None) -> T:
    """`fn(*args)` in the slow process. Raises Unanswered when it takes over `limit_s`
    seconds (60 unless said), or its process dies."""
    return await SLOW.run(fn, *args, limit_s=limit_s)


def shutdown() -> None:
    """Stop the processes (the app is stopping)."""
    QUICK.shutdown()
    SLOW.shutdown()
