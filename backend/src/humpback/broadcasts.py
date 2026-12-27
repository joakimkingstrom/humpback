"""Broadcasts: a public link to what someone's playing right now. Whoever opens it hears the
same track at the same place, without signing in.

The page plays each track itself, from where the broadcaster's player is (as its timeline says,
humpback.server_stats.playing), and hears of every change down a line of its own (GET
/api/broadcast/{token}/line): the person's players wake it as they wake each other
(humpback.player.commands). Listeners are about a second apart from the broadcaster, not in
step.

What a link gives, and no more: the track playing and the ones either side of it in the queue
(so a listener a moment behind can finish, and the next can load), by their place in the queue,
never the tracks' own keys or files; what's coming up, when the broadcaster shows it; and the
playing track's lyrics and what's written about its artist and album. Tracks are only sent to
someone whose line is open, so no more listen than there's room for, and each may take only so
much. A paired server's tracks aren't sent on: they're shared with us, not with everyone.

A person has one broadcast at a time, off until an admin allows them, and needs an https
address, as public links do (humpback.sharing). It follows one player, and moves with the music
when another of theirs carries on from it. Nothing a listener does changes anything of the
broadcaster's.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import secrets
from typing import Literal

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sharing
from humpback.db.models import (
    Album,
    Artist,
    Broadcast,
    BroadcastListener,
    LibraryConnection,
    NowPlaying,
    OwnQueue,
    Track,
)
from humpback.db.models.base import utcnow
from humpback.library.queries import visible
from humpback.server_stats import playing as now_playing

SEEN_FOR = dt.timedelta(seconds=50)  # a listener not seen this long has gone
COMING = 20  # how many of the tracks to come are shown
KEPT = dt.timedelta(days=1)  # an ended broadcast
# What one listener may be sent: a few tracks at once (loading ahead, seeking back into step),
# and then more than any track takes to play (1 MB a second: CD quality is about 0.1).
HEAD_START = 300_000_000
A_SECOND = 1_000_000

State = Literal["playing", "paused", "off"]


def live(now: dt.datetime) -> tuple[object, ...]:
    """The conditions of a broadcast that's still on."""
    return (
        Broadcast.ended_at.is_(None),
        (Broadcast.expires_at.is_(None)) | (Broadcast.expires_at > now),
    )


async def of(db: AsyncSession, user_id: int) -> Broadcast | None:
    """The person's broadcast, if there's one on."""
    found: Broadcast | None = await db.scalar(
        select(Broadcast).where(Broadcast.user_id == user_id, *live(utcnow()))  # type: ignore[arg-type]
    )
    return found


async def by_token(db: AsyncSession, token: str) -> Broadcast | None:
    if len(token) > 64:
        return None
    found: Broadcast | None = await db.scalar(
        select(Broadcast).where(
            Broadcast.token_hash == sharing.token_hash(token),
            *live(utcnow()),  # type: ignore[arg-type]
        )
    )
    return found


async def end(db: AsyncSession, user_id: int) -> None:
    """The person's broadcast ends: its link stops working. The caller commits."""
    await db.execute(
        update(Broadcast)
        .where(Broadcast.user_id == user_id, Broadcast.ended_at.is_(None))
        .values(ended_at=utcnow())
    )


async def follow(db: AsyncSession, user_id: int, from_player: str, player: str) -> None:
    """The music moved to another of the person's players: their broadcast goes with it."""
    await db.execute(
        update(Broadcast)
        .where(
            Broadcast.user_id == user_id,
            Broadcast.ended_at.is_(None),
            Broadcast.player == from_player,
        )
        .values(player=player)
    )


async def clear_away(db: AsyncSession) -> None:
    """Broadcasts that ended a while ago, and listeners whose page went without saying."""
    now = utcnow()
    await db.execute(
        delete(Broadcast).where(
            (Broadcast.ended_at < now - KEPT) | (Broadcast.expires_at < now - KEPT)
        )
    )
    await db.execute(delete(BroadcastListener).where(BroadcastListener.seen_at < now - SEEN_FOR))


# --- who's listening ------------------------------------------------------------------------


async def listeners(db: AsyncSession, broadcast_id: int) -> int:
    count = await db.scalar(
        select(func.count()).where(
            BroadcastListener.broadcast_id == broadcast_id,
            BroadcastListener.seen_at > utcnow() - SEEN_FOR,
        )
    )
    return int(count or 0)


