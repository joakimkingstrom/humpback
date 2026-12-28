"""The DJs that play along with anything: as one of your tracks starts, theirs go in after it.

- the bridge (The Roadie): a few tracks from the sonic path between two of yours that are far
  apart, more the further apart they are;
- stretch (The Stagehand): one track from the middle of that path;
- freeze (The Residency): one track that sounds like the one playing;
- contempo (The Revival Night): one from the same few years, leaning to what sounds alike;
- twofer (The Encore): another track by the same artist;
- groupie (The Groupie): one by an artist in the artist's wider circle: artists who sound
  like them, the band's members, and the members' other bands;
- friends (The Plus One): one of a friend's tracks (from a library a paired server shares),
  what sounds alike first, else by the same artist or their circle.

Of a song the library has more than once, never the copy on a compilation while there's one on
the artist's own release (humpback.library.copies).

The tracks come from the sonic analysis (nearest and the sonic path: ours, humpback.player.
own_ears) and the library, only those
the person can see; spread out (humpback.player.variety): what was heard lately less likely,
artists already in the queue less likely, and none by the artists of the last tracks heard
while there are others to pick (but the Encore's, by the same artist by its nature).
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Text, and_, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import my_library
from humpback.api.schemas import GuestDj, RadioSong
from humpback.db.models import (
    Album,
    Artist,
    BandMembers,
    LibraryConnection,
    SonicNeighbour,
    Track,
    UserItemState,
)
from humpback.federation import shared
from humpback.library.copies import lesser_copies
from humpback.library.queries import long_enough
from humpback.player import dj_log, no_sound
from humpback.player.own_ears import OwnEars
from humpback.player.variety import (
    along,
    artist_gap,
    closest,
    draw,
    heard_last,
    heard_lately,
    popularity_weight,
    spaced,
)
from humpback.plex.server import AnyClient
from humpback.sync.parse import normalise_artist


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


async def nearest(key: int, own: OwnEars | None, count: int | None = None) -> list[int]:
    """The tracks that sound most like one, closest first, by our own analysis; none when
    the track hasn't been analysed."""
    if own is None:
        return []
    return await own.nearest(key) if count is None else await own.nearest(key, count)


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


def _artist(t: Track) -> str:
    """A track's artist, as one (as `_who`)."""
    return t.artist_key or str(t.artist_item_key)


async def recent_artists(
    db: AsyncSession, conn: LibraryConnection, user_id: int, played: Sequence[int]
) -> list[str]:
    """The artists of the last tracks heard (as many as the library's artists call for,
    humpback.player.variety.artist_gap), the latest first: the queue's up to the one playing
    (`played`, in the queue's order), then the person's last day's."""
    artists = await db.scalar(
        select(func.count(func.distinct(Track.artist_item_key))).where(
            Track.library_id == conn.library_id, Track.section_key.in_(conn.music_section_keys)
        )
    )
    gap = artist_gap(artists or 0)
    if gap <= 0:
        return []
    keys = list(dict.fromkeys(reversed(played)))[:gap]
    if len(keys) < gap:
        keys += [k for k in await heard_last(db, conn, user_id, gap) if k not in keys]
    keys = keys[:gap]
    rows = await db.execute(
        select(Track.item_key, Track.artist_key, Track.artist_item_key).where(
            Track.library_id == conn.library_id, Track.item_key.in_(keys)
        )
    )
    who = {key: a or str(i) for key, a, i in rows.all()}
    return [who[k] for k in keys if k in who]


def _song(t: Track) -> RadioSong:
    return RadioSong(item_key=t.item_key, title=t.title, artist=t.original_title, bridge=True)


@dataclass
class DjAnswer:
    """The DJ's tracks; `close`: the bridge had none to add because the two already sound
    close enough (not because it found nothing)."""

    songs: list[RadioSong] = field(default_factory=list)
    close: bool = False


@dataclass(frozen=True)
class Rules:
    """What the radio a DJ plays along with goes by (humpback.player.radio.rules_for_djs)."""

    leaves_out: Callable[[Track], bool]
    # How well a track suits its dials, 0 to 1 (by its key); None: none is turned.
    lean: Callable[[int], float] | None = None
    popular: bool = False  # the popularity dial is one of them


NAMES = {
    "bridge": "The Roadie",
    "stretch": "The Stagehand",
    "freeze": "The Residency",
    "contempo": "The Revival Night",
    "twofer": "The Encore",
    "groupie": "The Groupie",
    "friends": "The Plus One",
}

