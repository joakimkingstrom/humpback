"""The echo's jobs (`humpback echo`): humpback.network's round, every minute, in a job
runner of the echo's own, so that the echo needs nothing of the worker's (humpback.worker
leaves the `echo` queue alone)."""

from __future__ import annotations

import asyncio
import logging

from procrastinate import App, PsycopgConnector

from humpback.config import get_settings
from humpback.db import get_sessionmaker

log = logging.getLogger(__name__)

# The queue the echo's jobs are on: no other worker runs it.
ECHO = "echo"

app = App(
    connector=PsycopgConnector(conninfo=get_settings().libpq_url),
    import_paths=["humpback.echo_jobs"],
)


@app.periodic(cron="* * * * *", periodic_id="open-network-round")
@app.task(queue=ECHO, queueing_lock="open-network-round")
async def open_network_round(timestamp: int) -> None:
    """The open network's round, when this server takes part: every fifth minute, at a
    second of its own, two neighbours are asked to compare notes
    (humpback.federation.open_network). Run by the echo container."""
    from humpback.federation import keys, open_network
    from humpback.security.crypto import token_cipher

    settings = get_settings()
    open_network.trial_pace(settings)
    async with get_sessionmaker()() as db:
        if not await open_network.is_on(db):
            return
        me = await keys.network(db, token_cipher(settings))
        await db.commit()
        mine, wait = open_network.turn(me.id, timestamp // 60)
        if not mine:
            return
        await asyncio.sleep(wait)
        async with open_network.client() as http:
            did = await open_network.round_(db, http, settings, me)
    if did["asked"]:
        log.info("open network: %s", did)
