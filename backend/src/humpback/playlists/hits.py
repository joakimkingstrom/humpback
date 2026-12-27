"""The popularity dial: which of an artist's songs are their hits, and how much likelier each
turn of the dial makes them.

A song has a place among everything the library has by its artist (the track's own, so a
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
# The least and the most an artist's fame counts for.
KNOWN = (0.1, 2.0)

_PLACES = f"""
    WITH best AS (
        SELECT t.artist_key, t.title_norm, max(t.popularity) AS popularity
        FROM tracks t
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
        WHERE t.library_id = :library_id AND t.popularity > 0 AND {LONG_ENOUGH}
        GROUP BY t.artist_key, t.title_norm
    ),
    placed AS (
        SELECT *, row_number() OVER (
                   PARTITION BY artist_key ORDER BY popularity DESC, title_norm
               ) AS place,
               count(*) OVER (PARTITION BY artist_key) AS songs,
               max(popularity) OVER (PARTITION BY artist_key) AS top
        FROM best
    ),
    usual AS (
        SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY popularity) AS top
        FROM placed WHERE place = 1 AND songs >= :many
    )
    SELECT t.item_key, p.place, p.songs, p.popularity, p.top, usual.top
    FROM tracks t
    JOIN placed p ON p.artist_key = t.artist_key AND p.title_norm = t.title_norm
    CROSS JOIN usual
    WHERE t.library_id = :library_id
"""  # noqa: S608
MANY_SONGS = 16  # an artist well enough covered here to say how popular their biggest usually is


@dataclass(frozen=True, slots=True)
class Place:
    """A song's among its artist's: `place` 1 the most popular of `songs`, and how popular
    against the biggest (`near`, 0 to 1). `known`: how well known the artist is, 1 as usual."""

    place: int
    songs: int
    near: float
    known: float = 1.0


async def add_places(db: AsyncSession, user_id: int, library_id: int, songs: list[Song]) -> None:
    """Give the songs their places (None for those nothing's known of)."""
    rows = await db.execute(
        text(_PLACES), {"user_id": user_id, "library_id": library_id, "many": MANY_SONGS}
    )
    places: dict[int, Place] = {}
    for key, place, count, popularity, top, usual in rows.all():
        places[key] = Place(place, count, popularity / top, fame(top, usual))
    for s in songs:
        s.place = places.get(s.item_key)


def fame(top: float, usual: float | None) -> float:
    """How much an artist's fame counts for, by their biggest song against the usual: gently
    (a hundred times fewer listeners, ten times less likely)."""
    least, most = KNOWN
    return max(least, min(most, math.sqrt(top / usual))) if usual else 1.0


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


def popularity_weights(songs: Sequence[Song], turn: int) -> list[float]:
    """How likely each song is, by the popularity dial (-2 to 2)."""
    if not turn or not any(s.place for s in songs):
        return [1.0] * len(songs)
    if turn > 0:
        return [REST[turn] + known_hit(s.place, turn) for s in songs]
    return [_deep(s.place, turn) for s in songs]


def _deep(p: Place | None, turn: int) -> float:
    if p is None:  # (so little known that nobody's counted who listens to it)
        return 1.0
    out = 1 - 0.95 * hit(p, 1)
    if turn == -2 and p.songs >= FEW_SONGS:
        down = (p.place - 1) / (p.songs - 1)
        out *= 0.02 + 0.98 * min(1.0, down / 0.5) ** 2
    return out
