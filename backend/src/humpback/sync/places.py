"""A track's place among its artist's: how popular it is for them, from 0 (hardly heard) to 100
(their biggest), however well known they are. How many listen (`popularity`) compares artists;
this compares an artist's own songs.

- The order is by `popularity`; versions of a song count once, by the most popular.
- The scale is everything the artist has made, where ListenBrainz has said what there is
  (`artist_counts`), and not only what's in the library: with one album of B-sides here, its best
  isn't one of their hits. The library's songs have some places among all of them, and get
  those places in their own order. Only songs with at least a hundredth of the biggest one's
  listeners count: the lists are full of live takes and misspellings with a handful each
  (4,049 titles for the Beatles, 321 of them real), and beside those everything would be a hit.
- A place few listeners decided is pulled to the middle: by n / (n + 3), n being how many listen
  to the artist's biggest. (Measured by thinning four well-known artists' counts down to a small
  audience: within a hundredth of the best there is, from two listeners to a thousand.)

A track nobody's counted gets the middle one of its album's (any edition of it), else of its
artist's, else 50, and is marked (`place_filled`): something for a radio to go by, never shown.
Tracks too short for a radio have none.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from collections.abc import Iterable, Mapping
from statistics import median

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.library.queries import LONG_ENOUGH

MIDDLE = 50.0
# The least of the biggest song's listeners a title needs to count as a song.
REAL = 0.01
PULL = 3
# How much of what's here a source must know to say where it all belongs.
KNOWS = 0.5

# Who a song counts with (`t` the track, `a` its album's artist). "2Pac feat. Talent" on one of
# 2Pac's albums is 2Pac's, or it would be the only song, and so the hit, of an artist of its own.
LEAD = """
    CASE WHEN a.name_key <> '' AND (starts_with(t.artist_key, a.name_key || ' ')
                                    OR starts_with(t.artist_key, a.name_key || ','))
         THEN a.name_key ELSE split_part(t.artist_key, ' feat. ', 1) END
"""


def places(
    songs: Mapping[str, int], everything: Iterable[tuple[str, int]] = (), listeners: float = 1e9
) -> dict[str, float]:
    """Each of an artist's songs' place, 0 to 100. `songs`: title → popularity, those in the
    library. `everything`: title and listeners of all they've made, as a source counts them.
    `listeners`: how many people the biggest song's popularity was counted from."""
    if not songs:
        return {}
    ranked = sorted(songs.values(), reverse=True)
    n = len(ranked)
    counts = dict(everything)
    least = REAL * max(counts.values(), default=0)
    real = sorted((c for c in counts.values() if c >= least), reverse=True)
    # Where the library's songs are among everything (0 the biggest), best first.
    at = sorted(
        min(_middle(real, counts[title]), len(real) - 0.5) for title in songs if title in counts
    )
    whole = len(at) >= KNOWS * n and len(real) > n
    sure = listeners / (listeners + PULL)

    def place(popularity: int) -> float:
        mid = _middle(ranked, popularity)
        share = _at(at, mid / n * len(at)) / len(real) if whole else mid / n
        return round(MIDDLE + sure * (100 * (1 - share) - MIDDLE), 2)

    return {title: place(popularity) for title, popularity in songs.items()}


def _middle(ranked: list[int], value: int) -> float:
    """Where a value is in a list, biggest first, as the middle of its slot (0.5 for the first);
    equals share one."""
    above = bisect.bisect_left(ranked, -value, key=lambda v: -v)
    upto = bisect.bisect_right(ranked, -value, key=lambda v: -v)
    return (above + max(upto, above + 1)) / 2


def _at(ordered: list[float], where: float) -> float:
    """The value at a place in a list (its slots' middles at 0.5, 1.5...), between two of them in
    proportion."""
    i = max(0.0, min(len(ordered) - 1.0, where - 0.5))
    low = int(i)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (i - low)


