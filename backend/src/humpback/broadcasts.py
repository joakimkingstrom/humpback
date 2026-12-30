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
broadcaster's by itself.

When the broadcaster lets them, listeners ask for tracks and vote for them, from the whole
library or one playlist. They only ever write to a list of requests: the broadcaster puts one
in the queue, or, with `auto_add`, the one with the most votes goes in when fewer than two
tracks are lined up. A search gives the tracks' keys, which do nothing without signing in.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import secrets
from typing import Any, Literal

from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_queues, sharing
from humpback.db.fold import folded
from humpback.db.models import (
    Album,
    Artist,
    Broadcast,
    BroadcastAdded,
    BroadcastBlock,
    BroadcastListener,
    BroadcastRequest,
    BroadcastVote,
    LibraryConnection,
    NowPlaying,
    OwnPlaylist,
    OwnQueue,
    Track,
)
from humpback.db.models.base import utcnow
from humpback.errors import LibraryError
from humpback.federation.shared import FRIENDS
from humpback.library.queries import like_pattern, visible
from humpback.player import commands
from humpback.server_stats import playing as now_playing

SEEN_FOR = dt.timedelta(seconds=50)  # a listener not seen this long has gone
COMING = 20  # how many of the tracks to come are shown
KEPT = dt.timedelta(days=1)  # an ended broadcast
# What one listener may be sent: a few tracks at once (loading ahead, seeking back into step),
# and then more than any track takes to play (1 MB a second: CD quality is about 0.1).
HEAD_START = 300_000_000
A_SECOND = 1_000_000

MOST_WAITING = 50  # requests on one broadcast
EACH_WAITING = 5  # and from one listener
MOST_ADDED = 30  # tracks added by listeners, still to come
EACH_ADDED = 3  # and by one listener
FOUND = 12  # a search's results
LINED_UP = 2  # fewer than this ahead: the top request goes in by itself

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


async def let_in(
    db: AsyncSession, broadcast_id: int, back: str | None = None, visitor: str | None = None
) -> str | None:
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
    db.add(BroadcastListener(id=listener, broadcast_id=broadcast_id, visitor=visitor))
    await db.flush()
    return listener


async def still_here(db: AsyncSession, listener: str, now: dt.datetime | None = None) -> bool:
    """Seen just now, or at `now` (False: they've no place any more)."""
    seen = await db.scalar(
        update(BroadcastListener)
        .where(BroadcastListener.id == listener)
        .values(seen_at=now or utcnow())
        .returning(BroadcastListener.id)
    )
    return seen is not None


async def gone(db: AsyncSession, listener: str, touched: dt.datetime) -> None:
    """Their line closed, which last saw them at `touched`: their place goes, unless they've
    been seen since, by a line they opened to another of the web processes."""
    await db.execute(
        delete(BroadcastListener).where(
            BroadcastListener.id == listener, BroadcastListener.seen_at <= touched
        )
    )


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
    requested: frozenset[int] = frozenset()  # the items listeners asked for
    fades: dict[str, Any] = dataclasses.field(default_factory=dict)  # (NowPlaying.fades)
    queue_id: int | None = None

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
        frozenset(int(i) for i, by in queue.marks.items() if by == "request"),
        row.fades or {},
        queue.id,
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


# --- requests and votes -----------------------------------------------------------------------


class Refused(Exception):
    """A request or a vote that isn't taken, and why (for the listener to read)."""


CLOSED = "Requests are closed for now."


def tidy_name(name: str | None) -> str | None:
    """A listener's name as they gave it, kept short and plain."""
    plain = "".join(c for c in " ".join((name or "").split()) if c.isprintable())
    return plain[:24].strip() or None


async def visitor_of(db: AsyncSession, broadcast_id: int, listener: str) -> str | None:
    """Who a listener is, for one vote each (None: they aren't listening)."""
    if await may_take(db, broadcast_id, listener) is None:
        return None
    row = await db.get(BroadcastListener, listener)
    return (row.visitor or row.id) if row else None


async def blocked(db: AsyncSession, broadcast_id: int, visitor: str) -> bool:
    return await db.get(BroadcastBlock, (broadcast_id, visitor)) is not None


