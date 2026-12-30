"""Settings → Backup: backups of the server, made by the worker (humpback.backup). For admins,
signed in: an API token can't fetch one, which holds everyone's history."""

from __future__ import annotations

import asyncio
import datetime as dt
from pathlib import Path
from typing import Any, cast

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from humpback import backup
from humpback.api.deps import AdminDep, DbDep, SettingsDep
from humpback.api.schemas import (
    BackupFolder,
    BackupIn,
    BackupOut,
    BackupSchedule,
    BackupSizes,
    BackupsOut,
)
from humpback.db.models import Backup, MusicFolder
from humpback.worker import enqueue_backup, enqueue_backup_removal

router = APIRouter(prefix="/api/admin/backups", tags=["admin"])


def _out(row: Backup) -> BackupOut:
    kept_until = None
    if row.folder is None and row.status == "done" and row.finished_at is not None:
        kept_until = row.finished_at + backup.DOWNLOAD_KEPT
    return BackupOut(
        id=row.id,
        name=backup.filename(row),
        folder=str(Path(row.folder) / backup.FOLDER) if row.folder else None,
        covers=row.covers,
        sonic=row.sonic,
        scheduled=row.scheduled,
        status=cast(Any, row.status),
        step=cast(Any, row.step),
        done=row.done,
        total=row.total,
        size=row.size,
        error=row.error,
        created_at=row.created_at,
        finished_at=row.finished_at,
        kept_until=kept_until,
    )


@router.get("")
async def list_backups(db: DbDep, _: AdminDep) -> BackupsOut:
    rows = await db.scalars(select(Backup).order_by(Backup.id.desc()))
    folders = await db.scalars(select(MusicFolder).order_by(MusicFolder.position, MusicFolder.id))
    return BackupsOut(
        backups=[_out(r) for r in rows],
        folders=[BackupFolder(path=f.path, name=f.name) for f in folders],
        schedule=BackupSchedule.model_validate((await backup.schedule(db)).model_dump()),
    )


@router.get("/sizes")
async def backup_sizes(db: DbDep, _: AdminDep, settings: SettingsDep) -> BackupSizes:
    found = await backup.sizes(db, settings)
    return BackupSizes(
        database=found.database, files=found.files, covers=found.covers, sonic=found.sonic
    )


async def _music_folder(db: DbDep, path: str) -> None:
    if not await db.scalar(select(MusicFolder.id).where(MusicFolder.path == path).limit(1)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That isn't a music folder.")


@router.put("/schedule")
async def set_backup_schedule(body: BackupSchedule, db: DbDep, _: AdminDep) -> BackupSchedule:
    """Back up every day or week, into a music folder."""
    if body.folder is not None:
        await _music_folder(db, body.folder)
    elif body.on:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a music folder.")
    await backup.set_schedule(db, body)
    await db.commit()
    return body


@router.post("", status_code=status.HTTP_201_CREATED)
async def start_backup(body: BackupIn, db: DbDep, _: AdminDep) -> BackupOut:
    if body.folder is not None:
        await _music_folder(db, body.folder)
    if await db.scalar(select(Backup.id).where(Backup.status.in_(("queued", "running"))).limit(1)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A backup is already being made.")
    row = Backup(folder=body.folder, covers=body.covers, sonic=body.sonic)
    db.add(row)
    await db.commit()
    await enqueue_backup(row.id)
    return _out(row)


async def _one(db: DbDep, backup_id: int) -> Backup:
    row = await db.get(Backup, backup_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That backup is gone.")
    return row


@router.delete("/{backup_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_backup(backup_id: int, db: DbDep, _: AdminDep) -> None:
    """Delete it, or stop making it."""
    row = await _one(db, backup_id)
    if row.status == "queued" or (row.status == "failed" and row.size is None):
        await db.delete(row)  # (no file yet, or any more)
        await db.commit()
        return
    # (While it's being made, the job sees this itself, and stops.)
    making = row.status == "running"
    row.status, row.error, row.updated_at = "deleting", None, dt.datetime.now(dt.UTC)
    await db.commit()
    if not making:
        await enqueue_backup_removal(row.id)


@router.get(
    "/{backup_id}/download",
    response_class=FileResponse,
    responses={200: {"content": {"application/zip": {}}}},
)
async def download_backup(
    backup_id: int, db: DbDep, _: AdminDep, settings: SettingsDep
) -> FileResponse:
    row = await _one(db, backup_id)
    path = backup.place(row, settings)
    if row.folder is not None or row.status != "done":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There's nothing to download.")
    if not await asyncio.to_thread(path.exists):
        raise HTTPException(status.HTTP_410_GONE, "That backup is gone. Make a new one.")
    return FileResponse(path, media_type="application/zip", filename=path.name)
