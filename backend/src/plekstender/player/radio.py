"""Plekstender's own radio: the engine behind the stations (Play → Radios).

A station plays from a source (the whole library, the songs you've forgotten, a playlist, or an
artist, an album or a song and on from there), leaves out what it's told to, leans the way its
dials say (the playlist builder's dials, the same weights), and has a DJ:

- none: each song is drawn mostly from those that sound like the one before (Plex's sonic
  analysis, or our own: plekstender.player.own_ears), now and then from anywhere in the
  source, so it flows but still moves;
- the bridge: as that, and when the next song is far from the one before, a few songs from
  the sonic path between them lead the way (1-2 when they're fairly close, up to 5 when
  far apart);
- the energy arc: the energy dial follows an arc instead, building up for half an hour, then
  winding down for a quarter of one, and round again;
- or one of the Plex DJs (see plekstender.player.guest_dj): stretch (each pick from anywhere,
  a sonic path leading there), gemini (the closest-sounding track after each pick), freeze (two
  like each), contempo (one from the same era after each) or groupie (another by the same
  artist after each).

An instrument radio ("Hammond radio") plays only the source's tracks our own analysis hears
the instrument in (plekstender.sonic_instruments), at least as much as its "how much" dial
says, tracks with more of it likelier. And any station can leave out the tracks something is
heard in ("Talking" for skits and introductions, "Live audience" for live recordings).

Whatever the DJ, a pick whose key fits the last track's, or whose tempo is about the same,
is likelier (plekstender.player.mixing: from our own analysis, for the tracks that have it).

What's picked is spread out (plekstender.player.variety): what was heard lately is less
likely, and of the tracks that sound like one, any of the closest few, not always the closest.

Nothing is kept on the server: the client sends the station and what it has played, and asks
for the next few songs (its dials can change at any time, and the next picks follow them).
"""

from __future__ import annotations

import random
import time
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender import sonic_instruments
from plekstender.api.schemas import RadioSong, StationSpec
from plekstender.db.models import Album, Playlist, UserServer
from plekstender.player.guest_dj import (
    ERA,
    FREEZE,
    STRETCH_MOST,
    bridge_length,
    nearest,
    sonic_path,
)
from plekstender.player.mixing import Mix, follows, mixes
from plekstender.player.own_ears import OwnEars
from plekstender.player.variety import along, closest, heard_lately
from plekstender.playlists.builder import Song, add_sound, matching_songs, weights
from plekstender.playlists.definition import Definition, Dials
from plekstender.plex.server import PlexServerClient

NEAR = 0.8  # how often the next song is one that sounds like the last (when there are some)
ARTIST_GAP = 5  # an artist doesn't come back within this many songs (when there's a choice)
POOL_TTL = 600.0  # seconds a source's songs are kept (the library doesn't change that fast)
SONG_S = 240  # a song's length, roughly, for the energy arc
ARC_UP_S = 30 * 60
ARC_DOWN_S = 15 * 60

_pools: dict[tuple[Any, ...], tuple[float, list[Song], dict[int, Mix]]] = {}
_instruments: dict[tuple[int, str], tuple[float, dict[int, float]]] = {}


def arc_energy(elapsed_s: float) -> int:
    """The energy dial on the arc: from calmer (-1) up to loud (2) over half an hour, then
    back down over a quarter of one, and again."""
    t = elapsed_s % (ARC_UP_S + ARC_DOWN_S)
    level = -1 + 3 * t / ARC_UP_S if t < ARC_UP_S else 2 - 3 * (t - ARC_UP_S) / ARC_DOWN_S
    return max(-2, min(2, round(level)))


async def _pool(
    db: AsyncSession, us: UserServer, user_id: int, spec: StationSpec
) -> tuple[list[Song], dict[int, Mix]]:
    """The source's songs (with their energy), and the key and tempo of those that have been
    analysed, kept a few minutes."""
    src = spec.source
    whole = src.kind in ("library", "artist", "album", "song")
    key = (user_id, us.id, "library" if whole else src.kind, None if whole else src.ref)
    hit = _pools.get(key)
    if hit and time.monotonic() - hit[0] < POOL_TTL:
        return hit[1], hit[2]
    if whole:
        d = Definition(whole_library=True)
    elif src.kind == "rediscover":
        d = Definition(forgotten=True)
    elif src.kind == "unheard":
        d = Definition(long_unheard=True)
    else:
        playlist = await db.scalar(
            select(Playlist).where(Playlist.id == src.ref, Playlist.user_server_id == us.id)
        )
        if playlist is None:
            return [], {}
        d = Definition.model_validate(playlist.definition)
    songs = await matching_songs(
        db, user_id=user_id, server_id=us.server_id, sections=us.music_section_keys, d=d
    )
    await add_sound(db, us.server_id, songs, own=True)
    found = await mixes(db, us.server_id, [s.rating_key for s in songs])
    _pools[key] = (time.monotonic(), songs, found)
    if len(_pools) > 64:  # (an old one goes)
        _pools.pop(next(iter(_pools)))
    return songs, found


async def _having(db: AsyncSession, server_id: int, name: str) -> dict[int, float]:
    """The tracks an instrument is heard in at all, and how much, kept a few minutes."""
    hit = _instruments.get((server_id, name))
    if hit and time.monotonic() - hit[0] < POOL_TTL:
        return hit[1]
    found = await sonic_instruments.having(db, server_id, name, 0)
    _instruments[(server_id, name)] = (time.monotonic(), found)
    if len(_instruments) > 64:
        _instruments.pop(next(iter(_instruments)))
    return found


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


