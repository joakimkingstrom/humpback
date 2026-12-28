"""Backups of the server (humpback.backup): made here, as only the worker may write to the
music folders."""

from __future__ import annotations

from procrastinate.exceptions import AlreadyEnqueued

from humpback import backup
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Backup
from humpback.worker.base import app

__all__ = [
    "delete_backup",
    "enqueue_backup",
    "enqueue_backup_removal",
    "make_backup",
    "tidy_backups",
]


@app.task(name="humpback.worker.make_backup", queue="backups")
async def make_backup(backup_id: int) -> None:
    await backup.run(get_sessionmaker(), get_settings(), backup_id)


@app.task(name="humpback.worker.delete_backup", queue="maintenance")
async def delete_backup(backup_id: int) -> None:
    async with get_sessionmaker()() as db:
        found = await db.get(Backup, backup_id)
        if found is not None and found.status == "deleting":
            await backup.remove(db, get_settings(), found)


@app.periodic(cron="*/5 * * * *", periodic_id="tidy-backups")
@app.task(name="humpback.worker.tidy_backups", queue="maintenance", queueing_lock="tidy-backups")
async def tidy_backups(timestamp: int) -> None:
    """Every five minutes: old ones go, and a scheduled one is made when it's time."""
    async with get_sessionmaker()() as db:
        await backup.tidy(db, get_settings())
        await backup.note_sonic(db, get_settings())
        due = await backup.due(db)
        if due is not None:
            await enqueue_backup(due.id)


async def enqueue_backup(backup_id: int) -> None:
    """Queue a backup. One is made at a time."""
    try:
        await make_backup.configure(lock="backup", queueing_lock=f"backup-{backup_id}").defer_async(
            backup_id=backup_id
        )
    except AlreadyEnqueued:
        pass


async def enqueue_backup_removal(backup_id: int) -> None:
    try:
        await delete_backup.configure(queueing_lock=f"backup-removal-{backup_id}").defer_async(
            backup_id=backup_id
        )
    except AlreadyEnqueued:
        pass
