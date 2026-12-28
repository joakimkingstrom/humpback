"""The popularity dial: which of an artist's songs are their hits, and how much likelier each
turn of the dial makes them.

A song has a place among its artist's (humpback.sync.places; the track's own artist, so a
compilation's songs count with their artists' others; versions of a song count once, by the
most popular). How many places count as hits goes by the artist:

- **Radio friendly** (1): the top ten, or the top tenth of an artist with more than a hundred
  songs here, though never more than a third of what there is.
- **All the hits** (2): the top three to five.
- And only those near enough to the artist's biggest: the Beatles have a dozen that are, a
  band with one big song has that one.

Past the last of those places it falls away fast rather than stops, so the next few still come
up now and then.

That's by the artist alone, so everyone has hits, known or not. A second step looks at how well
known the artist is (by their biggest song, against what's usual in the library): the hits of
an artist many listen to are a few times likelier than those of one hardly anybody does.
Without it, a library with thousands of little-known artists would play mostly them.

The crowd dial takes that second step over: how big a crowd the artist would draw, from buskers
to arena rockers, by the place of their biggest song among the library's artists (spread evenly
over its songs, as the sound dials are).

The other way, **Crate digging** (-1) leaves the hits mostly out, and **B-sides** (-2) goes for
the lower half of what an artist has.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.library.queries import LONG_ENOUGH
from humpback.sync.places import KNOWS, LEAD

if TYPE_CHECKING:
    from humpback.playlists.builder import Song

# With fewer songs than this, an artist has no lower half to speak of.
FEW_SONGS = 6
# How popular, against the artist's biggest, a song must be to count in full.
NEAR_TOP = {1: 0.25, 2: 0.35}
# How likely a song that isn't a hit at all is, against 1 for a usual artist's hit. (Of the
# tracks a radio chooses from, one in five or in twenty is a hit: this many times likelier
# makes most picks one.)
REST = {1: 0.02, 2: 0.004}
STEEP = 6  # how fast it falls away past the last place
# How many times more listen, in powers of ten, for each point of score.
SPREAD = 4.5 / 100
# The least and the most an artist's fame counts for.
KNOWN = (0.1, 2.0)

# (`lead`: who a song counts with. `at`: its place, 0 to 100, where it's been counted.)
_PLACES = f"""
    WITH led AS MATERIALIZED (
        SELECT t.item_key, t.title_norm,
               {LEAD} AS lead,
               CASE WHEN s.item_key IS NOT NULL AND {LONG_ENOUGH} THEN t.score END AS score,
               coalesce(t.lastfm, nullif(t.popularity, 0)) AS lastfm, t.listenbrainz,
               CASE WHEN NOT t.place_filled THEN t.place END AS at
        FROM tracks t
        LEFT JOIN artists a ON a.library_id = t.library_id AND a.item_key = t.artist_item_key
        LEFT JOIN user_item_state s
          ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
        WHERE t.library_id = :library_id
    ),
    best AS (
        SELECT lead, title_norm, max(score) AS score, max(lastfm) AS lastfm,
               max(listenbrainz) AS listenbrainz
        FROM led WHERE score IS NOT NULL
        GROUP BY lead, title_norm
    ),
    placed AS (
        SELECT *, row_number() OVER (
                   PARTITION BY lead ORDER BY score DESC, title_norm
               ) AS place
        FROM best
    ),
    artists_by_top AS (
        SELECT lead, count(*) AS songs, max(score) AS top,
               ARRAY[max(lastfm), max(listenbrainz)] AS biggest,
               ARRAY[count(lastfm), count(listenbrainz)] AS known
        FROM best GROUP BY lead
    ),
    crowds AS (
        SELECT lead, songs, top, biggest, known,
               2 * (sum(songs) OVER (ORDER BY top) - songs / 2.0) / sum(songs) OVER () - 1
                   AS crowd
        FROM artists_by_top
    ),
    usual AS (
        SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY top) AS top
        FROM artists_by_top WHERE songs >= :many
    )
    SELECT led.item_key, led.at, p.place, c.songs, ARRAY[p.lastfm, p.listenbrainz],
           c.biggest, c.known, c.top, usual.top, c.crowd
    FROM led
    JOIN crowds c ON c.lead = led.lead
    LEFT JOIN placed p ON p.lead = led.lead AND p.title_norm = led.title_norm
    CROSS JOIN usual
