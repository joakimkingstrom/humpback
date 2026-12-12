"""The DJ that plays along with anything: the bridge (a few tracks from the sonic path
between two of yours that are far apart).

The tracks come from the sonic analysis (nearest and the sonic path: ours, humpback.player.
own_ears, or Plex's while a Plex library is still read) and the mirrored library, only those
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
from humpback.db.models import Album, Track, UserItemState, UserServer
from humpback.player.own_ears import OwnEars
from humpback.player.variety import along, heard_lately
from humpback.plex.server import PlexServerClient
from humpback.plex.tv import PlexError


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


async def nearest(client: PlexServerClient, key: int, own: OwnEars | None = None) -> list[int]:
    """The tracks that sound most like one, closest first: by our own analysis when that's
    asked for (`own`) and the track has one, else by Plex's."""
    if own is not None and (ours := await own.nearest(key)):
        return ours
    try:
        items = await client.nearest(key, limit=40)
    except PlexError:
        return []
    out = []
    for item in items:
        try:
            out.append(int(item.get("ratingKey") or 0))
        except TypeError, ValueError:
            continue
    return [k for k in out if k]


async def sonic_path(
    client: PlexServerClient,
    db: AsyncSession,
    us: UserServer,
    start: int,
    end: int,
    own: OwnEars | None = None,
) -> list[int]:
    """The tracks on the sonic path from one to the other (the two left out): our own when
    that's asked for (`own`) and both have been analysed, else Plex's."""
    if own is not None and (ours := await own.path(start, end)) is not None:
        return ours
    song = await db.get(Track, (us.server_id, start))
    if song is None:
        return []
    try:
        path = await client.sonic_path(song.section_key, start, end)
    except PlexError:
        return []
    keys: list[int] = []
    for item in path:
        try:
            k = int(item.get("ratingKey") or 0)
        except TypeError, ValueError:
            continue
        if k and k not in (start, end):
            keys.append(k)
    return keys


def _seen(us: UserServer, user_id: int) -> Any:
    """The tracks the person can see: in their libraries, and their token can see them."""
    return and_(
        Track.server_id == us.server_id,
        Track.section_key.in_(us.music_section_keys),
        select(UserItemState.rating_key)
        .where(
            UserItemState.user_id == user_id,
            UserItemState.server_id == Track.server_id,
            UserItemState.rating_key == Track.rating_key,
        )
        .exists(),
    )


async def _tracks(
    db: AsyncSession, us: UserServer, user_id: int, keys: Sequence[int]
) -> dict[int, tuple[Track, int | None]]:
    """These tracks (those the person can see), each with its album's year."""
    if not keys:
        return {}
    rows = await db.execute(
        select(Track, Album.year)
        .outerjoin(
            Album,
            and_(Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key),
        )
        .where(_seen(us, user_id), Track.rating_key.in_(list(keys)))
    )
    return {t.rating_key: (t, year) for t, year in rows.all()}


def _song(t: Track) -> RadioSong:
    return RadioSong(rating_key=t.rating_key, title=t.title, artist=t.original_title, bridge=True)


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
    client: PlexServerClient,
    us: UserServer,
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
    known = await _tracks(db, us, user_id, [after])
    if after not in known:
        return DjAnswer([])
    track, _ = known[after]
    skip = {*avoid, after, *([next_key] if next_key else [])}
    # (Not the same track again, nor another version of it.)
    same = (track.artist_rating_key, track.title_norm)

    def fresh(t: Track) -> bool:
        return t.rating_key not in skip and (t.artist_rating_key, t.title_norm) != same

    # Spread: what was heard lately, and artists already in the queue (or this one's), less
    # likely; a hit leaning rather than deciding (popular=True).
    lately = await heard_lately(db, us, user_id)
    queued = await _tracks(db, us, user_id, list(avoid)[-40:])
    artists = {t.artist_rating_key for t, _ in queued.values()} | {track.artist_rating_key}

    def weight(t: Track) -> float:
        w = lately.get(t.rating_key, 1.0)
        return w * SAME_ARTIST if t.artist_rating_key in artists else w

    if next_key is None:
        return DjAnswer([])
    if next_key in await nearest(client, after, own):
        return DjAnswer(close=True)  # (close enough: no bridge needed)
    path = await sonic_path(client, db, us, after, next_key, own)
    found = await _tracks(db, us, user_id, path)
    on = [found[k][0] for k in path if k in found and fresh(found[k][0])]
    n = bridge_length(len(on), *bridge)
    if on and n == 0:
        return DjAnswer(close=True)  # (close enough, by the person's range)
    return DjAnswer([_song(t) for t in along(on, n, weight, rng)])