def _choose(
    songs: list[Song],
    dials: Dials,
    rng: random.Random,
    lately: dict[int, float] | None = None,
    after: Mix | None = None,
    mix: dict[int, Mix] | None = None,
    own: dict[str, int] | None = None,
) -> Song | None:
    """One of them, as the dials lean (`own`: the server's own that are turned, by slug),
    what was heard lately less likely, and what follows
    `after` well by key and tempo likelier."""
    if not songs:
        return None
    lean = weights(songs, dials, own)
    if after is not None and mix:
        lean = [w * follows(after, mix.get(s.rating_key)) for w, s in zip(lean, songs, strict=True)]
    if lately:
        lean = [w * lately.get(s.rating_key, 1.0) for w, s in zip(lean, songs, strict=True)]
    return rng.choices(songs, weights=lean, k=1)[0]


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
    bridge: tuple[int, int] = (0, 5),
    own: OwnEars | None = None,
) -> list[RadioSong]:
    """The next `count` songs for the station (more when the DJ adds songs to lead the way;
    `bridge`: the fewest and most the bridge puts in, the person's setting)."""
    rng = rng or random.Random()  # noqa: S311 - picking songs, not secrets
    songs, mix = await _pool(db, us, user_id, spec)
    more: dict[int, float] = {}
    if spec.instrument:
        has = await _having(db, us.server_id, spec.instrument.name)
        least = sonic_instruments.MUCH[spec.instrument.much]
        songs = [s for s in songs if has.get(s.rating_key, 0.0) >= least]
        # More of the instrument, likelier: twice as likely all through as with a touch.
        more = {s.rating_key: 1.0 + has[s.rating_key] for s in songs}
    for out_of in spec.without:
        has = await _having(db, us.server_id, out_of.name)
        most = sonic_instruments.MUCH[out_of.much]
        songs = [s for s in songs if has.get(s.rating_key, 0.0) < most]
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

    years = await _years(db, us, songs) if spec.dj == "contempo" else {}
    lately = await heard_lately(db, us, user_id)
    if more:  # (the two leans travel together: each is how likely a track is, of its own)
        lately = {key: lean * lately.get(key, 1.0) for key, lean in more.items()}

    def heard(s: Song) -> float:
        return lately.get(s.rating_key, 1.0)

    def extra(s: Song | None) -> bool:
        if s is not None and fresh(s, set()):
            take(s, bridge=True)
            return True
        return False

    turned = {slug: turn for slug, turn in spec.own_dials.items() if turn}
    picks = 0
    while picks < count:
        dials = spec.dials
        if spec.dj == "arc":
            at = elapsed_s + len(out) * SONG_S
            dials = dials.model_copy(update={"energy": arc_energy(at)})
        recent = {by_key[k].artist_key for k in played[-ARTIST_GAP:] if k in by_key}
        prev = played[-1] if played else None
        last = mix.get(prev) if prev is not None else None
        pick: Song | None = None
        near_keys: list[int] = []
        if prev is None:
            pick = _choose(
                [s for s in _seeds(spec, allowed) if fresh(s, set())],
                dials,
                rng,
                lately,
                own=turned,
            )
        elif spec.dj != "stretch":  # (a stretch goes anywhere: its path leads there)
            near_keys = await nearest(client, prev, own)
            near = [by_key[k] for k in near_keys if k in by_key and fresh(by_key[k], recent)]
            if near and rng.random() < NEAR:
                pick = _choose(near, dials, rng, lately, last, mix, own=turned)
        if pick is None:
            pool = [s for s in allowed if fresh(s, recent)] or [
                s for s in allowed if fresh(s, set())
            ]
            pick = _choose(pool, dials, rng, lately, last, mix, own=turned)
        if pick is None:
            break  # (nothing left to play)
        far = pick.rating_key not in near_keys
        if prev is not None and (spec.dj == "stretch" or (spec.dj == "bridge" and far)):
            path = await sonic_path(client, db, us, prev, pick.rating_key, own)
            on = [by_key[k] for k in path if k in by_key]
            n = (
                bridge_length(len(on), *bridge)
                if spec.dj == "bridge"
                else min(STRETCH_MOST, len(on))
            )
            for song in along(on, n, heard, rng):
                extra(song)
        take(pick)
        picks += 1
        # The Plex DJs that add after each pick.
        if spec.dj in ("gemini", "freeze"):
            near_pick = [
                by_key[k]
                for k in await nearest(client, pick.rating_key, own)
                if k in by_key and fresh(by_key[k], set())
            ]
            for song in closest(near_pick, 1 if spec.dj == "gemini" else FREEZE, heard, rng):
                extra(song)
        elif spec.dj == "groupie":
            same = [s for s in allowed if s.artist_key == pick.artist_key and fresh(s, set())]
            extra(_choose(same, dials, rng, lately, mix.get(pick.rating_key), mix, own=turned))
        elif spec.dj == "contempo" and years.get(pick.album_key) is not None:
            year = years[pick.album_key]
            era = [
                s
                for s in allowed
                if s.artist_key != pick.artist_key
                and abs((years.get(s.album_key) or -99) - year) <= ERA
                and fresh(s, set())
            ]
            extra(_choose(era, dials, rng, lately, mix.get(pick.rating_key), mix, own=turned))
    return out


async def _years(db: AsyncSession, us: UserServer, songs: list[Song]) -> dict[int | None, int]:
    """Each album's year (for contempo)."""
    keys = {s.album_key for s in songs if s.album_key is not None}
    if not keys:
        return {}
    rows = await db.execute(
        select(Album.rating_key, Album.year).where(
            Album.server_id == us.server_id, Album.rating_key.in_(keys), Album.year.is_not(None)
        )
    )
    return {key: year for key, year in rows.all() if year is not None}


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