# How likely a track by an artist already in the queue is, against another artist's.
SAME_ARTIST = 0.3
# The Revival Night: the year of the one playing's album, give or take this many.
YEARS = 2
# How many tracks of a kind are drawn from, at most (taken at random).
SAMPLE = 200
# How many of the nearest the Plus One looks through for a friend's track.
FRIENDS_NEAREST = 200
# How many of the nearest a DJ looks through on a radio with its dials turned.
LEANING_NEAREST = 120
# The artists who sound most like one, as many as the Groupie takes.
NEIGHBOURS = 10


def _who() -> Any:
    """A track's artist, as one (a compilation's track by its own artist, not "Various")."""
    return func.coalesce(Track.artist_key, cast(Track.artist_item_key, Text))


async def _sample(
    db: AsyncSession, conn: LibraryConnection, user_id: int, *where: Any, years: bool = False
) -> list[Track]:
    """Up to SAMPLE of the tracks the person can see that match, none of them short, taken
    at random. `years`: the album is joined, for a `where` on its year."""
    query = select(Track).where(_seen(conn, user_id), long_enough(), *where)
    if years:
        query = query.join(
            Album,
            and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
        )
    found = list(await db.scalars(query.order_by(func.random()).limit(SAMPLE)))
    slow = await shared.slow_tracks(db, conn.library_id)
    slow = slow | await lesser_copies(db, conn, user_id, [t.item_key for t in found])
    return [t for t in found if t.item_key not in slow]


async def wider_circle(db: AsyncSession, library_id: int, artist_key: int | None) -> set[int]:
    """The artist's wider circle, as the library's artists: those who sound most like them
    (our own analysis), the band's members, the bands they're in, and those members' other
    bands (as MusicBrainz lists them). Not the artist."""
    if artist_key is None:
        return set()
    circle = set(
        await db.scalars(
            select(SonicNeighbour.neighbour_item_key)
            .where(
                SonicNeighbour.library_id == library_id,
                SonicNeighbour.artist_item_key == artist_key,
            )
            .order_by(SonicNeighbour.rank)
            .limit(NEIGHBOURS)
        )
    )
    artist = await db.get(Artist, (library_id, artist_key))
    if artist is not None and artist.mbid:
        band = await db.get(BandMembers, artist.mbid)
        members = band.members if band is not None else []
        people = {artist.mbid, *(m["mbid"] for m in members if m.get("mbid"))}
        # The bands any of them are in (the artist's own included), and the members by name.
        bands = set(
            await db.scalars(
                select(BandMembers.mbid).where(
                    or_(*(BandMembers.members.contains([{"mbid": m}]) for m in people))
                )
            )
        )
        names = [normalise_artist(m["name"]) for m in members if m.get("name")]
        circle |= set(
            await db.scalars(
                select(Artist.item_key).where(
                    Artist.library_id == library_id,
                    or_(Artist.mbid.in_(people | bands), Artist.name_key.in_(names)),
                )
            )
        )
    circle.discard(artist_key)
    return circle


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
    rules: Rules | None = None,
) -> DjAnswer:
    """The DJ's tracks to go right after `after` (one of yours that just started). `bridge`:
    the most and fewest the bridge puts in (the person's setting). `rules`: the radio's it
    plays along with, which it follows loosely. In dev mode, why: in the
    person's DJ log (humpback.player.dj_log)."""
    why: list[str] = []
    answer = await _guest_songs(
        db, client, conn, user_id, dj, after, next_key, avoid, rng, bridge, own, why, rules
    )
    if dj_log.on():
        names = await _names(db, conn.library_id, [after, *(s.item_key for s in answer.songs)])
        playing = names.get(after, "a track")
        picked = ", ".join(names.get(s.item_key, s.title) for s in answer.songs) or "nothing"
        reason = f" ({'; '.join(why)})" if why else ""
        dj_log.note(user_id, f"{NAMES.get(dj, dj)}, after {playing}: {picked}{reason}")
    return answer


async def _names(db: AsyncSession, library_id: int, keys: Sequence[int]) -> dict[int, str]:
    """Tracks as "Artist · Title", for the DJ log."""
    rows = await db.execute(
        select(Track.item_key, func.coalesce(Track.original_title, Artist.title), Track.title)
        .outerjoin(
            Artist,
            and_(Artist.library_id == Track.library_id, Artist.item_key == Track.artist_item_key),
        )
        .where(Track.library_id == library_id, Track.item_key.in_(list(keys)))
    )
    return {key: dj_log.named(artist, title) for key, artist, title in rows.all()}


