"""The DJ that plays along with anything: the bridge (a few tracks from the sonic path
between two of yours that are far apart).

The tracks come from the sonic analysis (nearest and the sonic path: ours, humpback.player.
own_ears) and the library, only those
the person can see; spread out (humpback.player.variety): what was heard lately less likely,
artists already in the queue less likely.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.api.schemas import GuestDj, RadioSong
from humpback.db.models import Album, LibraryConnection, Track, UserItemState
from humpback.federation import shared
from humpback.player.own_ears import OwnEars
from humpback.player.variety import along, heard_lately
from humpback.plex.server import AnyClient


def bridge_length(path: int, low: int = 0, high: int = 5) -> int:
    """How many tracks lead the way, by how many the sonic path between two has: how far apart
    they are (1 fairly close ... 5 far), spread over the person's range (`low` to `high`; 0-5
    by default, one a step), never more than the path has. Tracks that sound close (one of
    Plex's nearest) aren't bridged at all, whatever the range."""
    if path <= 0:
        return 0
    far = next((n for most, n in ((4, 1), (10, 2), (18, 3), (28, 4)) if path <= most), 5)
    return min(math.floor(low + far * (high - low) / 5 + 0.5), path)


def evenly(items: Sequence[int], n: int) -> list[int]:
    """n of the items, spread evenly along them (in order)."""
    if n <= 0 or not items:
        return []
    if n >= len(items):
        return list(items)
    return [items[round((i + 1) * len(items) / (n + 1)) - 1] for i in range(n)]


async def nearest(key: int, own: OwnEars | None) -> list[int]:
    """The tracks that sound most like one, closest first, by our own analysis; none when
    the track hasn't been analysed."""
    return await own.nearest(key) if own is not None else []


async def sonic_path(start: int, end: int, own: OwnEars | None) -> list[int]:
    """The tracks on the way from one to the other by our own analysis (the two left out);
    none when either hasn't been analysed."""
    return (await own.path(start, end) or []) if own is not None else []


def _seen(conn: LibraryConnection, user_id: int) -> Any:
    """The tracks the person can see: in their libraries, and their token can see them."""
    return and_(
        Track.library_id == conn.library_id,
        Track.section_key.in_(conn.music_section_keys),
        select(UserItemState.item_key)
        .where(
            UserItemState.user_id == user_id,
            UserItemState.library_id == Track.library_id,
            UserItemState.item_key == Track.item_key,
        )
        .exists(),
    )


async def _tracks(
    db: AsyncSession, conn: LibraryConnection, user_id: int, keys: Sequence[int]
) -> dict[int, tuple[Track, int | None]]:
    """These tracks (those the person can see), each with its album's year."""
    if not keys:
        return {}
    rows = await db.execute(
        select(Track, Album.year)
        .outerjoin(
            Album,
            and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
        )
        .where(_seen(conn, user_id), Track.item_key.in_(list(keys)))
    )
    # (A friend's track only a slow server has could stall the queue: left out.)
    slow = await shared.slow_tracks(db, conn.library_id)
    return {t.item_key: (t, year) for t, year in rows.all() if t.item_key not in slow}


def _song(t: Track) -> RadioSong:
    return RadioSong(item_key=t.item_key, title=t.title, artist=t.original_title, bridge=True)


@dataclass
class DjAnswer:
    """The DJ's tracks; `close`: the bridge had none to add because the two already sound
    close enough (not because it found nothing)."""

    songs: list[RadioSong] = field(default_factory=list)
    close: bool = False


# How likely a track by an artist already in the queue is, against another artist's.
SAME_ARTIST = 0.3


async def guest_songs(
    db: AsyncSession,
    client: AnyClient,
    conn: LibraryConnection,
    user_id: int,
    dj: GuestDj,
    after: int,
    next_key: int | None,
    avoid: Sequence[int],
    rng: random.Random | None = None,
    bridge: tuple[int, int] = (0, 5),
    own: OwnEars | None = None,
) -> DjAnswer:
    """The DJ's tracks to go right after `after` (one of yours that just started). `bridge`:
    the most and fewest the bridge puts in (the person's setting)."""
    rng = rng or random.Random()  # noqa: S311 - picking tracks, not secrets
    known = await _tracks(db, conn, user_id, [after])
    if after not in known:
        return DjAnswer([])
    track, _ = known[after]
    skip = {*avoid, after, *([next_key] if next_key else [])}
    # (Not the same track again, nor another version of it.)
    same = (track.artist_item_key, track.title_norm)

    def fresh(t: Track) -> bool:
        return t.item_key not in skip and (t.artist_item_key, t.title_norm) != same

    # Spread: what was heard lately, and artists already in the queue (or this one's), less
    # likely; a hit leaning rather than deciding (popular=True).
    lately = await heard_lately(db, conn, user_id)
    queued = await _tracks(db, conn, user_id, list(avoid)[-40:])
    artists = {t.artist_item_key for t, _ in queued.values()} | {track.artist_item_key}

    def weight(t: Track) -> float:
        w = lately.get(t.item_key, 1.0)
        return w * SAME_ARTIST if t.artist_item_key in artists else w

    if next_key is None:
        return DjAnswer([])
    if next_key in await nearest(after, own):
        return DjAnswer(close=True)  # (close enough: no bridge needed)
    path = await sonic_path(after, next_key, own)
    found = await _tracks(db, conn, user_id, path)
    on = [found[k][0] for k in path if k in found and fresh(found[k][0])]
    n = bridge_length(len(on), *bridge)
    if on and n == 0:
        return DjAnswer(close=True)  # (close enough, by the person's range)
    return DjAnswer([_song(t) for t in along(on, n, weight, rng)])
