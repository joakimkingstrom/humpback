"""A library of Plekstender's own (plekstender.own_library): which folder it's read from, a
scan of it, and how much it holds. Admins only, and nobody's shown the library itself yet."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender import own_library
from plekstender.api.deps import AdminDep, DbDep
from plekstender.api.schemas import OwnLibraryIn, OwnLibraryOut
from plekstender.db.models import FileScan, PlexServer

router = APIRouter(prefix="/api/own-library", tags=["own library"])
ACTIVE = ("queued", "running")


async def _out(db: AsyncSession, server: PlexServer | None) -> OwnLibraryOut:
    if server is None:
        return OwnLibraryOut()
    scan = await db.scalar(
        select(FileScan)
        .where(FileScan.server_id == server.id, FileScan.kind == "scan")
        .order_by(FileScan.id.desc())
        .limit(1)
    )
    return OwnLibraryOut(
        folder=server.local_path_prefix,
        name=server.name,
        **await own_library.counts(db, server.id),
        scan_status=scan.status if scan else None,
        scan_error=scan.error if scan else None,
        scanned_at=scan.finished_at if scan else None,
    )


async def _scan(db: AsyncSession, server: PlexServer) -> None:
    from plekstender.worker import enqueue_file_scan

    active = await db.scalar(
        select(FileScan).where(
            FileScan.server_id == server.id, FileScan.kind == "scan", FileScan.status.in_(ACTIVE)
        )
    )
    if active is not None:
        return
    scan = FileScan(server_id=server.id, status="queued")
    db.add(scan)
    await db.commit()
    await db.refresh(scan)
    await enqueue_file_scan(scan)


@router.get("", response_model=OwnLibraryOut)
async def the_library(db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """The library of Plekstender's own, if one has been set up: its folder, how much it
    holds, and how its last scan went."""
    return await _out(db, await own_library.find(db))


@router.put("", response_model=OwnLibraryOut)
async def set_up(body: OwnLibraryIn, db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Set the library up (or point it at another folder), and scan it: the worker reads the
    files' tags and builds the library from them."""
    try:
        server = await own_library.ensure(db, body.folder, body.name)
    except own_library.NotAFolder as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await db.commit()
    await _scan(db, server)
    return await _out(db, server)


@router.post("/scan", response_model=OwnLibraryOut)
async def scan(db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Scan the folder again: new and changed files are read, and the library follows."""
    server = await own_library.find(db)
    if server is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No library of its own yet")
    await _scan(db, server)
    return await _out(db, server)
