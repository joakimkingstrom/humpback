"""Plekstender's own radio: the engine behind the stations (Play → Radios).

A station plays from a source (the whole library, the songs you've forgotten, a playlist, or an
artist, an album or a song and on from there), leaves out what it's told to, leans the way its
dials say (the playlist builder's dials, the same weights), and has a DJ:

- none: each song is drawn mostly from those that sound like the one before (Plex's sonic
  analysis), now and then from anywhere in the source, so it flows but still moves;
- the bridge: as that, and when the next song is far from the one before, a few songs from
  the sonic path between them lead the way (1-2 when they're fairly close, up to 5 when
  far apart);
- the energy arc: the energy dial follows an arc instead, building up for half an hour, then
  winding down for a quarter of one, and round again.

Nothing is kept on the server: the client sends the station and what it has played, and asks
for the next few songs (its dials can change at any time, and the next picks follow them).
"""

from __future__ import annotations

import random
import time
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.api.schemas import RadioSong, StationSpec
from plekstender.db.models import Playlist, Track, UserServer
from plekstender.playlists.builder import Song, add_energy, matching_songs, weights
from plekstender.playlists.definition import Definition, Dials
from plekstender.plex.server import PlexServerClient
from plekstender.plex.tv import PlexError

NEAR = 0.8  # how often the next song is one that sounds like the last (when there are some)
ARTIST_GAP = 3  # an artist doesn't come back within this many songs (when there's a choice)
POOL_TTL = 600.0  # seconds a source's songs are kept (the library doesn't change that fast)
SONG_S = 240  # a song's length, roughly, for the energy arc
ARC_UP_S = 30 * 60
ARC_DOWN_S = 15 * 60

_pools: dict[tuple[Any, ...], tuple[float, list[Song]]] = {}


def arc_energy(elapsed_s: float) -> int:
    """The energy dial on the arc: from calmer (-1) up to loud (2) over half an hour, then
    back down over a quarter of one, and again."""
    t = elapsed_s % (ARC_UP_S + ARC_DOWN_S)
    level = -1 + 3 * t / ARC_UP_S if t < ARC_UP_S else 2 - 3 * (t - ARC_UP_S) / ARC_DOWN_S
    return max(-2, min(2, round(level)))


def bridge_length(path: int) -> int:
    """How many songs lead the way, by how many songs the sonic path between two has."""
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


async def _pool(db: AsyncSession, us: UserServer, user_id: int, spec: StationSpec) -> list[Song]:
    """The source's songs (with their energy), kept a few minutes."""
    src = spec.source
    whole = src.kind in ("library", "artist", "album", "song")
    key = (user_id, us.id, "library" if whole else src.kind, None if whole else src.ref)
    hit = _pools.get(key)
    if hit and time.monotonic() - hit[0] < POOL_TTL:
        return hit[1]
    if whole:
        d = Definition(whole_library=True)
    elif src.kind == "rediscover":
        d = Definition(forgotten=True)
    else:
        playlist = await db.scalar(
            select(Playlist).where(Playlist.id == src.ref, Playlist.user_server_id == us.id)
        )
        if playlist is None:
            return []
        d = Definition.model_validate(playlist.definition)
    songs = await matching_songs(
        db, user_id=user_id, server_id=us.server_id, sections=us.music_section_keys, d=d
    )
    await add_energy(db, us.server_id, songs)
    _pools[key] = (time.monotonic(), songs)
    if len(_pools) > 64:  # (an old one goes)
        _pools.pop(next(iter(_pools)))
    return songs


async def _left_out(
    db: AsyncSession, us: UserServer, spec: StationSpec
) -> tuple[set[int], set[int]]:
    """Artists left out, and the albums and artists carrying a left-out genre, style or mood."""
    artists = {x.key for x in spec.left_out if x.kind == "artist"}
    tags = [x.key for x in spec.left_out if x.kind != "artist"]
    tagged: set[int] = set()
    if tags:
        rows = await db.execute(
            text(
                "SELECT rating_key FROM item_tags WHERE server_id = :server AND tag_id = ANY(:tags)"
            ),
            {"server": us.server_id, "tags": tags},
        )
        tagged = {int(r[0]) for r in rows.all()}
    return artists, tagged


