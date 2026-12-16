"""Library sync status and manual sync."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from humpback.api.deps import DbDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas import LibraryCounts, SyncIn, SyncRunOut, SyncStatusOut
from humpback.db.models import (
    LibraryConnection,
    LibrarySection,
    SyncRun,
    UserItemState,
    UserSectionSync,
)
from humpback.library_client import CONNECTION as OWN
from humpback.worker import ACTIVE, enqueue_sync

router = APIRouter(prefix="/api/libraries/{library_id}/sync", tags=["sync"])


def run_out(run: SyncRun | None) -> SyncRunOut | None:
    if run is None:
        return None
    return SyncRunOut.model_validate(run, from_attributes=True)


async def library_counts(db: DbDep, user_id: int, conn: LibraryConnection) -> LibraryCounts:
    s = UserItemState
    visible = (
        s.user_id == user_id,
        s.library_id == conn.library_id,
        s.section_key.in_(conn.music_section_keys),
    )
    by_type = dict(
        (
            await db.execute(
                select(s.item_type, func.count()).where(*visible).group_by(s.item_type)
            )
        ).all()
    )
    rated, plays = (
        await db.execute(
            select(
                func.count().filter(s.user_rating.is_not(None)),
                func.coalesce(func.sum(func.greatest(s.view_count, s.listens)), 0),
            ).where(*visible, s.item_type == "track")
        )
    ).one()
    return LibraryCounts(
        artists=by_type.get("artist", 0),
        albums=by_type.get("album", 0),
        tracks=by_type.get("track", 0),
        rated_tracks=rated,
        plays=plays,
    )


@router.get("", response_model=SyncStatusOut)
async def sync_status(library_id: int, db: DbDep, user: UserDep) -> SyncStatusOut:
    conn = await get_connection(db, user, library_id)
    recent = list(
        await db.scalars(
            select(SyncRun)
            .where(SyncRun.connection_id == conn.id)
            .order_by(SyncRun.id.desc())
            .limit(5)
        )
    )
    active = next((r for r in recent if r.status in ACTIVE), None)
    last = next((r for r in recent if r.status not in ACTIVE), None)
    times = (
        await db.execute(
            select(
                func.min(UserSectionSync.last_full_sync_at),
                func.min(UserSectionSync.last_sync_started_at),
            ).where(
                UserSectionSync.connection_id == conn.id,
                UserSectionSync.section_key.in_(conn.music_section_keys),
            )
        )
    ).one()
    owner_full_sync_at = None
    if not conn.is_owner:
        owner_full_sync_at = await db.scalar(
            select(func.min(LibrarySection.last_owner_full_sync_at)).where(
                LibrarySection.library_id == conn.library_id,
                LibrarySection.section_key.in_(conn.music_section_keys),
            )
        )
    return SyncStatusOut(
        active=run_out(active),
        last=run_out(last),
        last_full_sync_at=times[0],
        last_sync_at=times[1],
        owner_full_sync_at=owner_full_sync_at,
        is_owner=conn.is_owner,
        counts=await library_counts(db, user.id, conn),
    )


@router.post(
    "",
    response_model=SyncRunOut,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[rate_limit("sync", 10, 60)],
)
async def start_sync(library_id: int, body: SyncIn, db: DbDep, user: UserDep) -> SyncRunOut:
    conn = await get_connection(db, user, library_id)
    if not conn.music_section_keys:
        raise HTTPException(status.HTTP_409_CONFLICT, "Choose a music library first")
    if conn.connection_kind == OWN:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This library is read from the music folder: an admin scans it in Settings",
        )
    run = await enqueue_sync(db, conn, body.kind, "manual")
    out = run_out(run)
    assert out is not None
    return out
