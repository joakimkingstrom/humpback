"""Humpback's own radio: the engine behind the stations (Play → Radios).

A station plays from a source (the whole library, the songs you've forgotten, a playlist, or an
artist, an album or a song and on from there), leaves out what it's told to, leans the way its
dials say (the playlist builder's dials, the same weights), and has a DJ:

- none: each song is drawn mostly from those that sound like the one before (our own sonic
  analysis: humpback.player.own_ears), now and then from anywhere in the
  source, so it flows but still moves;
- the bridge: as that, and when the next song is far from the one before, a few songs from
  the sonic path between them lead the way (1-2 when they're fairly close, up to 5 when
  far apart);
- the energy arc: the energy dial follows an arc instead, building up for half an hour, then
  winding down for a quarter of one, and round again.

An instrument radio ("Hammond radio") plays only the source's tracks our own analysis hears
the instrument in (humpback.sonic_instruments), at least as much as its "how much" dial
says, tracks with more of it likelier. And any station can leave out the tracks something is
heard in ("Talking" for skits and introductions, "Live audience" for live recordings).

Whatever the DJ, a pick whose key fits the last track's, or whose tempo is about the same,
is likelier (humpback.player.mixing: from our own analysis, for the tracks that have it).

What's picked is spread out (humpback.player.variety): what was heard lately is less
likely, and of the tracks that sound like one, any of the closest few, not always the closest.

Nothing is kept on the server: the client sends the station and what it has played, and asks
for the next few songs (its dials can change at any time, and the next picks follow them).
"""

from __future__ import annotations

import math
import random
import time
from operator import itemgetter
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders, my_library, sonic_instruments
from humpback.api.schemas import RadioSong, StationSource, StationSpec
from humpback.db import get_sessionmaker
from humpback.db.models import LibraryConnection, Playlist
from humpback.federation import shared
from humpback.library.queries import is_short
from humpback.player import dj_log, no_sound
from humpback.player.guest_dj import (
    Rules,
    bridge_length,
    nearest,
    sonic_path,
)
from humpback.player.mixing import Mix, follows, mixes
from humpback.player.own_ears import OwnEars
from humpback.player.variety import along, artist_gap, heard_lately, spaced
from humpback.playlists.builder import (
    LEAN,
    Song,
    add_sound,
    keeping,
    matching_songs,
    suiting,
    that_can_say,
    weights,
)
from humpback.playlists.definition import Definition, Dials
from humpback.playlists.hits import add_places
from humpback.plex.server import AnyClient

NEAR = 0.8  # how often the next song is one that sounds like the last (when there are some)
# How much of what a station plays is rated, at least, where there's enough to choose from:
# about one in six or seven. Those the person likes are made likelier until it is (never more
# than MOST_RAISED times, so the few there are don't come back all the time).
RATED = 0.15
MOST_RAISED = 5.0
# Ratings can come in clumps (whole albums, a favourite artist's), so among many tracks there
# are none: when fewer than that of the last LOOK_BACK were rated, it aims higher, up to MOST_RATED.
LOOK_BACK = 20
MOST_RATED = 0.4
# How many of the tracks that sound most like the last there are to choose from, and how far
# it looks among them for a few the person likes, when the nearest hold fewer than that.
CLOSE = 40
WIDER = 120
FEW_LIKED = 3
# With a dial turned, the same for tracks that suit it, and further: what sounds alike is about
# as heavy, so few of the nearest are heavier (nor is one in ten of them a hit). When hardly any
# suit even so, it looks in the whole radio more often.
WIDER_FOR_DIALS = 300
FEW_SUITING = 8
ENOUGH_SUITING = 3
# How much of the dials' lean a DJ goes by (its power: 0 none, 1 all of it): it follows the
# radio it plays along with, but may stray for a track that's just right.
LOOSELY = 0.5
WITHOUT_IT = 0.3  # how likely a DJ's track is without the radio's instrument, against one with
# An artist doesn't come back within this many songs, when there's a choice: more in a library
# with many artists (humpback.player.variety.artist_gap).
ARTIST_GAP = 5
POOL_TTL = 600.0  # seconds a source's songs are kept (the library doesn't change that fast)
# How long an older one is still used, so a station starts at once: it's made again
# meanwhile, after the response (warm). Older than this, a station waits for it.
POOL_STALE = 3600.0
SONG_S = 240  # a song's length, roughly, for the energy arc
ARC_UP_S = 30 * 60
ARC_DOWN_S = 15 * 60

