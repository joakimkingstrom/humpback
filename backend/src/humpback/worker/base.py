"""The job runner (procrastinate, backed by Postgres): its app, and the queues it runs.

Each task keeps the name it had when all of them lived in humpback/worker.py
(`humpback.worker.<function>`): jobs waiting in the queue are found by that name."""

from __future__ import annotations

import datetime as dt
import logging

from procrastinate import App, PsycopgConnector

from humpback.config import get_settings
from humpback.worker.limits import limited

log = logging.getLogger(__name__)

__all__ = ["ACTIVE", "STALE_AFTER", "app", "queues"]

ACTIVE = ("queued", "running")
# A running sync updates its progress at least every page; silence this long means the
# worker died mid-run.
STALE_AFTER = dt.timedelta(minutes=30)


def _connector() -> PsycopgConnector:
    return PsycopgConnector(conninfo=get_settings().libpq_url)


# Every job runs within a time limit, and a scheduled one that keeps failing rests
# (humpback.worker.limits).
app = App(
    connector=_connector(),
    import_paths=["humpback.worker"],
    worker_defaults={"worker_middleware": [limited]},
)


def queues() -> list[str]:
    """The queues the worker runs: its own tasks' (not the echo's, humpback.echo_jobs, whose
    queue it leaves alone)."""
    return sorted({task.queue for task in app.tasks.values()})
