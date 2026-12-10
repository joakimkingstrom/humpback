"""A library of Humpback's own (humpback.own_library): which folder it's read from, a
scan of it, and how much it holds. Admins only, and nobody's shown the library itself yet."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders, own_import, own_library
from humpback.api.deps import AdminDep, DbDep, HttpDep, SettingsDep
from humpback.api.schemas import (
    OwnImportIn,
    OwnImportLastOut,
    OwnImportOut,
    OwnLibraryIn,
    OwnLibraryOut,
)
from humpback.api.schemas.library import IMPORT_PARTS
from humpback.db.models import FileScan, PlexServer, UserServer

router = APIRouter(prefix="/api/own-library", tags=["own library"])
ACTIVE = ("queued", "running")


async def _out(db: AsyncSession, server: PlexServer | None) -> OwnLibraryOut:
    if server is None:
        return OwnLibraryOut(cover_px=await own_library.cover_px(db))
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
        cover_px=await own_library.cover_px(db),
        artist_pictures="plex" if await own_library.plex_pictures_first(db) else "folder",
        scan_status=scan.status if scan else None,
        scan_error=scan.error if scan else None,
        scanned_at=scan.finished_at if scan else None,
        scan_progress=scan.progress if scan and scan.status in ACTIVE else {},
    )


async def _scan(db: AsyncSession, server: PlexServer) -> None:
    from humpback.worker import enqueue_file_scan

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
    """The library of Humpback's own, if one has been set up: its folder, how much it
    holds, and how its last scan went."""
    return await _out(db, await own_library.find(db))


@router.put("", response_model=OwnLibraryOut)
async def set_up(body: OwnLibraryIn, db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Set the library up (or point it at another folder), and scan it: the worker reads the
    files' tags and builds the library from them."""
    try:
        server = await own_library.ensure(db, body.folder, body.name)
    except music_folders.NotAFolder as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if body.cover_px is not None:
        await own_library.set_cover_px(db, body.cover_px)
    if body.artist_pictures is not None:
        await own_library.set_artist_pictures(db, body.artist_pictures)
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


@router.post("/import/{server_id}", response_model=OwnImportOut)
async def import_from_plex(
    server_id: int,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    _: AdminDep,
    body: OwnImportIn | None = None,
) -> OwnImportOut:
    """Bring over everyone's ratings and play counts from a Plex server's library (as last
    synced) to the library of Humpback's own, their playlists (read from Plex now) and the
    radio stations they made. Artists' pictures follow, fetched by the worker. Only the
    parts asked for, when some are named. Takes nothing away, so it can be run again."""
    parts = set((body or OwnImportIn()).parts)
    own = await own_library.find(db)
    plex = await db.get(PlexServer, server_id)
    if own is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Set the music folder up first")
    if plex is None or plex.kind != "plex":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such Plex server")
    found, tracks, matched = await own_import.from_plex(
        db, own, plex, ratings="ratings" in parts, plays="plays" in parts
    )
    playlists = (
        await own_import.playlists_from_plex(db, settings, http, own, plex, tracks)
        if "playlists" in parts
        else 0
    )
    stations = (
        await own_import.stations_from_plex(db, own, plex, matched) if "stations" in parts else 0
    )
    people = list(
        await db.scalars(select(UserServer.user_id).where(UserServer.server_id == own.id))
    )
    pictures = len(await own_import.pictures_to_bring(db, own, plex)) if "pictures" in parts else 0
    came = OwnImportOut(
        **found,
        playlists=playlists,
        stations=stations,
        pictures=pictures,
        parts=[p for p in IMPORT_PARTS if p in parts],
    )
    await own_import.remember(db, plex, came.model_dump())
    await db.commit()
    from humpback.worker import enqueue_listen_counts, enqueue_plex_pictures

    await enqueue_listen_counts(people)
    if pictures:
        await enqueue_plex_pictures(plex.id)
    return came


@router.get("/import", response_model=OwnImportLastOut | None)
async def last_import(db: DbDep, _: AdminDep) -> OwnImportLastOut | None:
    """The last time things were brought over from Plex (None: never), and whether the
    artists' pictures have all been fetched since."""
    last = await own_import.remembered(db)
    return OwnImportLastOut.model_validate(last) if last else None
