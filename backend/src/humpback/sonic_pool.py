"""Sonic lookups in processes of their own, each with a time limit.

What sounds like a track, the path between two, and the like read the analysis's numbers
(humpback.sonic_file). They're quick, milliseconds, but on 21 Dec one sat for over ten minutes
inside numpy without letting go of Python's lock. The whole web app waited on it: no requests,
no health checks. In a process of its own, a lookup like that holds up nobody else, and one
that takes too long is stopped: its processes are killed, fresh ones start, and whoever asked
goes on without the answer (a radio picks from the whole station, say).

The processes are started on the first lookup, and each keeps the numbers it has opened
(sonic_file's caches), so later lookups are as quick as before.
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

# Two at once: a lookup takes milliseconds, so two are plenty for a home server, and each
# process holds its own copy of the track list.
WORKERS = 2
# How long a lookup may take (s), waiting its turn included. The first one in a new process
# also starts it and opens the numbers: a second or two.
TIMEOUT_S = 10.0


class Unanswered(Exception):
    """The lookup took too long (it was stopped), or its process died."""


_pool: ProcessPoolExecutor | None = None
_lock = threading.Lock()
# Whether a lookup process has ever answered here, and whether they can't be had at all
# (then lookups run in threads, as before).
_answered = False
_unable = False


def _context() -> multiprocessing.context.BaseContext:
    # (Not forked from a process with threads and an event loop running: started clean.)
    methods = multiprocessing.get_all_start_methods()
    return multiprocessing.get_context("forkserver" if "forkserver" in methods else "spawn")


def _current() -> ProcessPoolExecutor:
    global _pool
    with _lock:
        if _pool is None:
            _pool = ProcessPoolExecutor(max_workers=WORKERS, mp_context=_context())
        return _pool


def _replace(pool: ProcessPoolExecutor) -> None:
    """Stop these processes (whatever they're doing); the next lookup starts new ones."""
    global _pool
    with _lock:
        if _pool is pool:
            _pool = None
    try:
        pool.kill_workers()
    except Exception:
        log.debug("The sonic lookups' processes were already gone", exc_info=True)
    pool.shutdown(wait=False, cancel_futures=True)


async def run[T](fn: Callable[..., T], *args: object, limit_s: float = TIMEOUT_S) -> T:
    """`fn(*args)` in one of the lookup processes (`fn` and its arguments go there, so a
    module's own function). Raises Unanswered when it takes over `limit_s` seconds, or its
    process dies."""
    global _unable, _answered
    name = getattr(fn, "__name__", "a lookup")
    if _unable:
        return await asyncio.to_thread(fn, *args)
    try:
        pool = _current()
        try:
            future = pool.submit(fn, *args)
        except BrokenProcessPool, RuntimeError:
            # (One that died since, or was just stopped: new processes.)
            _replace(pool)
            pool = _current()
            future = pool.submit(fn, *args)
    except OSError as e:
        # (Where processes can't be started at all: as before, in a thread, without a limit.)
        _unable = True
        log.warning("Sonic lookups can't have processes of their own here (%s): in threads", e)
        return await asyncio.to_thread(fn, *args)
    try:
        answer = await asyncio.wait_for(asyncio.wrap_future(future), limit_s)
        _answered = True
        return answer
    except TimeoutError:
        log.warning(
            "Sonic lookup %s took over %g s: stopped, and its processes started again",
            name,
            limit_s,
        )
        _replace(pool)
        raise Unanswered(name) from None
    except BrokenProcessPool:
        _replace(pool)
        if not _answered:
            # (Never once answered: processes can't work here. From the next one, lookups run
            # in threads, as before; not this one, which may be what killed it.)
            _unable = True
            log.warning("Sonic lookups' processes don't start here: in threads from now on")
        else:
            log.warning("Sonic lookup %s: its process died; starting new ones", name)
        raise Unanswered(name) from None


def shutdown() -> None:
    """Stop the processes (the app is stopping)."""
    global _pool
    with _lock:
        pool, _pool = _pool, None
    if pool is not None:
        pool.shutdown(wait=False, cancel_futures=True)
