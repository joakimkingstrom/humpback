"""Server stats, for admins: what's playing now and how it's sent, the public links being
played, the machine and Humpback's containers, up to the last seven days, and the top listeners
(humpback.server_stats)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from humpback.api.deps import AdminDep, DbDep, SettingsDep
from humpback.api.schemas import (
    ServerHistoryOut,
    ServerStatsOut,
    StreamCountOut,
    TopListenerOut,
)
from humpback.server_stats import overview

router = APIRouter(prefix="/api/server-stats", tags=["server stats"])


@router.get("", response_model=ServerStatsOut)
async def server_stats(db: DbDep, settings: SettingsDep, _: AdminDep) -> ServerStatsOut:
    """Now: what's playing, the links being played, the machine and the containers."""
    return await overview.stats(db, settings)


@router.get("/streams", response_model=StreamCountOut)
async def stream_count(db: DbDep, admin: AdminDep) -> StreamCountOut:
    """How many streams are playing now, and how many of them are someone else's (the header's
    icon beats only for those)."""
    streams, others = await overview.stream_count(db, admin.id)
    return StreamCountOut(streams=streams, others=others)


@router.get("/history", response_model=ServerHistoryOut)
async def server_history(
    db: DbDep,
    _: AdminDep,
    span: Annotated[overview.Span, Query()] = "24h",
) -> ServerHistoryOut:
    """The machine's CPU and memory, and the audio sent: the last five minutes, hour, eight
    hours, 24 hours or seven days."""
    return await overview.history(db, span)


@router.get("/top", response_model=list[TopListenerOut])
async def top_listeners(
    db: DbDep,
    _: AdminDep,
    period: Annotated[overview.Period, Query()] = "7",
) -> list[TopListenerOut]:
    """The top listeners in the period: today, the last 7 or 30 days, or all time."""
    return await overview.top(db, period)