"""  # noqa: S608
MANY_SONGS = 16  # an artist well enough covered here to say how popular their biggest usually is


@dataclass(frozen=True, slots=True)
class Place:
    """A song's among its artist's: `place` 1 the most popular of `songs` (the artist's here:
    a place among all they've made is brought to as many), and how popular against the biggest
    (`near`, 0 to 1). `known`: how well known the artist is, 1 as usual."""

    place: float
    songs: int
    near: float
    known: float = 1.0


async def add_places(db: AsyncSession, user_id: int, library_id: int, songs: list[Song]) -> None:
    """Give the songs their places, and how big a crowd their artists draw (None for those
    nothing's known of)."""
    rows = await db.execute(
        text(_PLACES), {"user_id": user_id, "library_id": library_id, "many": MANY_SONGS}
    )
    places: dict[int, Place] = {}
    crowds: dict[int, float] = {}
    for key, at, place, count, listeners, biggest, known, top, usual, crowd in rows.all():
        crowds[key] = float(crowd)
        if place is not None:
            # (Among all the artist has made: with only their B-sides here, none is a hit. By
            # what's here until it's worked out: humpback.sync.places.)
            if at is not None:
                place = count * (1 - at / 100) + 0.5
            places[key] = Place(place, count, near(listeners, biggest, known), fame(top, usual))
    for s in songs:
        s.place = places.get(s.item_key)
        s.crowd = crowds.get(s.item_key)


def near(
    listeners: Sequence[int | None], biggest: Sequence[int | None], known: Sequence[int]
) -> float:
    """How popular a song is against its artist's biggest, 0 to 1: the average of what each
    source counts (each against its own). One that knows few of the artist's songs may not know
    the biggest, so it's gone by only when no other knows this one."""
    shares = [
        (n / most, songs)
        for n, most, songs in zip(listeners, biggest, known, strict=True)
        if n and most
    ]
    enough = [share for share, songs in shares if songs >= KNOWS * max(known)]
    said = enough or [share for share, _ in shares]
    return sum(said) / len(said) if said else 1.0


def audience(score: float) -> float:
    """About how many listen, for a score (against others: 1 at 0, some 30,000 at 100). Scores
    are spread evenly, listeners anything but: each step up the list has more than the last."""
    return 10 ** (score * SPREAD)


def fame(top: float, usual: float | None) -> float:
    """How much an artist's fame counts for, by their biggest song's score against the usual:
    gently (a hundred times fewer listeners, ten times less likely)."""
    least, most = KNOWN
    if usual is None:
        return 1.0
    return max(least, min(most, math.sqrt(audience(top) / audience(usual))))


def hits(songs: int, turn: int) -> float:
    """How many of an artist's songs count as hits, at 1 (radio friendly) or 2 (all the hits)."""
    third = songs / 3
    if turn == 1:
        return max(1.0, min(10.0, third), min(30.0, songs / 10))
    return max(1.0, min(third, 5.0, max(3.0, songs * 0.03)))


def hit(p: Place | None, turn: int) -> float:
    """How much of a hit a song is for its artist, 0 to 1."""
    if p is None:
        return 0.0
    most = hits(p.songs, turn)
    past = 1.0 if p.place <= most else (most / p.place) ** STEEP
    return past * min(1.0, p.near / NEAR_TOP[turn])


def known_hit(p: Place | None, turn: int) -> float:
    """The same, less for an artist few listen to and more for one that many do."""
    return hit(p, turn) * p.known if p else 0.0


def popularity_weights(songs: Sequence[Song], turn: int, *, known: bool = True) -> list[float]:
    """How likely each song is, by the popularity dial (-2 to 2). `known`: how well known the
    artist is counts too (not when the crowd dial says how well known they should be)."""
    if not turn or not any(s.place for s in songs):
        return [1.0] * len(songs)
    if turn > 0:
        how = known_hit if known else hit
        return [REST[turn] + how(s.place, turn) for s in songs]
    return [_deep(s.place, turn) for s in songs]


def _deep(p: Place | None, turn: int) -> float:
    if p is None:  # (so little known that nobody's counted who listens to it)
        return 1.0
    out = 1 - 0.95 * hit(p, 1)
    if turn == -2 and p.songs >= FEW_SONGS:
        down = max(0.0, (p.place - 1) / (p.songs - 1))
        out *= 0.02 + 0.98 * min(1.0, down / 0.5) ** 2
    return out
