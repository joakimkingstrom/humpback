"""Sessions saved for later (Play: "Save this session"), per account and server, kept a week.

The client saves what's playing (Plex's queue id, the place in it, the songs from the playing
one on) and stops; resuming is the client's too: Plex's queue if Plex still has it (a radio
carries on), else the saved songs.
"""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, select

from plekstender.api.deps import DbDep, UserDep
from plekstender.api.routes.servers import get_user_server
from plekstender.api.schemas import (
    QueueCreate,
    SavedSessionIn,
    SavedSessionOut,
    SavedStation,
    SessionSong,
)
from plekstender.db.models import SavedSession, utcnow

router = APIRouter(prefix="/api/servers/{server_id}/player/sessions", tags=["player"])

KEEP = dt.timedelta(days=7)
MOST = 20  # per account and server: the oldest go


def _out(s: SavedSession) -> SavedSessionOut:
    return SavedSessionOut(
        id=s.id,
        label=s.label,
        source=QueueCreate.model_validate(s.source) if s.source else None,
        queue_id=s.queue_id,
        item_id=s.item_id,
        position=s.position,
        songs=[SessionSong.model_validate(x) for x in s.songs],
        station=SavedStation.model_validate(s.station) if s.station else None,
        created_at=s.created_at,
        expires_at=s.created_at + KEEP,
    )


@router.get("", response_model=list[SavedSessionOut])
async def list_sessions(server_id: int, db: DbDep, user: UserDep) -> list[SavedSessionOut]:
    """The saved sessions, newest first (older than a week: gone)."""
    us = await get_user_server(db, user, server_id)
    await db.execute(
        delete(SavedSession).where(
            SavedSession.user_id == user.id, SavedSession.created_at < utcnow() - KEEP
        )
    )
    await db.commit()
    rows = await db.scalars(
        select(SavedSession)
        .where(SavedSession.user_id == user.id, SavedSession.user_server_id == us.id)
        .order_by(SavedSession.created_at.desc(), SavedSession.id.desc())
    )
    return [_out(s) for s in rows]


@router.post("", response_model=SavedSessionOut, status_code=status.HTTP_201_CREATED)
async def save_session(
    server_id: int, body: SavedSessionIn, db: DbDep, user: UserDep
) -> SavedSessionOut:
    us = await get_user_server(db, user, server_id)
    s = SavedSession(
        user_id=user.id,
        user_server_id=us.id,
        label=body.label,
        source=body.source.model_dump(exclude_none=True) if body.source else None,
        queue_id=body.queue_id,
        item_id=body.item_id,
        position=body.position,
        songs=[x.model_dump() for x in body.songs],
        station=body.station.model_dump() if body.station else None,
        created_at=utcnow(),
    )
    db.add(s)
    await db.flush()
    keep = (
        select(SavedSession.id)
        .where(SavedSession.user_id == user.id, SavedSession.user_server_id == us.id)
        .order_by(SavedSession.created_at.desc(), SavedSession.id.desc())
        .limit(MOST)
    )
    await db.execute(
        delete(SavedSession).where(
            SavedSession.user_id == user.id,
            SavedSession.user_server_id == us.id,
            SavedSession.id.not_in(keep.scalar_subquery()),
        )
    )
    await db.commit()
    return _out(s)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(server_id: int, session_id: int, db: DbDep, user: UserDep) -> None:
    """Forget one (resuming one does too, from the client)."""
    us = await get_user_server(db, user, server_id)
    result = await db.execute(
        delete(SavedSession).where(
            SavedSession.id == session_id,
            SavedSession.user_id == user.id,
            SavedSession.user_server_id == us.id,
        )
    )
    await db.commit()
    if not result.rowcount:  # type: ignore[attr-defined]
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such session")