_pools: dict[tuple[Any, ...], tuple[float, list[Song], dict[int, Mix]]] = {}
_warming: set[tuple[Any, ...]] = set()
_instruments: dict[tuple[int, str], tuple[float, dict[int, float]]] = {}


def arc_energy(elapsed_s: float) -> int:
    """The energy dial on the arc: from calmer (-1) up to loud (2) over half an hour, then
    back down over a quarter of one, and again."""
    t = elapsed_s % (ARC_UP_S + ARC_DOWN_S)
    level = -1 + 3 * t / ARC_UP_S if t < ARC_UP_S else 2 - 3 * (t - ARC_UP_S) / ARC_DOWN_S
    return max(-2, min(2, round(level)))


async def _pool(
    db: AsyncSession, conn: LibraryConnection, user_id: int, spec: StationSpec
) -> tuple[list[Song], dict[int, Mix]]:
    """The source's songs (with their energy), and the key and tempo of those that have been
    analysed, kept a few minutes."""
    src = spec.source
    whole = src.kind in ("library", "artist", "album", "song")
    key = (user_id, conn.id, "library" if whole else src.kind, None if whole else src.ref)
    hit = _pools.get(key)
    if hit and time.monotonic() - hit[0] < (POOL_STALE if whole else POOL_TTL):
        return hit[1], hit[2]
    if whole:
        d = Definition(whole_library=True)
    elif src.kind == "rediscover":
        d = Definition(forgotten=True)
    elif src.kind == "unheard":
        d = Definition(long_unheard=True)
    else:
        playlist = await db.scalar(
            select(Playlist).where(Playlist.id == src.ref, Playlist.connection_id == conn.id)
        )
        if playlist is None:
            return [], {}
        d = Definition.model_validate(playlist.definition)
    return await _make(db, key, user_id, conn.library_id, conn.music_section_keys, d)


async def _make(
    db: AsyncSession,
    key: tuple[Any, ...],
    user_id: int,
    library_id: int,
    sections: list[str],
    d: Definition,
) -> tuple[list[Song], dict[int, Mix]]:
    songs = await matching_songs(
        db, user_id=user_id, library_id=library_id, sections=sections, d=d, short=True
    )
    await add_sound(db, library_id, songs, own=True)
    await add_places(db, user_id, library_id, songs)
    found = await mixes(db, library_id, [s.item_key for s in songs])
    _pools.pop(key, None)  # (to the end: the newest go last)
    _pools[key] = (time.monotonic(), songs, found)
    if len(_pools) > 64:  # (an old one goes)
        _pools.pop(next(iter(_pools)))
    return songs, found


async def warm(user_id: int, connection_id: int, library_id: int, sections: list[str]) -> None:
    """Make the whole library's songs ready for a station (Play opening, a station playing),
    when they're missing or getting old: run after the response, with a session of its own,
    so a station that starts next doesn't wait for them."""
    key = (user_id, connection_id, "library", None)
    hit = _pools.get(key)
    if (hit and time.monotonic() - hit[0] < POOL_TTL) or key in _warming:
        return
    _warming.add(key)
    try:
        async with get_sessionmaker()() as db:
            await _make(db, key, user_id, library_id, sections, Definition(whole_library=True))
    finally:
        _warming.discard(key)


