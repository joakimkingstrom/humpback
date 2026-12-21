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

The timer is the process's only one, so nothing else in it may use
`faulthandler.dump_traceback_later`.
"""

import asyncio
import faulthandler
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

log = logging.getLogger(__name__)

# How often the loop says it's still here, at most (a quarter of the limit when that's less).
BEAT_S = 5.0


@asynccontextmanager
async def watching(name: str, limit_s: float) -> AsyncIterator[None]:
    """Ends this process, with every thread's stack in the log, if its event loop stalls
    for `limit_s` seconds while inside. 0 watches nothing."""
    if limit_s <= 0:
        yield
        return
    beat = min(BEAT_S, limit_s / 4)

    def arm() -> None:
        faulthandler.dump_traceback_later(limit_s, exit=True, file=sys.stderr)

    async def beating() -> None:
        while True:
            await asyncio.sleep(beat)
            arm()

    # Armed here, not first in the task: a thread taking the GIL straight away could keep
    # the task from ever starting.
    arm()
    task = asyncio.create_task(beating(), name=f"watchdog-{name}")
    log.info("%s: stopped if it stalls for %g s, to be started again", name, limit_s)
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        faulthandler.cancel_dump_traceback_later()
