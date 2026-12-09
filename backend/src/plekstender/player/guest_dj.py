"""The DJs that play along with anything (as Plexamp's Guest DJs do), and the Plex DJs on a
station.

Plekstender's own: the bridge (a few tracks from the sonic path between two of yours that are
far apart). The Plex DJs, as Plexamp has them:

- stretch: a sonic path from each of yours to the next, always (1-3 tracks), so it wanders
  further afield; on a station, the next pick comes from anywhere, with the path leading there;
- gemini: the closest-sounding track after each of yours;
- freeze: two more like each of yours, holding the mood a while;
- contempo: a track from the same era (its album's year, give or take two) after each;
- groupie: another track by the same artist after each.

The tracks come from Plex's sonic analysis (nearest and the sonic path), or from our own
where the person has chosen that and the track has been analysed
(plekstender.player.own_ears), and the mirrored
library, only those the person's own Plex account can see; spread out (plekstender.player.variety):
not always the very closest, what was heard lately less likely, artists already in the queue
less likely, and hits not overwhelming the rest.
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.api.schemas import GuestDj, RadioSong
from plekstender.db.models import Album, Track, UserItemState, UserServer
from plekstender.player.own_ears import OwnEars
from plekstender.player.variety import along, closest, draw, heard_lately, popularity_weight
from plekstender.plex.server import PlexServerClient
from plekstender.plex.tv import PlexError

FREEZE = 2  # tracks like each one, for freeze
STRETCH_MOST = 3  # tracks on a stretch's path
ERA = 2  # years either side of a track's, for contempo
FURTHER = slice(12, 40)  # a stretch with nowhere to go: one of these, further down the nearest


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
    track, year = known[after]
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

    def weight(t: Track, popular: bool = False, artist: bool = True) -> float:
        w = lately.get(t.rating_key, 1.0)
        if artist and t.artist_rating_key in artists:
            w *= SAME_ARTIST
        return w * (popularity_weight(t.popularity) if popular else 1.0)

    if dj in ("bridge", "stretch"):
        if next_key is None:
            if dj == "bridge":
                return DjAnswer([])
            further = (await nearest(client, after, own))[FURTHER]
            found = await _tracks(db, us, user_id, further)
            pick = draw(
                [found[k][0] for k in further if k in found and fresh(found[k][0])], weight, rng
            )
            return DjAnswer([_song(pick)] if pick else [])
        if dj == "bridge" and next_key in await nearest(client, after, own):
            return DjAnswer(close=True)  # (close enough: no bridge needed)
        path = await sonic_path(client, db, us, after, next_key, own)
        found = await _tracks(db, us, user_id, path)
        on = [found[k][0] for k in path if k in found and fresh(found[k][0])]
        if dj == "bridge":
            n = bridge_length(len(on), *bridge)
            if on and n == 0:
                return DjAnswer(close=True)  # (close enough, by the person's range)
        else:
            n = min(STRETCH_MOST, max(1, len(on) // 2))
        return DjAnswer([_song(t) for t in along(on, n, weight, rng)])

    if dj in ("gemini", "freeze"):
        near = await nearest(client, after, own)
        found = await _tracks(db, us, user_id, near)
        picks = [found[k][0] for k in near if k in found and fresh(found[k][0])]
        return DjAnswer(
            [_song(t) for t in closest(picks, 1 if dj == "gemini" else FREEZE, weight, rng)]
        )

    if dj == "groupie":
        if track.artist_rating_key is None:
            return DjAnswer([])
        rows = await db.scalars(
            select(Track).where(
                _seen(us, user_id), Track.artist_rating_key == track.artist_rating_key
            )
        )
        pick = draw(
            [t for t in rows if fresh(t)], lambda t: weight(t, popular=True, artist=False), rng
        )
        return DjAnswer([_song(pick)] if pick else [])

    # contempo: from the same era, preferably one that sounds like it, else any.
    if year is None:
        return DjAnswer([])
    near = await nearest(client, after, own)
    found = await _tracks(db, us, user_id, near)
    close = [
        found[k][0]
        for k in near
        if k in found
        and found[k][1] is not None
        and abs((found[k][1] or 0) - year) <= ERA
        and fresh(found[k][0])
        and found[k][0].artist_rating_key != track.artist_rating_key
    ]
    if close:
        return DjAnswer([_song(t) for t in closest(close, 1, weight, rng)])
    rows = await db.scalars(
        select(Track)
        .join(
            Album,
            and_(Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key),
        )
        .where(
            _seen(us, user_id),
            Album.year.between(year - ERA, year + ERA),
            Track.artist_rating_key != track.artist_rating_key,
        )
        .order_by(func.random())
        .limit(60)
    )
    pick = draw([t for t in rows if fresh(t)], lambda t: weight(t, popular=True), rng)
    return DjAnswer([_song(pick)] if pick else [])