async def playlist_of(
    db: AsyncSession, cast: Broadcast, library_id: int, key: int | None = None
) -> OwnPlaylist | None:
    """The playlist listeners ask from (or the person's playlist `key`), if it's there."""
    found: OwnPlaylist | None = await db.scalar(
        select(OwnPlaylist).where(
            OwnPlaylist.id == (key if key is not None else cast.from_playlist),
            OwnPlaylist.library_id == library_id,
            OwnPlaylist.user_id == cast.user_id,
        )
    )
    return found


async def _askable(
    db: AsyncSession, cast: Broadcast, conn: LibraryConnection
) -> tuple[object, object, tuple[object, ...]]:
    """What listeners may ask for, as a query's join and conditions: the tracks with a file
    here that the broadcaster's own search finds, or those of the playlist."""
    state, cond, where = visible(Track, cast.user_id, conn, mine=cast.from_playlist is None)
    where += (Track.part_key.is_not(None), Track.section_key.not_in(FRIENDS))
    if cast.from_playlist is not None:
        playlist = await playlist_of(db, cast, conn.library_id)
        where += (Track.item_key.in_([int(k) for k in playlist.track_keys] if playlist else []),)
    return state, cond, where


async def may_ask_for(
    db: AsyncSession, cast: Broadcast, conn: LibraryConnection, item_key: int
) -> bool:
    state, cond, where = await _askable(db, cast, conn)
    found = await db.scalar(
        select(Track.item_key).join(state, cond).where(*where, Track.item_key == item_key)  # type: ignore[arg-type]
    )
    return found is not None


async def search(db: AsyncSession, cast: Broadcast, conn: LibraryConnection, q: str) -> list[Shown]:
    """Tracks whose title, artist, and album have every word of `q` between them (accents and
    punctuation aside), one version a track: those with it in the title first, then the most
    popular."""
    words = q.split()[:8]
    if not words:
        return []
    state, cond, where = await _askable(db, cast, conn)
    keys = func.concat_ws(" ", Track.title_key, Artist.title_key, Album.title_key)
    names = func.concat_ws(" ", Track.title, Track.original_title, Artist.title, Album.title)
    has = [
        or_(keys.contains(key), names.ilike(like_pattern(word), escape="\\"))
        if (key := folded(word))
        else names.ilike(like_pattern(word), escape="\\")
        for word in words
    ]
    rows = (
        await db.execute(
            select(Track, Artist.title, Album)
            .ext(distinct_on(Track.artist_key, Track.title_norm))
            .join(state, cond)  # type: ignore[arg-type]
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Track.library_id,
                    Artist.item_key == Track.artist_item_key,
                ),
            )
            .outerjoin(
                Album,
                and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
            )
            .where(*where, *has)  # type: ignore[arg-type]
            .order_by(Track.artist_key, Track.title_norm, Track.score.desc().nulls_last())
            .limit(500)
        )
    ).all()
    wanted = folded(q)

    def rank(row: tuple[Track, str | None, Album | None]) -> tuple[bool, bool, float, str]:
        title = folded(row[0].title)
        return (title != wanted, not title.startswith(wanted), -(row[0].score or 0), title)

    best = sorted(((t, artist, album) for t, artist, album in rows), key=rank)[:FOUND]
    return [Shown(t, t.original_title or artist, album) for t, artist, album in best]


@dataclasses.dataclass(frozen=True)
class Waiting:
    id: int
    item_key: int
    name: str | None
    votes: int
    voted: bool  # by the visitor it's for


async def waiting(db: AsyncSession, broadcast_id: int, visitor: str | None = None) -> list[Waiting]:
    """The requests waiting: the most votes first, then the oldest."""
    votes = func.count(BroadcastVote.visitor)
    rows = await db.execute(
        select(
            BroadcastRequest,
            votes,
            func.coalesce(func.bool_or(BroadcastVote.visitor == visitor), False),
        )
        .outerjoin(BroadcastVote, BroadcastVote.request_id == BroadcastRequest.id)
        .where(BroadcastRequest.broadcast_id == broadcast_id)
        .group_by(BroadcastRequest.id)
        .order_by(votes.desc(), BroadcastRequest.id)
    )
    return [Waiting(r.id, r.item_key, r.name, int(n), bool(mine)) for r, n, mine in rows]