async def _guest_songs(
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
    why: list[str] | None = None,
    rules: Rules | None = None,
) -> DjAnswer:
    """guest_songs, saying why in `why` as it goes."""
    why = why if why is not None else []
    rng = rng or random.Random()  # noqa: S311 - picking tracks, not secrets
    if not await no_sound.analysed(db, conn.library_id):
        why.append("no sound analysis")
        return DjAnswer([])  # (nothing to go by: humpback.player.no_sound)
    known = await _tracks(db, conn, user_id, [after])
    if after not in known:
        why.append("the track playing isn't one the person can see")
        return DjAnswer([])
    track, year = known[after]
    skip = {*avoid, after, *([next_key] if next_key else [])}
    # (Not the same track again, nor another version of it.)
    same = (_artist(track), track.title_norm)
    # Only from My library, and as far outside it as radios go, while that's what the person
    # sees: but the Encore's, by the artist who's playing anyway.
    keep = None if dj == "twofer" else await my_library.radio_artists(db, conn)

    def fresh(t: Track) -> bool:
        return (
            t.item_key not in skip
            and (_artist(t), t.title_norm) != same
            and (keep is None or t.artist_item_key in keep)
            and (rules is None or not rules.leaves_out(t))
        )

    leaning = rules.lean if rules is not None else None

    def suits(t: Track) -> float:
        """How well it goes with the radio's dials (1 when there's nothing to go by)."""
        return leaning(t.item_key) if leaning is not None else 1.0

    # Spread: what was heard lately, and artists in the queue around this one (or this one's),
    # less likely; a hit leaning rather than deciding (popular=True).
    lately = await heard_lately(db, conn, user_id)
    order = list(avoid)
    at = order.index(after) if after in order else len(order)
    queued = await _tracks(db, conn, user_id, order[max(0, at - 20) : at + 21])
    artists = {t.artist_item_key for t, _ in queued.values()} | {track.artist_item_key}

    def weight(t: Track) -> float:
        w = lately.get(t.item_key, 1.0) * suits(t)
        return w * SAME_ARTIST if t.artist_item_key in artists else w

    def known_well(t: Track) -> float:
        """For the artist's own: their better-known tracks more likely."""
        w = lately.get(t.item_key, 1.0) * suits(t)
        # (But as popular as the radio's dial asks for, when it's turned.)
        return w if rules is not None and rules.popular else w * popularity_weight(t.place)

    # None by the artists of the last tracks heard (the one playing's too), while there are
    # others: but the Encore's, by the same artist by its nature.
    recent = [] if dj == "twofer" else await recent_artists(db, conn, user_id, [*order[:at], after])
    left_out: list[int] = []

    def spread(items: Sequence[Track], strict: bool = False) -> list[Track]:
        """`strict`: none by any of them, even if that leaves none (there's more to look
        through after)."""
        kept, n = spaced(items, _artist, recent)
        if strict and n < len(recent):
            kept, n = [t for t in items if _artist(t) not in set(recent)], len(recent)
        if len(kept) < len(items):
            left_out.append(n)
        return kept

    near_now: list[int] = []

    async def alike(keep: Any = None, count: int | None = None) -> list[Track]:
        """The tracks that sound like the one playing (and `keep` says yes to), closest
        first. On a radio with its dials turned, one that doesn't suit them counts as that
        much further away: it still comes up when it's by far the closest."""
        if leaning is not None:
            count = max(count or 0, LEANING_NEAREST)
        near = await nearest(after, own, count)
        near_now[:] = near
        found = await _tracks(db, conn, user_id, near)
        lesser = await lesser_copies(db, conn, user_id, near)
        on = [
            found[k][0]
            for k in near
            if k in found
            and k not in lesser
            and fresh(found[k][0])
            and (keep is None or keep(*found[k]))
        ]
        if leaning is None:
            return on
        far = {t.item_key: (i + 1) / max(suits(t), 0.01) for i, t in enumerate(on)}
        return sorted(on, key=lambda t: far[t.item_key])

    def one(t: Track | None, how: str = "") -> DjAnswer:
        if left_out:
            how = f"{how}not by the artists of the last {left_out[-1]} heard, "
        if t is not None and t.item_key in near_now:
            why.append(f"{how}{dj_log.rank_in(t.item_key, near_now)} that sound alike")
        elif t is not None and how:
            why.append(how.rstrip(", "))
        elif t is None:
            why.append(f"{how}none to pick".strip())
        return DjAnswer([_song(t)] if t is not None else [])

    if dj == "freeze":
        return one(next(iter(closest(spread(await alike()), 1, weight, rng)), None))
    if dj == "contempo":
        if year is None:
            why.append("its album has no year")
            return DjAnswer([])

        def near_year(t: Track, y: int | None) -> bool:
            return y is not None and abs(y - year) <= YEARS

        if on := spread(await alike(near_year), strict=True):
            return one(next(iter(closest(on, 1, weight, rng)), None), f"from {year} ± {YEARS}, ")
        around = [Album.year.between(year - YEARS, year + YEARS)]
        if keep is not None:
            around.append(Track.artist_item_key.in_(keep))
        pool = await _sample(db, conn, user_id, *around, years=True)
        near_now.clear()
        return one(
            draw(spread([t for t in pool if fresh(t)]), weight, rng),
            f"from {year} ± {YEARS}, none of them sounding alike: drawn from {len(pool)}, ",
        )
    if dj == "twofer":
        mine = track.artist_key or str(track.artist_item_key)
        pool = await _sample(db, conn, user_id, _who() == mine)
        return one(
            draw([t for t in pool if fresh(t)], known_well, rng),
            f"by the same artist, drawn from {len(pool)}, the better known likelier, ",
        )
    if dj == "groupie":
        circle = await wider_circle(db, conn.library_id, track.artist_item_key)
        if keep is not None:
            circle &= keep
        if not circle:
            why.append("the artist has no wider circle here")
            return DjAnswer([])
        if on := spread(await alike(lambda t, _: t.artist_item_key in circle), strict=True):
            return one(
                next(iter(closest(on, 1, weight, rng)), None),
                f"by one of {len(circle)} artists in the circle, ",
            )
        pool = await _sample(db, conn, user_id, Track.artist_item_key.in_(circle))
        near_now.clear()
        return one(
            draw(spread([t for t in pool if fresh(t)]), known_well, rng),
            f"by one of {len(circle)} artists in the circle, none sounding alike: "
            f"drawn from {len(pool)}, ",
        )
    if dj == "friends":
        if shared.SECTION not in conn.music_section_keys:
            why.append("no friend's library is shown")
            return DjAnswer([])  # (no friend's library is shown)

        def theirs(t: Track, _: int | None) -> bool:
            return t.section_key == shared.SECTION

        if on := spread(await alike(theirs, FRIENDS_NEAREST), strict=True):
            return one(next(iter(closest(on, 1, weight, rng)), None), "a friend's, ")
        circle = await wider_circle(db, conn.library_id, track.artist_item_key)
        mine = track.artist_key or str(track.artist_item_key)
        pool = await _sample(
            db,
            conn,
            user_id,
            Track.section_key == shared.SECTION,
            or_(_who() == mine, Track.artist_item_key.in_(circle)),
        )
        near_now.clear()
        return one(
            draw(spread([t for t in pool if fresh(t)]), known_well, rng),
            f"a friend's by the artist or their circle, none sounding alike: "
            f"drawn from {len(pool)}, ",
        )

    # The bridge and the Stagehand: on the way to the next of yours.
    if next_key is None:
        why.append("nothing of yours next to lead to")
        return DjAnswer([])
    near = await nearest(after, own)
    if next_key in near:
        why.append(
            f"the next of yours is {dj_log.rank_in(next_key, near)} that sound alike: "
            "no bridge needed"
        )
        return DjAnswer(close=True)  # (close enough: no bridge needed)
    path = await sonic_path(after, next_key, own)
    found = await _tracks(db, conn, user_id, [*path, next_key])
    if recent and next_key in found:  # (nor by the artist it leads to)
        recent = [_artist(found[next_key][0]), *recent]
    lesser = await lesser_copies(db, conn, user_id, path)
    on = [found[k][0] for k in path if k in found and k not in lesser and fresh(found[k][0])]
    if dj == "stretch":
        # One from the middle of the way (its middle third; all of a short one).
        third = len(on) // 3
        return one(
            draw(spread(on[third : len(on) - third]), weight, rng),
            f"from the middle third of a sonic path of {len(path)} ({len(on)} to choose from), ",
        )
    n = bridge_length(len(on), *bridge)
    why.append(
        f"a sonic path of {len(path)} to the next of yours ({len(on)} to choose from): "
        f"{n} for that far apart, with the setting {bridge[0]} to {bridge[1]}"
    )
    if on and n == 0:
        return DjAnswer(close=True)  # (close enough, by the person's range)
    on = spread(on)
    if left_out:
        why.append(f"not by the artists of the last {left_out[-1]} heard ({len(on)} left)")
    return DjAnswer([_song(t) for t in along(on, n, weight, rng)])
