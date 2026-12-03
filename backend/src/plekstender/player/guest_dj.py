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

The tracks come from Plex's sonic analysis (nearest and the sonic path) and the mirrored
library, only those the person's own Plex account can see.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.api.schemas import GuestDj, RadioSong
from plekstender.db.models import Album, Track, UserItemState, UserServer
from plekstender.plex.server import PlexServerClient
from plekstender.plex.tv import PlexError

FREEZE = 2  # tracks like each one, for freeze
STRETCH_MOST = 3  # tracks on a stretch's path
ERA = 2  # years either side of a track's, for contempo
FURTHER = slice(12, 40)  # a stretch with nowhere to go: one of these, further down the nearest


def bridge_length(path: int) -> int:
    """How many tracks lead the way, by how many the sonic path between two has."""
    if path <= 0:
        return 0
    for most, n in ((4, 1), (10, 2), (18, 3), (28, 4)):
        if path <= most:
            return min(n, path)
    return min(5, path)


def evenly(items: Sequence[int], n: int) -> list[int]:
    """n of the items, spread evenly along them (in order)."""
    if n <= 0 or not items:
        return []
    if n >= len(items):
        return list(items)
    return [items[round((i + 1) * len(items) / (n + 1)) - 1] for i in range(n)]


async def nearest(client: PlexServerClient, key: int) -> list[int]:
    """The tracks that sound most like one, closest first (Plex's sonic analysis)."""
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
    client: PlexServerClient, db: AsyncSession, us: UserServer, start: int, end: int
) -> list[int]:
    """The tracks on Plex's sonic path from one to the other (the two left out)."""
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
    return {t.rating_key: (t, year) for t, year in rows.tuples()}


def _song(t: Track) -> RadioSong:
    return RadioSong(rating_key=t.rating_key, title=t.title, artist=t.original_title, bridge=True)


def _pick(tracks: list[Track], rng: random.Random) -> Track | None:
    """One of them, the more popular more likely."""
    if not tracks:
        return None
    return rng.choices(tracks, weights=[(t.popularity or 0) + 100 for t in tracks], k=1)[0]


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
) -> list[RadioSong]:
    """The DJ's tracks to go right after `after` (one of yours that just started)."""
    rng = rng or random.Random()  # noqa: S311 - picking tracks, not secrets
    known = await _tracks(db, us, user_id, [after])
    if after not in known:
        return []
    track, year = known[after]
    skip = {*avoid, after, *([next_key] if next_key else [])}
    # (Not the same track again, nor another version of it.)
    same = (track.artist_rating_key, track.title_norm)

    def fresh(t: Track) -> bool:
        return t.rating_key not in skip and (t.artist_rating_key, t.title_norm) != same

    if dj in ("bridge", "stretch"):
        if next_key is None:
            if dj == "bridge":
                return []
            further = (await nearest(client, after))[FURTHER]
            found = await _tracks(db, us, user_id, further)
            pick = next((found[k][0] for k in further if k in found and fresh(found[k][0])), None)
            return [_song(pick)] if pick else []
        if dj == "bridge" and next_key in await nearest(client, after):
            return []  # (close enough: no bridge needed)
        path = await sonic_path(client, db, us, after, next_key)
        found = await _tracks(db, us, user_id, path)
        keys = [k for k in path if k in found and fresh(found[k][0])]
        if dj == "bridge":
            n = bridge_length(len(keys))
        else:
            n = min(STRETCH_MOST, max(1, len(keys) // 2))
        return [_song(found[k][0]) for k in evenly(keys, n)]

    if dj in ("gemini", "freeze"):
        near = await nearest(client, after)
        found = await _tracks(db, us, user_id, near)
        picks = [found[k][0] for k in near if k in found and fresh(found[k][0])]
        return [_song(t) for t in picks[: 1 if dj == "gemini" else FREEZE]]

    if dj == "groupie":
        if track.artist_rating_key is None:
            return []
        rows = await db.scalars(
            select(Track).where(
                _seen(us, user_id), Track.artist_rating_key == track.artist_rating_key
            )
        )
        pick = _pick([t for t in rows if fresh(t)], rng)
        return [_song(pick)] if pick else []

    # contempo: from the same era, preferably one that sounds like it, else any.
    if year is None:
        return []
    near = await nearest(client, after)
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
        return [_song(close[0])]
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
    pick = _pick([t for t in rows if fresh(t)], rng)
    return [_song(pick)] if pick else []