async def requests_changed(db: AsyncSession, cast: Broadcast) -> None:
    """The listeners' lines look again (not the person's players), once committed."""
    await commands.wake(db, cast.user_id, f"broadcast:{cast.id}")


async def _hold(db: AsyncSession, cast: Broadcast) -> None:
    """One change to a broadcast's requests at a time, so the limits hold. (Where the queue is
    changed too, that's held first.)"""
    await db.execute(select(Broadcast.id).where(Broadcast.id == cast.id).with_for_update())


async def _taking(db: AsyncSession, cast: Broadcast, visitor: str, can: str = "request") -> None:
    if cast.can != can or not cast.requests_open or await blocked(db, cast.id, visitor):
        raise Refused(CLOSED)


async def ask(
    db: AsyncSession,
    cast: Broadcast,
    conn: LibraryConnection,
    visitor: str,
    item_key: int,
    name: str | None,
) -> None:
    """A listener asks for a track: one that's waiting already gets their vote. The caller
    commits."""
    await _hold(db, cast)
    await _taking(db, cast, visitor)
    air = await on_air(db, cast, conn.library_id)
    if air.state == "off":
        raise Refused("Nothing is playing right now.")
    if item_key in (k for _, k in air.items[air.at :]):
        raise Refused("That one's already coming up.")
    if not await may_ask_for(db, cast, conn, item_key):
        raise Refused("That one can't be requested.")
    there = await db.scalar(
        select(BroadcastRequest.id).where(
            BroadcastRequest.broadcast_id == cast.id, BroadcastRequest.item_key == item_key
        )
    )
    if there is None:
        of_all, of_theirs = (
            await db.execute(
                select(
                    func.count(), func.count().filter(BroadcastRequest.visitor == visitor)
                ).where(BroadcastRequest.broadcast_id == cast.id)
            )
        ).one()
        if of_theirs >= EACH_WAITING:
            raise Refused("You have five requests waiting. Ask for more once one has played.")
        if of_all >= MOST_WAITING:
            raise Refused("There are plenty of requests waiting. Try again later.")
        row = BroadcastRequest(
            broadcast_id=cast.id, item_key=item_key, visitor=visitor, name=tidy_name(name)
        )
        db.add(row)
        await db.flush()
        there = row.id
    await _vote_in(db, there, visitor)
    await requests_changed(db, cast)


async def _vote_in(db: AsyncSession, request_id: int, visitor: str) -> None:
    await db.execute(
        insert(BroadcastVote)
        .values(request_id=request_id, visitor=visitor)
        .on_conflict_do_nothing()
    )


async def _voteless_go(db: AsyncSession, broadcast_id: int) -> None:
    """Requests nobody votes for any more (whoever asked took theirs back) go."""
    await db.execute(
        delete(BroadcastRequest).where(
            BroadcastRequest.broadcast_id == broadcast_id,
            ~exists().where(BroadcastVote.request_id == BroadcastRequest.id),
        )
    )


async def vote(db: AsyncSession, cast: Broadcast, visitor: str, request_id: int, on: bool) -> None:
    """A listener's vote for a request, or taken back. The caller commits."""
    await _hold(db, cast)
    await _taking(db, cast, visitor)
    if await _request(db, cast, request_id) is None:
        raise Refused("That request has gone.")
    if on:
        await _vote_in(db, request_id, visitor)
    else:
        await db.execute(
            delete(BroadcastVote).where(
                BroadcastVote.request_id == request_id, BroadcastVote.visitor == visitor
            )
        )
        await _voteless_go(db, cast.id)
    await requests_changed(db, cast)


async def _request(db: AsyncSession, cast: Broadcast, request_id: int) -> BroadcastRequest | None:
    found: BroadcastRequest | None = await db.scalar(
        select(BroadcastRequest).where(
            BroadcastRequest.id == request_id, BroadcastRequest.broadcast_id == cast.id
        )
    )
    return found


async def turn_down(db: AsyncSession, cast: Broadcast, request_id: int) -> None:
    """The broadcaster takes a request away. The caller commits."""
    await _hold(db, cast)
    await db.execute(
        delete(BroadcastRequest).where(
            BroadcastRequest.id == request_id, BroadcastRequest.broadcast_id == cast.id
        )
    )
    await requests_changed(db, cast)


