"""What each player is doing, for Server stats' Playing now (`now_playing`): as Humpback's own
players say (their timeline, about every 15 seconds while they play), or, for a Subsonic app
(which says nothing as it plays), as it asks for a track. Each track's quality is noted as
it's sent. Kept whatever the person's history setting: this is what's playing, not their
history, and it's gone a day after the player last said anything."""

from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.models import NowPlaying
from humpback.db.models.base import utcnow
from humpback.own_plays import Where, placed
from humpback.server_stats import counting

STREAMS_KEPT = 6  # the qualities of a player's last few tracks
SUBSONIC = "subsonic:"  # a Subsonic app's player: this and the app's name


async def _where(
    db: AsyncSession,
    settings: Settings,
    row: NowPlaying | None,
    library_id: int | None,
    where: Where | None,
) -> dict[str, Any]:
    """The player and where it is: placed again only when its address changes."""
    if where is None:
        return {}
    if row is not None and row.address == (where.address or "")[:64]:
        return {"client": where.client[:200] if where.client else row.client}
    if library_id is None:
        return {"client": where.client, "address": where.address}
    found = await placed(db, settings, library_id, where)
    return {k: found.get(k) for k in ("client", "address", "network", "location", "country_code")}


async def told(
    db: AsyncSession,
    settings: Settings,
    user_id: int,
    player: str,
    library_id: int,
    *,
    item_key: int,
    state: str,
    position_ms: int,
    duration_ms: int | None,
    where: Where | None = None,
    queue_id: int | None = None,
    item_id: int | None = None,
) -> None:
    """A player said what it's doing (its timeline), and in which queue."""
    row = await db.get(NowPlaying, (user_id, player))
    values: dict[str, Any] = {
        "library_id": library_id,
        "item_key": item_key,
        "queue_id": queue_id,
        "item_id": item_id,
        "state": state,
        "position_ms": max(0, position_ms),
        "duration_ms": duration_ms or None,
        "reported_at": utcnow(),
        **await _where(db, settings, row, library_id, where),
    }
    stmt = insert(NowPlaying).values(user_id=user_id, player=player, streams={}, **values)
    await db.execute(stmt.on_conflict_do_update(index_elements=["user_id", "player"], set_=values))


def _streams(row: NowPlaying | None, item_key: int, target: str | None) -> dict[str, Any]:
    kept = dict(row.streams) if row is not None else {}
    kept.pop(str(item_key), None)
    kept[str(item_key)] = target
    return dict(list(kept.items())[-STREAMS_KEPT:])


async def streaming(
    db: AsyncSession, user_id: int, player: str, item_key: int, target: str | None
) -> None:
    """A track sent to a player, in this quality (`target`: what it's converted to; None: the
    original file). Noted only for a player that has said what it's doing (a preload of the
    next track doesn't start one)."""
    row = await db.get(NowPlaying, (user_id, player))
    if row is None:
        return
    row.streams = _streams(row, item_key, target)


async def subsonic_stream(
    db: AsyncSession,
    settings: Settings,
    user_id: int,
    app: str | None,
    library_id: int,
    *,
    item_key: int,
    duration_ms: int | None,
    target: str | None,
    where: Where | None = None,
) -> None:
    """A Subsonic app asked for a track: taken to be playing it from now (an app asking again
    for the track it plays, to seek, doesn't start it again)."""
    name = (app or "Subsonic app")[:60]
    player = f"{SUBSONIC}{name}"
    row = await db.get(NowPlaying, (user_id, player))
    now = utcnow()
    again = row is not None and row.item_key == item_key and row.state == "playing"
    values: dict[str, Any] = {
        "library_id": library_id,
        "item_key": item_key,
        "state": "playing",
        "duration_ms": duration_ms,
        "subsonic": True,
        "streams": _streams(row, item_key, target),
        **await _where(db, settings, row, library_id, where),
    }
    values["client"] = name
    if not again:
        values |= {"position_ms": 0, "reported_at": now}
    stmt = insert(NowPlaying).values(
        user_id=user_id, player=player, **({"position_ms": 0, "reported_at": now} | values)
    )
    await db.execute(stmt.on_conflict_do_update(index_elements=["user_id", "player"], set_=values))


async def metered(body: Any, user_id: int | None) -> AsyncIterator[bytes]:
    """`body` (a stream's), with what it sends counted for Server stats (humpback.server_stats.
    counting: `user_id` None for a public link's listener)."""
    async with aclosing(body):
        async for chunk in body:
            counting.sent(user_id, len(chunk))
            yield chunk


# --- reading -------------------------------------------------------------------------------

PLAYING_FOR = dt.timedelta(seconds=60)  # a player that has said nothing for longer has stopped
PAUSED_FOR = dt.timedelta(minutes=10)  # a pause shown this long


async def live(db: AsyncSession, now: dt.datetime | None = None) -> list[NowPlaying]:
    """The players playing now (or paused a little while), the longest playing first. A
    Subsonic app's track is taken to play for as long as it lasts."""
    now = now or utcnow()
    rows = await db.scalars(
        select(NowPlaying).where(
            NowPlaying.reported_at >= now - PAUSED_FOR - dt.timedelta(hours=2),
            NowPlaying.state != "stopped",
            NowPlaying.item_key.is_not(None),
        )
    )
    out: list[NowPlaying] = []
    for row in rows:
        since = now - row.reported_at
        if row.subsonic:
            if row.duration_ms and since <= dt.timedelta(milliseconds=row.duration_ms):
                out.append(row)
        elif row.state == "paused":
            if since <= PAUSED_FOR:
                out.append(row)
        elif since <= PLAYING_FOR:
            out.append(row)
    return sorted(out, key=lambda r: (r.state == "paused", r.user_id, r.player))


async def elsewhere(
    db: AsyncSession, user_id: int, library_id: int, player: str | None
) -> list[NowPlaying]:
    """The person's other players of this library that said which queue they play (Humpback's
    own), the latest first: what can be carried on here. Each is kept a day."""
    rows = await db.scalars(
        select(NowPlaying)
        .where(
            NowPlaying.user_id == user_id,
            NowPlaying.library_id == library_id,
            NowPlaying.player != (player or ""),
            NowPlaying.queue_id.is_not(None),
            NowPlaying.item_key.is_not(None),
            NowPlaying.subsonic.is_(False),
        )
        .order_by(NowPlaying.reported_at.desc())
    )
    return list(rows)


def still(row: NowPlaying, now: dt.datetime | None = None) -> bool:
    """Still playing there (it's said so lately), or paused a little while."""
    since = (now or utcnow()) - row.reported_at
    if row.state == "paused":
        return since <= PAUSED_FOR
    return row.state != "stopped" and since <= PLAYING_FOR


def left_at(row: NowPlaying, now: dt.datetime | None = None) -> int:
    """Where to carry on from (ms): where it is now while it plays, else where it last said."""
    if row.state in ("playing", "buffering") and still(row, now):
        return position(row, now)
    return min(row.position_ms, row.duration_ms) if row.duration_ms else row.position_ms


def position(row: NowPlaying, now: dt.datetime | None = None) -> int:
    """Where the player is now (ms): from where it last said, on by the time since if it's
    playing; a Subsonic app's from when it asked."""
    now = now or utcnow()
    at = row.position_ms
    if row.state != "paused":
        at += int((now - row.reported_at).total_seconds() * 1000)
    return min(at, row.duration_ms) if row.duration_ms else at
