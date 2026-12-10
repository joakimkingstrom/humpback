"""Plays of a library of Humpback's own, counted here: what Plex does for its libraries.

The player says what it's doing every quarter of a minute (the timeline). For a Plex library
that goes to Plex, which counts the play, and Humpback reads it back from Plex's history.
Here it's counted as it's told: a track is played once it's half heard, or four minutes of it
(the rule scrobbling goes by), and is a listen from when it started, in the same history as
every other play (source "own"), so the stats, the achievements and scrobbling to other
services follow. A track left before that, having started, is a skip.

What's playing is noted on the queue (`own_queues.playing`), so a play is counted once however
often the player reports, and a track played again from the start is a play of its own.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import and_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_queues
from humpback.db.models import Album, Artist, Listen, Track, UserItemState
from humpback.db.models.base import utcnow
from humpback.sync.parse import normalise_artist, normalise_title

SOURCE = "own"
COUNTS_AFTER_MS = 4 * 60 * 1000  # ...or half the track, whichever comes first
MIN_LENGTH_MS = 30 * 1000  # shorter than this is never a play
SKIP_AFTER_MS = 2 * 1000  # left before it's a play, but after this much: a skip
AGAIN_MS = 30 * 1000  # this far back from where it was: played again from the start


async def _states(
    db: AsyncSession, server_id: int, user_id: int, keys: list[int | None], **values: Any
) -> None:
    await db.execute(
        update(UserItemState)
        .where(
            UserItemState.user_id == user_id,
            UserItemState.server_id == server_id,
            UserItemState.rating_key.in_([k for k in keys if k is not None]),
        )
        .values(**values)
    )


async def _listen(
    db: AsyncSession, server_id: int, user_id: int, key: int, started: dt.datetime, ref: str
) -> bool:
    """The play in the history, and on the track, its album and its artist."""
    row = (
        await db.execute(
            select(Track, Album, Artist)
            .outerjoin(
                Album,
                and_(Album.server_id == server_id, Album.rating_key == Track.album_rating_key),
            )
            .outerjoin(
                Artist,
                and_(Artist.server_id == server_id, Artist.rating_key == Track.artist_rating_key),
            )
            .where(Track.server_id == server_id, Track.rating_key == key)
        )
    ).first()
    if row is None:
        return False
    track, album, artist = row
    name = track.original_title or (artist.title if artist else None)
    if not name or not track.title:
        return False
    added = await db.execute(
        insert(Listen)
        .values(
            user_id=user_id,
            listened_at=started,
            source=SOURCE,
            artist_name=name,
            album_name=album.title if album else None,
            track_name=track.title,
            artist_key=normalise_artist(name),
            album_key=normalise_title(album.title) if album else None,
            track_key=normalise_title(track.title),
            duration_ms=track.duration_ms,
            artist_mbid=artist.mbid if artist and not track.original_title else None,
            release_mbid=album.mbid if album else None,
            recording_mbid=track.mbid,
            server_id=server_id,
            rating_key=key,
            source_ref=ref,
        )
        .on_conflict_do_nothing()
        .returning(Listen.id)
    )
    if added.first() is None:
        return False
    await _states(
        db,
        server_id,
        user_id,
        [key, track.album_rating_key, track.artist_rating_key],
        view_count=UserItemState.view_count + 1,
        last_viewed_at=utcnow(),
    )
    return True


async def heard(
    db: AsyncSession, server_id: int, user_id: int, key: int, started: dt.datetime, ref: str
) -> bool:
    """A play told whole, by an app that keeps count itself (the Subsonic API's scrobble):
    in the history and on the track, as one the player here reported is."""
    return await _listen(db, server_id, user_id, key, started, ref)


async def told(
    db: AsyncSession,
    server_id: int,
    user_id: int,
    queue_id: int,
    item_id: int,
    *,
    time_ms: int,
    duration_ms: int,
) -> dt.datetime | None:
    """What the player says it's playing, and where in it. Returns when the play started,
    the moment it becomes one (the caller commits, then has the history follow up)."""
    queue = await own_queues.queue_row(db, server_id, user_id, queue_id, change=True)
    key = next((int(k) for i, k in queue.items if int(i) == item_id), None)
    if key is None:
        return None
    now = utcnow()
    playing: dict[str, Any] = dict(queue.playing or {})
    other = playing.get("item") != item_id
    if other or time_ms + AGAIN_MS < int(playing.get("at_ms") or 0):
        left = int(playing.get("at_ms") or 0)
        if other and playing and not playing.get("counted") and left >= SKIP_AFTER_MS:
            await _states(
                db,
                server_id,
                user_id,
                [playing.get("track")],
                skip_count=UserItemState.skip_count + 1,
            )
        started = now - dt.timedelta(milliseconds=time_ms)
        playing = {"item": item_id, "track": key, "started": started.isoformat(), "counted": False}
    playing["at_ms"] = time_ms
    counted = None
    if (
        not playing["counted"]
        and duration_ms >= MIN_LENGTH_MS
        and time_ms >= min(duration_ms // 2, COUNTS_AFTER_MS)
    ):
        playing["counted"] = True
        started = dt.datetime.fromisoformat(playing["started"])
        ref = f"own:{queue_id}:{item_id}:{int(started.timestamp())}"
        if await _listen(db, server_id, user_id, key, started, ref):
            counted = started
    queue.playing = playing
    if queue.selected_item_id != item_id:
        queue.selected_item_id = item_id
    queue.used_at = now
    return counted