async def block(db: AsyncSession, cast: Broadcast, request_id: int) -> None:
    """No more requests or votes from whoever made this one: theirs go. (By what their browser
    keeps, so someone set on it gets round it.) The caller commits."""
    await _hold(db, cast)
    row = await _request(db, cast, request_id)
    if row is None:
        return
    await _block(db, cast, row.visitor)
    await requests_changed(db, cast)


async def _block(db: AsyncSession, cast: Broadcast, visitor: str) -> None:
    await db.execute(
        insert(BroadcastBlock)
        .values(broadcast_id=cast.id, visitor=visitor)
        .on_conflict_do_nothing()
    )
    mine = select(BroadcastRequest.id).where(BroadcastRequest.broadcast_id == cast.id)
    await db.execute(
        delete(BroadcastVote)
        .where(BroadcastVote.visitor == visitor, BroadcastVote.request_id.in_(mine))
        .execution_options(synchronize_session=False)
    )
    await db.execute(
        delete(BroadcastRequest).where(
            BroadcastRequest.broadcast_id == cast.id, BroadcastRequest.visitor == visitor
        )
    )
    await _voteless_go(db, cast.id)


# --- into the queue ---------------------------------------------------------------------------

# What a radio and the DJs put in by themselves: not lined up by anyone.
PICKED = ("station", "station-dj", "dj")


def _ahead(queue: OwnQueue, item_id: int) -> list[tuple[int, int]]:
    items = [(int(i), int(k)) for i, k in queue.items]
    at = next((n for n, (i, _) in enumerate(items) if i == item_id), len(items))
    return items[at + 1 :]


def _lined_up(queue: OwnQueue, item_id: int) -> list[int]:
    """The items ahead that somebody chose."""
    return [i for i, _ in _ahead(queue, item_id) if queue.marks.get(str(i)) not in PICKED]


def _goes_after(queue: OwnQueue, item_id: int) -> int | None:
    """The item a request goes after (None: at the end). A radio is always ten tracks ahead of
    itself, so there it goes before those: after the last one somebody chose, or the next one,
    which is on its way already."""
    ahead = _ahead(queue, item_id)
    if queue.station is None or not ahead:
        return None
    chosen = _lined_up(queue, item_id)
    return chosen[-1] if chosen else ahead[0][0]


async def _playing_queue(
    db: AsyncSession, cast: Broadcast, library_id: int
) -> tuple[OwnQueue, int] | None:
    """The queue on air, held for a change with the requests, and the item playing."""
    if (await on_air(db, cast, library_id)).state == "off":
        return None
    row = await db.get(NowPlaying, (cast.user_id, cast.player))
    if row is None or row.queue_id is None or row.item_id is None:
        return None
    try:
        queue = await own_queues.queue_row(db, library_id, cast.user_id, row.queue_id, change=True)
    except LibraryError:
        return None
    await _hold(db, cast)
    return queue, row.item_id


async def _put_in(db: AsyncSession, queue: OwnQueue, item_id: int, item_key: int) -> int | None:
    """The track in the queue, after `item_id` as _goes_after has it: its new item (None: it
    was put in meanwhile)."""
    new = None
    if item_key not in (k for _, k in _ahead(queue, item_id)):
        [new] = own_queues.put_in(queue, [item_key], _goes_after(queue, item_id), mark="request")
    await db.execute(
        delete(BroadcastRequest).where(
            BroadcastRequest.item_key == item_key,
            BroadcastRequest.broadcast_id.in_(
                select(Broadcast.id).where(
                    Broadcast.user_id == queue.user_id, Broadcast.ended_at.is_(None)
                )
            ),
        )
    )
    return new


async def _tell(db: AsyncSession, cast: Broadcast, queue: OwnQueue) -> None:
    """The player reads its queue again, and the listeners hear."""
    await commands.send(
        db,
        cast.user_id,
        cast.player,
        "queue",
        args={"queue_id": queue.id, "version": queue.version},
    )
    await requests_changed(db, cast)


async def take(db: AsyncSession, cast: Broadcast, library_id: int, request_id: int) -> bool:
    """The broadcaster puts a request in the queue (False: nothing's playing to add it to).
    The caller commits."""
    on = await _playing_queue(db, cast, library_id)
    if on is None:
        return False
    row = await _request(db, cast, request_id)
    if row is not None:  # (gone: added a moment ago)
        await _put_in(db, *on, row.item_key)
        await _tell(db, cast, on[0])
    return True