def _choose(songs: list[Song], dials: Dials, rng: random.Random) -> Song | None:
    if not songs:
        return None
    return rng.choices(songs, weights=weights(songs, dials), k=1)[0]


async def next_songs(
    db: AsyncSession,
    client: PlexServerClient,
    us: UserServer,
    user_id: int,
    spec: StationSpec,
    history: list[int],
    count: int,
    elapsed_s: int = 0,
    rng: random.Random | None = None,
) -> list[RadioSong]:
    """The next `count` songs for the station (more when the DJ adds songs to lead the way)."""
    rng = rng or random.Random()  # noqa: S311 - picking songs, not secrets
    songs = await _pool(db, us, user_id, spec)
    artists_out, tagged = await _left_out(db, us, spec)
    allowed = [
        s
        for s in songs
        if s.artist_key not in artists_out
        and s.artist_key not in tagged
        and (s.album_key is None or s.album_key not in tagged)
    ]
    by_key = {s.rating_key: s for s in allowed}
    played = list(history)
    taken = set(played)
    # Versions of a song played count as played (by artist and title).
    seen_titles = {(by_key[k].artist_key, by_key[k].title.lower()) for k in played if k in by_key}
    out: list[RadioSong] = []

    def fresh(s: Song, recent: set[int | None]) -> bool:
        return (
            s.rating_key not in taken
            and (s.artist_key, s.title.lower()) not in seen_titles
            and s.artist_key not in recent
        )

    def take(s: Song, bridge: bool = False) -> None:
        played.append(s.rating_key)
        taken.add(s.rating_key)
        seen_titles.add((s.artist_key, s.title.lower()))
        out.append(
            RadioSong(rating_key=s.rating_key, title=s.title, artist=s.artist, bridge=bridge)
        )

    picks = 0
    while picks < count:
        dials = spec.dials
        if spec.dj == "arc":
            at = elapsed_s + len(out) * SONG_S
            dials = Dials(popularity=dials.popularity, rating=dials.rating, energy=arc_energy(at))
        recent = {by_key[k].artist_key for k in played[-ARTIST_GAP:] if k in by_key}
        prev = played[-1] if played else None
        pick: Song | None = None
        near_keys: list[int] = []
        if prev is None:
            pick = _choose([s for s in _seeds(spec, allowed) if fresh(s, set())], dials, rng)
        else:
            near_keys = await _near(client, prev)
            near = [by_key[k] for k in near_keys if k in by_key and fresh(by_key[k], recent)]
            if near and rng.random() < NEAR:
                pick = _choose(near, dials, rng)
        if pick is None:
            pool = [s for s in allowed if fresh(s, recent)] or [
                s for s in allowed if fresh(s, set())
            ]
            pick = _choose(pool, dials, rng)
        if pick is None:
            break  # (nothing left to play)
        if spec.dj == "bridge" and prev is not None and pick.rating_key not in near_keys:
            for key in await _bridge(client, us, db, prev, pick.rating_key):
                s = by_key.get(key)
                if s is not None and fresh(s, set()):
                    take(s, bridge=True)
        take(pick)
        picks += 1
    return out


def _seeds(spec: StationSpec, allowed: list[Song]) -> list[Song]:
    """Where it starts: the artist's, album's or song's songs, else the whole source."""
    ref = spec.source.ref
    if spec.source.kind == "artist":
        return [s for s in allowed if s.artist_key == ref] or allowed
    if spec.source.kind == "album":
        return [s for s in allowed if s.album_key == ref] or allowed
    if spec.source.kind == "song":
        return [s for s in allowed if s.rating_key == ref] or allowed
    return allowed


async def _near(client: PlexServerClient, key: int) -> list[int]:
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


async def _bridge(
    client: PlexServerClient, us: UserServer, db: AsyncSession, start: int, end: int
) -> list[int]:
    """The songs leading from one to the other: a few from Plex's sonic path between them."""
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
    return evenly(keys, bridge_length(len(keys)))