async def _having(db: AsyncSession, library_id: int, name: str) -> dict[int, float]:
    """The tracks an instrument is heard in at all, and how much, kept a few minutes."""
    hit = _instruments.get((library_id, name))
    if hit and time.monotonic() - hit[0] < POOL_TTL:
        return hit[1]
    found = await sonic_instruments.having(db, library_id, name, 0)
    _instruments[(library_id, name)] = (time.monotonic(), found)
    if len(_instruments) > 64:
        _instruments.pop(next(iter(_instruments)))
    return found


async def _left_out(
    db: AsyncSession, conn: LibraryConnection, spec: StationSpec
) -> tuple[set[int], set[int], set[int]]:
    """Artists left out, the albums and artists carrying a left-out genre, style or mood, and
    the tracks only in a left-out music folder."""
    artists = {x.key for x in spec.left_out if x.kind == "artist"}
    tags = [x.key for x in spec.left_out if x.kind not in ("artist", "folder")]
    folders = [x.key for x in spec.left_out if x.kind == "folder"]
    away = await music_folders.tracks_only_in(db, conn.library_id, folders)
    tagged: set[int] = set()
    if tags:
        rows = await db.execute(
            text(
                "SELECT item_key FROM item_tags WHERE library_id = :server AND tag_id = ANY(:tags)"
            ),
            {"server": conn.library_id, "tags": tags},
        )
        tagged = {int(r[0]) for r in rows.all()}
    return artists, tagged, away


def _liked(s: Song) -> bool:
    """Rated, and over the middle as the person rates."""
    return s.liking is not None and s.liking > 0


def rated_share(played: list[Song]) -> float:
    """How much of the next picks should be rated, by how many of the last ones were."""
    last = played[-LOOK_BACK:]
    if not last:
        return RATED
    behind = RATED * len(last) - sum(s.rating is not None for s in last)
    # (Made up for over the next few, not all at once.)
    return max(RATED, min(MOST_RATED, RATED + behind / 10))


def raise_liked(songs: list[Song], lean: list[float], share: float = RATED) -> list[float]:
    """How likely each is, with those the person likes made likelier when rated tracks come up
    less often than `share`. The rest keep their places among each other, as do the liked."""
    liked = sum(w for w, s in zip(lean, songs, strict=True) if _liked(s))
    rated = sum(w for w, s in zip(lean, songs, strict=True) if s.rating is not None)
    unrated = sum(lean) - rated
    if not liked or rated >= share * (rated + unrated):
        return lean
    wanted = share / (1 - share) * unrated - (rated - liked)
    raised = min(MOST_RAISED, wanted / liked)
    return [w * raised if _liked(s) else w for w, s in zip(lean, songs, strict=True)]


def _choose(
    songs: list[Song],
    dials: Dials,
    rng: random.Random,
    lately: dict[int, float] | None = None,
    after: Mix | None = None,
    mix: dict[int, Mix] | None = None,
    own: dict[str, int] | None = None,
    share: float = RATED,
) -> Song | None:
    """One of them, as the dials lean (`own`: the server's own that are turned, by slug),
    what was heard lately less likely, what follows `after` well by key and tempo likelier,
    and `share` of them rated, if it can be."""
    if not songs:
        return None
    lean = weights(songs, dials, own)
    if after is not None and mix:
        lean = [w * follows(after, mix.get(s.item_key)) for w, s in zip(lean, songs, strict=True)]
    if lately:
        lean = [w * lately.get(s.item_key, 1.0) for w, s in zip(lean, songs, strict=True)]
    if dials.rating >= 0:  # (turned to the lower rated: that's what's asked for)
        lean = raise_liked(songs, lean, share)
    return rng.choices(songs, weights=lean, k=1)[0]