async def top_request(
    db: AsyncSession, cast: Broadcast, library_id: int, *, tell: bool = True
) -> int | None:
    """With `auto_add`: the request with the most votes goes in the queue, if fewer than two
    tracks are lined up (a radio's own don't count). Returns the queue's version when it
    changed. `tell`: not when it's the player asking. The caller commits, before (so nothing
    of the requests' is held) and after."""
    if cast.can != "request" or not cast.auto_add:
        return None
    if not await waiting(db, cast.id):
        return None
    on = await _playing_queue(db, cast, library_id)
    if on is None:
        return None
    queue, item_id = on
    added = False
    for request in await waiting(db, cast.id):  # (as it is now that the queue's held)
        if len(_lined_up(queue, item_id)) >= LINED_UP:
            break
        await _put_in(db, queue, item_id, request.item_key)
        added = True
    if not added:
        return None
    if tell:
        await _tell(db, cast, queue)
    else:
        await requests_changed(db, cast)
    return queue.version


# --- added by listeners themselves ------------------------------------------------------------


async def added(
    db: AsyncSession, cast: Broadcast, queue_id: int | None, ahead: list[tuple[int, int]]
) -> list[tuple[BroadcastAdded, int]]:
    """What listeners put in the queue that's still to come (`ahead`: the items after the one
    playing), in its order, with each track's key."""
    if queue_id is None or not ahead:
        return []
    rows = await db.scalars(
        select(BroadcastAdded).where(
            BroadcastAdded.broadcast_id == cast.id, BroadcastAdded.queue_id == queue_id
        )
    )
    theirs = {r.item_id: r for r in rows}
    return [(theirs[i], k) for i, k in ahead if i in theirs]


async def add(
    db: AsyncSession,
    cast: Broadcast,
    conn: LibraryConnection,
    visitor: str,
    item_key: int,
    name: str | None,
) -> None:
    """A listener puts a track in the queue on air, where a request would go. Everything's
    looked at with the queue held, so two at once can't go over a limit. The caller commits."""
    on = await _playing_queue(db, cast, conn.library_id)
    await _taking(db, cast, visitor, "add")
    if on is None:
        raise Refused("Nothing is playing right now.")
    queue, playing = on
    ahead = _ahead(queue, playing)
    if item_key in {k for _, k in ahead} | {int(k) for i, k in queue.items if int(i) == playing}:
        raise Refused("That one's already coming up.")
    if not await may_ask_for(db, cast, conn, item_key):
        raise Refused("That one can't be added.")
    there = await added(db, cast, queue.id, ahead)
    if sum(row.visitor == visitor for row, _ in there) >= EACH_ADDED:
        raise Refused("You have three tracks coming up. Add more once one has played.")
    if len(there) >= MOST_ADDED:
        raise Refused("There are plenty of tracks coming up. Try again later.")
    new = await _put_in(db, queue, playing, item_key)
    if new is not None:
        db.add(
            BroadcastAdded(
                broadcast_id=cast.id,
                queue_id=queue.id,
                item_id=new,
                visitor=visitor,
                name=tidy_name(name),
            )
        )
    await _tell(db, cast, queue)


async def take_back(
    db: AsyncSession, cast: Broadcast, library_id: int, item_id: int, *, block: bool = False
) -> None:
    """The broadcaster takes a track a listener added out of the queue, before it plays;
    `block`: with all of theirs, and nothing more is taken from them. The caller commits."""
    on = await _playing_queue(db, cast, library_id)
    if on is None:
        return
    queue, playing = on
    there = [row for row, _ in await added(db, cast, queue.id, _ahead(queue, playing))]
    row = next((r for r in there if r.item_id == item_id), None)
    if row is None and block:  # (it's playing by now, or has: whoever added it is still known)
        row = await db.get(BroadcastAdded, (cast.id, queue.id, item_id))
    if row is None:
        return
    visitor = row.visitor
    out = [r for r in there if (r.visitor == visitor if block else r.item_id == item_id)]
    own_queues.take_out(queue, [r.item_id for r in out])
    for r in out:
        await db.delete(r)
    if block:
        await _block(db, cast, visitor)
    await _tell(db, cast, queue)