_TRACKS = text(
    f"""
    SELECT t.item_key, {LEAD} AS lead, t.title_norm, t.artist_item_key,
           coalesce(al.title_norm, '#' || t.album_item_key) AS album,
           nullif(t.popularity, 0) AS popularity, {LONG_ENOUGH} AS long,
           CASE WHEN f.given_by = 'listenbrainz' THEN :scale ELSE 1 END AS scale,
           t.place, t.place_filled
    FROM tracks t
    LEFT JOIN artists a ON a.library_id = t.library_id AND a.item_key = t.artist_item_key
    LEFT JOIN albums al ON al.library_id = t.library_id AND al.item_key = t.album_item_key
    LEFT JOIN network_filled f
      ON f.library_id = t.library_id AND f.item_key = t.item_key AND f.kind = 'popularity'
    WHERE t.library_id = :library_id
    """  # noqa: S608 - constant SQL fragments
)
_COUNTS = text(
    """
    WITH known AS (
        SELECT name_key, min(mbid) AS mbid FROM artists
        WHERE library_id = :library_id AND mbid IS NOT NULL AND name_key <> ''
        GROUP BY name_key
    )
    SELECT k.name_key, c.titles FROM known k
    JOIN artist_counts c ON c.artist_mbid = k.mbid
    WHERE c.titles <> '{}'
    """
)
_SET = text(
    """
    UPDATE tracks t SET place = n.place, place_filled = n.filled
    FROM unnest(CAST(:keys AS bigint[]), CAST(:places AS real[]), CAST(:filled AS boolean[]))
         AS n(item_key, place, filled)
    WHERE t.library_id = :library_id AND t.item_key = n.item_key
    """
)


async def recompute_places(db: AsyncSession, library_id: int) -> int:
    """Work out every track's place anew. Returns how many changed; the caller commits."""
    from humpback.popularity_sources import SCALE

    rows = (await db.execute(_TRACKS, {"library_id": library_id, "scale": SCALE})).all()
    best: dict[str, dict[str, int]] = defaultdict(dict)
    people: dict[str, tuple[int, float]] = {}  # the biggest song's popularity, and listeners
    for r in rows:
        if r.long and r.popularity and r.lead:
            songs = best[r.lead]
            songs[r.title_norm] = max(songs.get(r.title_norm, 0), r.popularity)
            people[r.lead] = max(
                people.get(r.lead, (0, 0.0)), (r.popularity, r.popularity / r.scale)
            )
    counts = {
        name: titles.items()
        for name, titles in (await db.execute(_COUNTS, {"library_id": library_id})).all()
        if name in best
    }
    found = {
        lead: places(songs, counts.get(lead, ()), people[lead][1]) for lead, songs in best.items()
    }

    albums: dict[tuple[int | None, str | None], list[float]] = defaultdict(list)
    for r in rows:
        if r.long and r.popularity and r.lead:
            albums[r.artist_item_key, r.album].append(found[r.lead][r.title_norm])
    of_album = {key: round(median(known), 2) for key, known in albums.items()}
    of_artist = {lead: round(median(known.values()), 2) for lead, known in found.items()}

    keys: list[int] = []
    new: list[float | None] = []
    filled: list[bool] = []
    for r in rows:
        guessed = False
        if not r.long:
            place = None
        else:
            # (Another version of a counted song is that song.)
            place = found.get(r.lead, {}).get(r.title_norm)
            if place is None:
                guessed = True
                place = of_album.get((r.artist_item_key, r.album), of_artist.get(r.lead, MIDDLE))
        same = r.place == place if None in (r.place, place) else abs(r.place - place) < 0.005
        if not same or r.place_filled != guessed:
            keys.append(r.item_key)
            new.append(place)
            filled.append(guessed)
    if keys:
        await db.execute(
            _SET, {"library_id": library_id, "keys": keys, "places": new, "filled": filled}
        )
    return len(keys)


async def waiting(db: AsyncSession) -> list[int]:
    """The libraries with tracks that should have a place and don't."""
    return list(
        await db.scalars(
            text(
                f"""
                SELECT l.id FROM libraries l WHERE EXISTS (
                    SELECT 1 FROM tracks t
                    WHERE t.library_id = l.id AND t.place IS NULL AND {LONG_ENOUGH}
                )
                """  # noqa: S608 - a constant SQL fragment
            )
        )
    )
