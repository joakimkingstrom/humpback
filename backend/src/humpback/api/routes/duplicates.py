"""Duplicate music files (server owners): found by a worker job (same recording, compared
by sound), then the extra copies moved out of the library as one edit (undo moves them
back). See humpback.tags.duplicates."""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.artwork import owner_connection
from humpback.api.routes.files import _editable, _queue, _scan_out
from humpback.api.schemas import (
    AlbumSoundOut,
    DupeGroupOut,
    DuplicatesApplyIn,
    DuplicatesOut,
    FileScanOut,
    SoundQualityOut,
    TagChangeSetOut,
)
from humpback.db.models import FileScan, Library, TagChange, TagChangeSet
from humpback.tags import sound_quality as quality
from humpback.tags.duplicates import TRASH, DuplicatesError, moves_for
from humpback.worker import enqueue_duplicates

router = APIRouter(prefix="/api/libraries/{library_id}/files/duplicates", tags=["files"])
# A check older than this is done again before moving anything.
FRESH_FOR = dt.timedelta(days=1)


@router.post("", response_model=FileScanOut, status_code=status.HTTP_201_CREATED)
async def find_duplicates(library_id: int, db: DbDep, user: UserDep) -> FileScanOut:
    """Look for duplicate files (in the worker). Nothing moves."""
    conn = await owner_connection(db, user, library_id)
    server = await db.get(Library, conn.library_id)
    if server is None or not server.local_path_prefix:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Set up the music folder first (Settings → Library)."
        )
    job = FileScan(library_id=conn.library_id, kind="dupes", params={}, status="queued")
    db.add(job)
    await db.commit()
    await db.refresh(job)
    await enqueue_duplicates(job)
    out = _scan_out(job)
    assert out is not None
    out.stats = {}
    return out


async def _job(db: DbDep, library_id: int, job_id: int) -> FileScan:
    job = await db.get(FileScan, job_id)
    if job is None or job.library_id != library_id or job.kind != "dupes":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return job


@router.get("/latest", response_model=DuplicatesOut | None)
async def latest_duplicates(library_id: int, db: DbDep, user: UserDep) -> DuplicatesOut | None:
    """The last check, if there's been one."""
    conn = await owner_connection(db, user, library_id)
    job = await db.scalar(
        select(FileScan)
        .where(FileScan.library_id == conn.library_id, FileScan.kind == "dupes")
        .order_by(FileScan.id.desc())
        .limit(1)
    )
    return None if job is None else _out(job)


@router.get("/{job_id}", response_model=DuplicatesOut)
async def duplicates(library_id: int, job_id: int, db: DbDep, user: UserDep) -> DuplicatesOut:
    conn = await owner_connection(db, user, library_id)
    return _out(await _job(db, conn.library_id, job_id))


def _out(job: FileScan) -> DuplicatesOut:
    stats = job.stats or {}
    out = _scan_out(job)
    assert out is not None
    out.stats = {}  # the groups are below
    return DuplicatesOut(
        job=out,
        groups=[DupeGroupOut(**g) for g in stats.get("groups", [])],
        total_groups=int(stats.get("total_groups", 0)),
        files=int(stats.get("files", 0)),
        fingerprint_error=stats.get("fingerprint_error"),
        applied_set_id=job.params.get("applied_set_id"),
    )


@router.post("/{job_id}/apply", response_model=TagChangeSetOut, status_code=status.HTTP_201_CREATED)
async def remove_duplicates(
    library_id: int, job_id: int, body: DuplicatesApplyIn, db: DbDep, user: UserDep
) -> TagChangeSetOut:
    """Move the chosen copies (and their lyrics files) out of the library, into a hidden
    folder in the music folder, as one edit."""
    conn, server = await _editable(db, user, library_id)
    job = await _job(db, conn.library_id, job_id)
    if job.status != "succeeded":
        raise HTTPException(status.HTTP_409_CONFLICT, "The check hasn't finished.")
    if job.params.get("applied_set_id"):
        raise HTTPException(status.HTTP_409_CONFLICT, "These duplicates were moved already.")
    if job.finished_at and dt.datetime.now(dt.UTC) - job.finished_at > FRESH_FOR:
        raise HTTPException(status.HTTP_409_CONFLICT, "This check is old: check again first.")
    try:
        moves = moves_for((job.stats or {}).get("groups", []), set(body.remove))
    except DuplicatesError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    songs = sum(1 for m in moves if m["file_id"] is not None)
    description = (
        f"Moved {songs} duplicate {'file' if songs == 1 else 'files'} out of the library "
        f"(into {TRASH})"
    )
    out = await _queue(
        db,
        TagChangeSet(library_id=server.id, user_id=user.id, kind="edit", description=description),
        [
            TagChange(
                media_file_id=m["file_id"],
                folder_id=m.get("folder_id"),
                path=m["source"],
                item_key=m["item_key"],
                field="path",
                old_value=m["source"],
                new_value=m["target"],
            )
            for m in moves
        ],
    )
    job = await _job(db, conn.library_id, job_id)
    job.params = {**job.params, "applied_set_id": out.id}
    await db.commit()
    return out


quality_router = APIRouter(prefix="/api/libraries/{library_id}/files/sound-quality", tags=["files"])


@quality_router.get("", response_model=SoundQualityOut)
async def sound_quality(library_id: int, db: DbDep, user: UserDep) -> SoundQualityOut:
    """Albums that don't sound as good as their format says, by our own analysis: lossless
    ones that may have been made from lossy files, and clipped ones. Nothing changes."""
    conn = await owner_connection(db, user, library_id)
    found = await quality.sound_quality(db, conn.library_id)
    return SoundQualityOut(
        tracks=found.tracks,
        lossy=[AlbumSoundOut(**asdict(a)) for a in found.lossy],
        clipped=[AlbumSoundOut(**asdict(a)) for a in found.clipped],
    )
