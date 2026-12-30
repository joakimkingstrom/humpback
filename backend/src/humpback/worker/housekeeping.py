"""Housekeeping: the heartbeat, jobs a stopped worker left running, and pruning old history and
sessions."""

from __future__ import annotations

import datetime as dt
import logging

from sqlalchemy import update

from humpback import broadcasts, release_covers, sharing
from humpback.artwork.packs import remove_old_files
from humpback.artwork.service import remove_old_uploads
from humpback.auth.sessions import delete_expired_sessions
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.instance import record_worker_heartbeat
from humpback.db.models import (
    Playlist,
)
from humpback.job_list import close_abandoned
from humpback.library_images import trim_cache as trim_images
from humpback.player.transcode import trim_cache as trim_transcodes
from humpback.previews import trim_cache as trim_preview_cache
from humpback.worker.base import STALE_AFTER, app

log = logging.getLogger(__name__)

__all__ = [
    "STALLED_WORKER_SECONDS",
    "cleanup_sessions",
    "close_stalled_jobs",
    "heartbeat",
    "look_for_plugin_updates",
    "prune_history",
]


@app.periodic(cron="* * * * *", periodic_id="heartbeat")
@app.task(name="humpback.worker.heartbeat", queue="maintenance", queueing_lock="heartbeat")
async def heartbeat(timestamp: int) -> None:
    """Lets the web app (and Docker healthcheck) know a worker is alive."""
    async with get_sessionmaker()() as db:
        await record_worker_heartbeat(db)
        await db.commit()


# A worker that stopped (a restart, a new image) leaves its running jobs "doing", holding
# their locks: no other job with the same lock (a lyrics lookup, a scan) could ever start.
# Its heartbeats stop, so after this long its jobs are closed as failed, and so are the app's
# own records of them (scans, edits, syncs...), which would otherwise stay "running".
STALLED_WORKER_SECONDS = 300


@app.periodic(cron="*/5 * * * *", periodic_id="close-stalled-jobs")
@app.task(
    name="humpback.worker.close_stalled_jobs",
    queue="maintenance",
    queueing_lock="close-stalled-jobs",
)
async def close_stalled_jobs(timestamp: int) -> None:
    from procrastinate.jobs import Status

    stalled = list(
        await app.job_manager.get_stalled_jobs(seconds_since_heartbeat=STALLED_WORKER_SECONDS)
    )
    for job in stalled:
        await app.job_manager.finish_job(job, status=Status.FAILED, delete_job=False)
    if stalled:
        log.warning(
            "closed %d jobs left running by a stopped worker: %s",
            len(stalled),
            ", ".join(f"{j.task_name}[{j.id}]" for j in stalled),
        )
    async with get_sessionmaker()() as db:
        closed = await close_abandoned(db)
    if closed:
        log.warning("closed %d jobs a stopped worker left running: %s", len(closed), closed)


@app.periodic(cron="40 3 * * *", periodic_id="prune-history")
@app.task(name="humpback.worker.prune_history", queue="maintenance", queueing_lock="prune-history")
async def prune_history(timestamp: int) -> None:
    """Daily: finished jobs out of the queue (a week; failed ones a month), finished task
    records older than 90 days (keeping the latest few of each kind), and edits to music
    files older than 90 days out of Tag history."""
    from humpback.maintenance import prune_jobs, prune_records, prune_undo_history

    await prune_jobs(app)
    async with get_sessionmaker()() as db:
        covers_gone = await release_covers.prune(db, get_settings())
        if covers_gone:
            log.info("deleted %d covers of releases out over 90 days ago", covers_gone)
        removed = await prune_records(db)
        edits_gone = await prune_undo_history(db)
        await db.commit()
    if edits_gone:
        log.info("removed %d edits older than 90 days from Tag history", edits_gone)
    if any(removed.values()):
        log.info("pruned old task records: %s", removed)


@app.periodic(cron="23 4 * * *", periodic_id="plugin-updates")
@app.task(
    name="humpback.worker.look_for_plugin_updates",
    queue="maintenance",
    queueing_lock="plugin-updates",
)
async def look_for_plugin_updates(timestamp: int) -> None:
    """Daily: the plugin index asked whether it has other versions of the plugins added
    here; the admins are told of each once (nothing is updated by itself)."""
    from humpback.plugins import index

    async with get_sessionmaker()() as db:
        told = await index.tell_of_updates(db, get_settings())
    if told:
        log.info("the plugin index has updates for %d plugins", told)


@app.periodic(cron="17 * * * *", periodic_id="cleanup-sessions")
@app.task(
    name="humpback.worker.cleanup_sessions", queue="maintenance", queueing_lock="cleanup-sessions"
)
async def cleanup_sessions(timestamp: int) -> None:
    async with get_sessionmaker()() as db:
        removed = await delete_expired_sessions(db)
        await db.execute(
            update(Playlist)
            .where(
                Playlist.status == "running",
                Playlist.updated_at < dt.datetime.now(dt.UTC) - STALE_AFTER,
            )
            .values(status="error", error="Interrupted (the worker stopped). Build it again.")
        )
        await sharing.forget_old_starts(db)
        await broadcasts.clear_away(db)
        await db.commit()
    remove_old_uploads(get_settings(), dt.timedelta(days=1))
    trim_preview_cache(get_settings())
    trim_transcodes(get_settings())
    trim_images(get_settings())
    remove_old_files(get_settings(), dt.timedelta(days=7))  # artwork exports and imports
    if removed:
        log.info("removed %d expired sessions", removed)