async def let_in(db: AsyncSession, broadcast_id: int, back: str | None = None) -> str | None:
    """A place for one more listener: their id (None: it's full). `back`: who they were, when
    their line dropped a moment ago: the same place. One at a time, so two can't take the last
    place. The caller commits."""
    most = await db.scalar(
        select(Broadcast.most).where(Broadcast.id == broadcast_id).with_for_update()
    )
    if most is not None and back is not None and await may_take(db, broadcast_id, back) is not None:
        await still_here(db, back)
        return back
    if most is None or await listeners(db, broadcast_id) >= most:
        return None
    listener = secrets.token_urlsafe(24)
    db.add(BroadcastListener(id=listener, broadcast_id=broadcast_id))
    await db.flush()
    return listener


async def still_here(db: AsyncSession, listener: str) -> None:
    await db.execute(
        update(BroadcastListener).where(BroadcastListener.id == listener).values(seen_at=utcnow())
    )


async def gone(db: AsyncSession, listener: str) -> None:
    await db.execute(delete(BroadcastListener).where(BroadcastListener.id == listener))


async def may_take(db: AsyncSession, broadcast_id: int, listener: str) -> bool | None:
    """Whether a listener may be sent more (None: they aren't listening)."""
    row = await db.get(BroadcastListener, listener) if len(listener) <= 64 else None
    now = utcnow()
    if row is None or row.broadcast_id != broadcast_id or row.seen_at <= now - SEEN_FOR:
        return None
    return row.sent < HEAD_START + (now - row.since).total_seconds() * A_SECOND


async def sent(db: AsyncSession, listener: str, size: int) -> None:
    await db.execute(
        update(BroadcastListener)
        .where(BroadcastListener.id == listener)
        .values(sent=BroadcastListener.sent + size)
    )


# --- what's on ------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class OnAir:
    """What the broadcaster's player is doing: its state, where it is (ms), and the items of
    its queue around the one playing: (item id, track key), `at` the playing one's place."""

    state: State
    position_ms: int = 0
    items: list[tuple[int, int]] = dataclasses.field(default_factory=list)
    at: int = 0

    def near(self) -> dict[int, int]:
        """The playing item and those either side: what a listener may be sent."""
        return dict(self.items[max(0, self.at - 1) : self.at + 2])

    def coming(self) -> list[tuple[int, int]]:
        return self.items[self.at + 1 : self.at + 1 + COMING]


async def on_air(db: AsyncSession, cast: Broadcast, library_id: int) -> OnAir:
    """What `cast` is playing. Off: nothing, or its player hasn't been heard from for a while."""
    row = await db.get(NowPlaying, (cast.user_id, cast.player))
    if (
        row is None
        or row.library_id != library_id
        or row.queue_id is None
        or not now_playing.still(row)
    ):
        return OnAir("off")
    queue = await db.get(OwnQueue, row.queue_id)
    if queue is None or queue.user_id != cast.user_id or queue.library_id != library_id:
        return OnAir("off")
    items = [(int(i[0]), int(i[1])) for i in queue.items]
    at = next((n for n, (item, _) in enumerate(items) if item == row.item_id), None)
    if at is None:
        return OnAir("off")
    return OnAir(
        "paused" if row.state == "paused" else "playing",
        now_playing.left_at(row),
        items,
        at,
    )


@dataclasses.dataclass(frozen=True)
class Shown:
    """A track as listeners see it."""

    track: Track
    artist: str | None
    album: Album | None

    @property
    def playable(self) -> bool:
        return bool(self.track.part_key)  # (a paired server's has no file here)


async def shown(
    db: AsyncSession, cast: Broadcast, conn: LibraryConnection, keys: set[int]
) -> dict[int, Shown]:
    """These tracks, as the broadcaster can see them, by their keys."""
    if not keys:
        return {}
    state, cond, where = visible(Track, cast.user_id, conn)
    rows = await db.execute(
        select(Track, Artist.title, Album)
        .join(state, cond)
        .outerjoin(
            Artist,
            (Artist.library_id == Track.library_id) & (Artist.item_key == Track.artist_item_key),
        )
        .outerjoin(
            Album, (Album.library_id == Track.library_id) & (Album.item_key == Track.album_item_key)
        )
        .where(*where, Track.item_key.in_(keys))
    )
    return {t.item_key: Shown(t, t.original_title or artist, album) for t, artist, album in rows}
