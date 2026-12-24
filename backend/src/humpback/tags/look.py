"""The quick look: which folders inside the music folders have changed, told from the
folders alone.

A folder's date changes when something is added to it, taken out of it or renamed in it. So
instead of looking at every file (a few hundred thousand), the worker looks at every folder
(about one an album) once a minute, and compares each one's date with the date it had when
its files were last read (`music_dirs`). No clocks are compared, so it doesn't matter what
time the machine holding the music thinks it is, and it works over NFS, where a folder
can't be watched.

What's changed is read by a small scan (a `file_scans` row of kind "quick": humpback.tags.scan
with a `Scope`): only those folders' own files. A folder that's new is in it itself, as is
every folder inside it; one that's gone takes its files with it.

A folder is settled (its date kept) only when a small scan has read it and found nothing
new: after a change it's read once more at the next look, in case files were still arriving
when it was read (a file that grows changes its own date, not its folder's).

A small scan that fails isn't asked for again while the same folders have the same dates:
the admins are told instead (humpback.notifications.stuck), and the folders are read again
once something in them changes, or by the next full scan.

What a look can't see is a file changed where it is (new tags written into it by another
program): that doesn't touch the folder. The full scan, on its schedule, finds those.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.artwork.folders import is_empty
from humpback.db.models import FileScan, Library, MusicDir, MusicFolder

KIND = "quick"
CHUNK = 5000
# More folders changed than this is no small scan: the full one is asked for instead.
MOST = 2000


def skipped(folder: str) -> bool:
    """A folder no look at the disk goes into: hidden (.Trash-1000, .stfolder) or a NAS's own
    (Synology's @eaDir, @Recycle), as the analyser skips them too."""
    return folder.startswith((".", "@"))


def walk_dirs(root: Path) -> dict[str, float]:
    """Every folder under `root` with its date ('' is `root`; no symlinks, nothing hidden,
    nothing skipped). No file is opened or looked at."""
    out: dict[str, float] = {}
    for folder, dirs, _ in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not skipped(d))
        try:
            mtime = os.stat(folder).st_mtime
        except OSError:
            continue
        at = Path(folder).relative_to(root).as_posix()
        out["" if at == "." else at] = mtime
    return out


async def kept(db: AsyncSession, folder_id: int) -> dict[str, float]:
    rows = await db.execute(
        select(MusicDir.path, MusicDir.mtime).where(MusicDir.folder_id == folder_id)
    )
    return {path: mtime for path, mtime in rows}


async def keep(db: AsyncSession, folder_id: int, dirs: dict[str, float]) -> None:
    """A full scan has read the folder: every folder in it is as the library has it."""
    await db.execute(delete(MusicDir).where(MusicDir.folder_id == folder_id))
    rows = [{"folder_id": folder_id, "path": path, "mtime": mtime} for path, mtime in dirs.items()]
    for start in range(0, len(rows), CHUNK):
        await db.execute(insert(MusicDir).values(rows[start : start + CHUNK]))
    await db.commit()


async def settle(db: AsyncSession, folder_id: int, params: dict[str, Any]) -> None:
    """A small scan read these folders and found nothing new: their dates, as they were when
    they were looked at, are kept; those that are gone are forgotten."""
    flat: dict[str, float] = params.get("flat") or {}
    rows = [{"folder_id": folder_id, "path": path, "mtime": mtime} for path, mtime in flat.items()]
    for start in range(0, len(rows), CHUNK):
        stmt = insert(MusicDir).values(rows[start : start + CHUNK])
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["folder_id", "path"], set_={"mtime": stmt.excluded.mtime}
            )
        )
    for gone in params.get("deep") or []:
        await db.execute(
            delete(MusicDir).where(
                MusicDir.folder_id == folder_id,
                (MusicDir.path == gone) | MusicDir.path.startswith(f"{gone}/", autoescape=True),
            )
        )
    await db.commit()


def fingerprint(found: dict[str, Any]) -> str:
    """What a look found changed, in short: a small scan that failed on it isn't asked for
    again until the look finds something else."""
    data = json.dumps(found, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha1(data, usedforsecurity=False).hexdigest()


async def gave_up_on(db: AsyncSession, folder_id: int) -> str | None:
    """The fingerprint of what the folder's last scan from a look failed on (None: it didn't
    fail, or none has run)."""
    params = await db.scalar(
        select(FileScan.params)
        .where(FileScan.folder_id == folder_id, FileScan.params["by"].astext == "look")
        .order_by(FileScan.id.desc())
        .limit(1)
    )
    return (params or {}).get("gave_up")


def changed(before: dict[str, float], now: dict[str, float]) -> dict[str, Any]:
    """What a small scan should read: the folders whose date isn't the one kept (new ones
    among them), and those that are gone (only the topmost of each)."""
    flat = {path: mtime for path, mtime in now.items() if before.get(path) != mtime}
    gone = sorted(path for path in before if path not in now)
    deep = [
        path
        for path in gone
        if not any(path.startswith(f"{other}/") for other in gone if other != path)
    ]
    return {"flat": flat, "deep": deep}


async def look(db: AsyncSession, server: Library) -> list[FileScan]:
    """Look at the folders of every music folder that's scanned automatically, and make a
    small scan (queued by the caller) for each with something changed. A music folder that
    no full scan has read yet is left to that; so is one that isn't there or is empty (not
    mounted), and one with so much changed that the full scan is the better way."""
    out: list[FileScan] = []
    folders = await db.scalars(
        select(MusicFolder)
        .where(MusicFolder.library_id == server.id, MusicFolder.quick_auto.is_(True))
        .order_by(MusicFolder.position, MusicFolder.id)
    )
    for folder in list(folders):
        before = await kept(db, folder.id)
        if not before:
            continue
        root = Path(folder.path)
        if not await asyncio.to_thread(root.is_dir) or await asyncio.to_thread(is_empty, root):
            continue
        found = changed(before, await asyncio.to_thread(walk_dirs, root))
        if not found["flat"] and not found["deep"]:
            continue
        looked = fingerprint(found)
        if await gave_up_on(db, folder.id) == looked:
            continue  # (failed on just this: not again until something else changes)
        if len(found["flat"]) + len(found["deep"]) > MOST:
            scan = FileScan(
                library_id=server.id,
                folder_id=folder.id,
                status="queued",
                params={"by": "look", "looked": looked},
            )
        else:
            scan = FileScan(
                library_id=server.id,
                folder_id=folder.id,
                kind=KIND,
                status="queued",
                params=found | {"by": "look", "looked": looked},
            )
        db.add(scan)
        out.append(scan)
    await db.commit()
    for scan in out:
        await db.refresh(scan)
    return out