async def next_songs(
    db: AsyncSession,
    client: AnyClient,
    conn: LibraryConnection,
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
    why: list[str] = []  # (in dev mode, each pick's reason: humpback.player.dj_log)
    if not await no_sound.analysed(db, conn.library_id):
        spec = no_sound.without_sound(spec)
        why.append("Radio: no sound analysis, so no DJ and no sound dials")
    songs, mix = await _pool(db, conn, user_id, spec)
    more: dict[int, float] = {}
    if spec.instrument:
        has = await _having(db, conn.library_id, spec.instrument.name)
        least = sonic_instruments.MUCH[spec.instrument.much]
        songs = [s for s in songs if has.get(s.item_key, 0.0) >= least]
        # More of the instrument, likelier: twice as likely all through as with a touch.
        more = {s.item_key: 1.0 + has[s.item_key] for s in songs}
    for out_of in spec.without:
        has = await _having(db, conn.library_id, out_of.name)
        most = sonic_instruments.MUCH[out_of.much]
        songs = [s for s in songs if has.get(s.item_key, 0.0) < most]
    artists_out, tagged, away = await _left_out(db, conn, spec)
    # (A friend's track only a slow server has could stall the station: left out.)
    slow = await shared.slow_tracks(db, conn.library_id)
    allowed = [
        s
        for s in songs
        if s.item_key not in slow
        and s.item_key not in away
        and s.artist_key not in artists_out
        and s.artist_key not in tagged
        and (s.album_key is None or s.album_key not in tagged)
    ]
    # (Nor skits and the like, unless it starts from one, or a playlist has nothing else.)
    asked = spec.source.ref if spec.source.kind == "song" else None
    long = [s for s in allowed if not is_short(s.duration_ms) or s.item_key == asked]
    if long or spec.source.kind != "playlist":
        allowed = long
    # My library, and as far outside it as the person lets radios go: but a playlist is
    # played as it is, and whoever the station starts from is asked for.
    if spec.source.kind != "playlist":
        keep = await my_library.radio_artists(db, conn)
        if keep is not None:
            keep |= _asked_for(spec, allowed)
            allowed = [s for s in allowed if s.artist_key in keep]
    by_key = {s.item_key: s for s in allowed}
    if dj_log.on() and len(allowed) < len(songs):
        why.append(
            f"Radio: {len(allowed)} of {len(songs)} tracks to choose from, after what's left out"
        )
    played = list(history)
    taken = set(played)
    gap = max(ARTIST_GAP, artist_gap(len({s.artist_key for s in allowed})))
    # Versions of a song played count as played (by artist and title).
    seen_titles = {(by_key[k].artist_key, by_key[k].title.lower()) for k in played if k in by_key}
    out: list[RadioSong] = []

    def fresh(s: Song, recent: set[int | None]) -> bool:
        return (
            s.item_key not in taken
            and (s.artist_key, s.title.lower()) not in seen_titles
            and s.artist_key not in recent
        )

    def take(s: Song, bridge: bool = False) -> None:
        played.append(s.item_key)
        taken.add(s.item_key)
        seen_titles.add((s.artist_key, s.title.lower()))
        out.append(RadioSong(item_key=s.item_key, title=s.title, artist=s.artist, bridge=bridge))

    lately = await heard_lately(db, conn, user_id)
    if more:  # (the two leans travel together: each is how likely a track is, of its own)
        lately = {key: lean * lately.get(key, 1.0) for key, lean in more.items()}

    def heard(s: Song) -> float:
        return lately.get(s.item_key, 1.0)

    def extra(s: Song | None) -> bool:
        if s is not None and fresh(s, set()):
            take(s, bridge=True)
            return True
        return False

    base, turned = that_can_say(allowed, spec.dials, spec.own_dials)
    arc = any(s.energy is not None for s in allowed)
    kept: dict[tuple[int, int], set[int]] = {}

    def of_the_type(dials: Dials) -> set[int]:
        """The tracks the dials for the type of music let play (worked out once a turn: the
        energy arc turns its own), of those not played yet."""
        turn = (dials.energy, dials.heavy)
        if turn not in kept:
            left = [s for s in allowed if fresh(s, set())]
            kept[turn] = {s.item_key for s in keeping(left, dials, turned)}
        return kept[turn]

    picks = 0
    while picks < count:
        dials = base
        lean = ""
        if spec.dj == "arc" and arc:
            at = elapsed_s + len(out) * SONG_S
            dials = dials.model_copy(update={"energy": arc_energy(at)})
            lean = f", the energy arc at {arc_energy(at)} ({at // 60} minutes in)"
        latest = [by_key[k].artist_key for k in reversed(played[-gap:]) if k in by_key]
        recent = set(latest)
        prev = played[-1] if played else None
        last = mix.get(prev) if prev is not None else None
        share = rated_share([by_key[k] for k in played if k in by_key])
        strict = of_the_type(dials)
        pick: Song | None = None
        near_keys: list[int] = []
        how = ""
        if prev is None:
            seeds = [s for s in _seeds(spec, allowed) if fresh(s, set())]
            # (What it starts from is asked for, even when none of it is of the type.)
            seeds = [s for s in seeds if s.item_key in strict] or seeds
            pick = _choose(seeds, dials, rng, lately, own=turned, share=share)
            how = f"to start, from {len(seeds)} seeds"
        else:
            leans = bool(turned) or dials.model_copy(update={"rating": 0}).any()
            wide = await nearest(prev, own, WIDER_FOR_DIALS if leans else WIDER)
            open_to = [k in strict and fresh(by_key[k], recent) for k in wide]
            near_keys = [k for k, ok in zip(wide[:CLOSE], open_to, strict=False) if ok]
            further = [k for k, ok in zip(wide[CLOSE:], open_to[CLOSE:], strict=True) if ok]
            # (And from a little further out: a few that suit the dials, and a few the person
            # likes.)
            close_by = NEAR
            if leans:
                have = sum(suiting([by_key[k] for k in near_keys], dials, turned))
                fits = suiting([by_key[k] for k in further], dials, turned)
                found = [k for k, ok in zip(further, fits, strict=True) if ok]
                found = found[: max(0, FEW_SUITING - have)]
                near_keys += found
                close_by *= min(1.0, (have + len(found)) / ENOUGH_SUITING)
            if dials.rating >= 0:
                have = sum(_liked(by_key[k]) for k in near_keys)
                likes = [k for k in further if _liked(by_key[k]) and k not in near_keys]
                near_keys += likes[: max(0, FEW_LIKED - have)]
            near = [by_key[k] for k in near_keys]
            if near and rng.random() < close_by:
                pick = _choose(near, dials, rng, lately, last, mix, own=turned, share=share)
                if pick is not None:
                    how = (
                        f"{dj_log.rank_in(pick.item_key, near_keys)} that sound like the last "
                        f"({len(near)} of them to choose from)"
                    )
        if pick is None and spec.source.refs:  # (back to the chosen artists)
            pool = [s for s in _seeds(spec, allowed) if s.item_key in strict and fresh(s, recent)]
            pick = _choose(pool, dials, rng, lately, last, mix, own=turned, share=share)
            how = how or f"back to the chosen artists, {len(pool)} tracks"
        if pick is None:
            typed = [s for s in allowed if s.item_key in strict]
            pool = (
                [s for s in typed if fresh(s, recent)]
                or [s for s in typed if fresh(s, set())]
                or [s for s in allowed if fresh(s, set())]
            )
            pick = _choose(pool, dials, rng, lately, last, mix, own=turned, share=share)
            how = how or f"from the whole radio, {len(pool)} tracks"
        if pick is None:
            why.append("Radio: nothing left to play")
            break  # (nothing left to play)
        far = pick.item_key not in near_keys
        if prev is not None and spec.dj == "bridge" and far:
            path = await sonic_path(prev, pick.item_key, own)
            on = [by_key[k] for k in path if k in by_key]
            n = bridge_length(len(on), *bridge)
            # (Nor by the artist it leads to, nor those just played, while there are others.)
            on, _ = spaced(on, lambda s: s.artist_key, [pick.artist_key, *latest])
            lean_on = weights(on, dials.model_copy(update={"rating": 0}), turned)
            choices = [(s, heard(s) * w**LOOSELY) for s, w in zip(on, lean_on, strict=True)]
            bridged = [s for s, _ in along(choices, n, itemgetter(1), rng)]
            for song in bridged:
                extra(song)
            if dj_log.on():
                lead = ", ".join(dj_log.named(b.artist, b.title) for b in bridged) or "none"
                why.append(
                    f"The Roadie, before {dj_log.named(pick.artist, pick.title)}: {lead} "
                    f"(a sonic path of {len(path)}, {len(on)} on the radio; "
                    f"the setting {bridge[0]} to {bridge[1]})"
                )
        if dj_log.on():
            why.append(f"Radio: {dj_log.named(pick.artist, pick.title)} ({how}{lean})")
        take(pick)
        picks += 1
    for line in why:
        dj_log.note(user_id, line)
    return out


async def rules_for_djs(
    db: AsyncSession, conn: LibraryConnection, user_id: int, spec: StationSpec
) -> Rules:
    """What a DJ that plays along with a station goes by: what's left out stays out, and it
    leans the way the dials are turned (and to the instrument), loosely."""
    artists, tagged, away = await _left_out(db, conn, spec)
    out = set(away)
    for out_of in spec.without:
        has = await _having(db, conn.library_id, out_of.name)
        too_much = sonic_instruments.MUCH[out_of.much]
        out |= {key for key, much in has.items() if much >= too_much}
    by_key: dict[int, Song] = {}
    dials, turned = spec.dials, spec.own_dials
    if any(turned.values()) or dials.any():
        # (Any of the library's: a DJ isn't kept to the radio's playlist.)
        whole = spec.model_copy(update={"source": StationSource(kind="library")})
        songs, _ = await _pool(db, conn, user_id, whole)
        dials, turned = that_can_say(songs, dials, turned)
        if turned or dials.any():
            by_key = {s.item_key: s for s in songs}
    having: set[int] | None = None
    if spec.instrument:
        has = await _having(db, conn.library_id, spec.instrument.name)
        least = sonic_instruments.MUCH[spec.instrument.much]
        having = {key for key, much in has.items() if much >= least}
    # (A favourite with the rating dial turned, or a well-known artist's hit, is over 1.)
    most = math.exp(LEAN * abs(dials.rating))

    # (One that isn't among them, such as another version of one that is.)
    unknown = Song(
        item_key=0,
        title="",
        artist_key=None,
        artist=None,
        album=None,
        thumb=None,
        duration_ms=None,
        popularity=0,
        rating=None,
        liking=0.0,
    )

    def leaning(key: int) -> float:
        w = 1.0 if having is None or key in having else WITHOUT_IT
        if by_key:
            song = by_key.get(key, unknown)
            w *= min(1.0, weights([song], dials, turned)[0] / most) ** LOOSELY
        return w

    return Rules(
        leaves_out=lambda t: (
            t.item_key in out
            or t.artist_item_key in artists
            or t.artist_item_key in tagged
            or t.album_item_key in tagged
        ),
        lean=leaning if by_key or having is not None else None,
        popular=bool(dials.popularity),
    )


def _asked_for(spec: StationSpec, songs: list[Song]) -> set[int]:
    """The artists a station is started from: itself, or its album's or song's."""
    src = spec.source
    if src.kind == "artist":
        return {key for key in (src.ref, *src.refs) if key is not None}
    if src.kind == "album":
        return {s.artist_key for s in songs if s.album_key == src.ref and s.artist_key}
    if src.kind == "song":
        return {s.artist_key for s in songs if s.item_key == src.ref and s.artist_key}
    return set()


def _seeds(spec: StationSpec, allowed: list[Song]) -> list[Song]:
    """Where it starts: the artist's, album's or song's songs (or the chosen artists'), else
    the whole source."""
    ref = spec.source.ref
    if spec.source.kind == "artist":
        chosen = {ref, *spec.source.refs}
        return [s for s in allowed if s.artist_key in chosen] or allowed
    if spec.source.kind == "album":
        return [s for s in allowed if s.album_key == ref] or allowed
    if spec.source.kind == "song":
        return [s for s in allowed if s.item_key == ref] or allowed
    return allowed
