"""How popular things are, with what every source says put together.

Two sources count who listens: Last.fm (`popularity`: a track's own number, brought over from
Plex or said by other servers; or `lastfm`, asked of Last.fm itself, which goes first:
humpback.popularity_lastfm) and ListenBrainz (`listenbrainz`: by title,
humpback.popularity_sources). One listener there isn't one here, and by how much differs from
artist to artist, so the counts are never added up or turned into each other. Each source ranks
what it knows from 0 to 1, and the ranks are averaged (`blend`), over the sources that know the
thing. The source that knows the most sets the scale; the other's ranks are put on it by what
both know, or a source that knows only the hits would have half of them down as unpopular.

The people who use them don't have the same taste, either. For most well-known artists Last.fm
has five to eight listeners for each of ListenBrainz's; for the biggest names in pop and hip-hop
now, two or three hundred (measured on 1,356 artists). So before ListenBrainz's ranks are
averaged in, an artist's are moved by how far apart the two have that artist (`apart_by`). Where
both know an artist, how high they are is Last.fm's word, and ListenBrainz has a say in which of
their songs. (With a fifth of the songs hidden from Last.fm, ListenBrainz's guess was typically
5.5 points of 100 off for well-known artists and 2.6 for others; without this, 11.5 and 7.4.)

What's kept:

- **`score`** (tracks, albums, artists): among everything in the library, 0 to 100. Compares
  artists, and sorts by popularity.
- **`place`** (tracks): among its artist's, 0 (hardly heard) to 100 (their biggest), however well
  known they are. Versions of a song count once, by the most popular.

A place's scale is everything the artist has made, where ListenBrainz has said what there is
(`artist_counts`), and not only what's in the library: with one album of B-sides here, its best
isn't one of their hits. Only songs with at least a hundredth of the biggest one's listeners
count: the lists are full of live takes and misspellings with a handful each (4,049 titles for
the Beatles, 321 of them real), and beside those everything would be a hit.

A place few listeners decided is pulled to the middle: by n / (n + 3), n being how many listen to
the artist's biggest. (Measured by thinning four well-known artists' counts down to a small
audience: within a hundredth of the best there is, from two listeners to a thousand.)

Where at least three people here have scrobbled a song (`SEVERAL`: with fewer, it'd be one
person's taste, and tell the others what they listen to), that raises its place a little: they're
a small audience of their own (`raised`). It never lowers one, as a song they haven't got to says
nothing. Their ratings have no say: those have a dial of their own.

A track nobody's counted has no score. Its place is the middle one of its album's (any edition of
it), else of its artist's, else 50, and is marked (`place_filled`): something for a radio to go
by, never shown. Tracks too short for a radio have no place.
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable, Mapping
from dataclasses import dataclass
from statistics import median
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.instance import LibrarySettings, get_library_settings
from humpback.library.queries import LONG_ENOUGH

LASTFM = "lastfm"  # (as `artist_counts` names the sources)
LISTENBRAINZ = "listenbrainz"
MIDDLE = 50.0
# The least of the biggest song's listeners a title needs to count as a song.
REAL = 0.01
PULL = 3
# How many people here must have scrobbled a song for it to count, how often each, and how many it
# takes for them to say as much as the sources do.
SEVERAL = 3
MORE_THAN_ONCE = 2
AS_MUCH = 20
# How much of what's here a source must know to say where it all belongs, and how much of what
# one knows the other must, for the two to be put on one scale.
KNOWS = 0.5
# A score that moved less than this is left as it was: one new track moves them all a little.
MOVED = 0.02

# Who a song counts with (`t` the track, `a` its album's artist). "2Pac feat. Talent" on one of
# 2Pac's albums is 2Pac's, or it would be the only song, and so the hit, of an artist of its own.
LEAD = """
    CASE WHEN a.name_key <> '' AND (starts_with(t.artist_key, a.name_key || ' ')
                                    OR starts_with(t.artist_key, a.name_key || ','))
         THEN a.name_key ELSE split_part(t.artist_key, ' feat. ', 1) END
"""


type Rank = Callable[[int], float]


def blend[K: Hashable](
    lastfm: Mapping[K, int], listenbrainz: Mapping[K, int], real: list[int] | None = None
) -> tuple[Rank, Rank]:
    """How far down the list each source has a count, 0 (the top) to 1, both on one scale.
    `real`: everything ListenBrainz counts, biggest first, when that's the scale to go by."""

    def among(ranked: list[int]) -> Rank:
        n = len(ranked)
        return lambda count: min(_middle(ranked, count), n - 0.5) / n if n else 0.5

    sources = (lastfm, listenbrainz)
    ranks = [among(sorted(s.values(), reverse=True)) for s in sources]
    if real:
        ranks[1] = among(real)
    leads = 1 if real or len(listenbrainz) > len(lastfm) else 0
    other = 1 - leads
    both = [k for k in sources[other] if k in sources[leads]]
    if both and len(both) >= KNOWS * min(len(lastfm), len(listenbrainz)):
        at = sorted(ranks[leads](sources[leads][k]) for k in both)
        theirs = sorted((sources[other][k] for k in both), reverse=True)
        ranks[other] = lambda count: _at(at, _middle(theirs, count))
    return ranks[0], ranks[1]


def score(
    ranks: tuple[Rank, Rank], lastfm: int | None, listenbrainz: int | None, apart: float = 0.0
) -> float | None:
    """0 to 100: the average of what the sources that know it say (None: neither does).
    `apart`: how much further down Last.fm has the artist (`apart_by`)."""
    said = []
    if lastfm is not None:
        said.append(ranks[0](lastfm))
    if listenbrainz is not None:
        said.append(min(1.0, max(0.0, ranks[1](listenbrainz) + apart)))
    return 100 * (1 - sum(said) / len(said)) if said else None


def apart_by[G: Hashable](
    ranks: tuple[Rank, Rank], counts: Iterable[tuple[G, int | None, int | None]]
) -> dict[G, float]:
    """How much further down the list Last.fm has each artist's things than ListenBrainz, going
    by those both know (the middle one of the differences)."""
    differences: dict[G, list[float]] = defaultdict(list)
    for artist, lastfm, listenbrainz in counts:
        if lastfm is not None and listenbrainz is not None:
            differences[artist].append(ranks[0](lastfm) - ranks[1](listenbrainz))
    return {artist: median(theirs) for artist, theirs in differences.items()}


def places(
    lastfm: Mapping[str, int],
    listenbrainz: Mapping[str, int] | None = None,
    everything: Iterable[int] = (),
    here: Mapping[str, int] | None = None,
) -> dict[str, float]:
    """Each of an artist's songs' place, 0 to 100. The first two: title → listeners, for the
    songs in the library. `everything`: the listeners of all they've made, by ListenBrainz.
    `here`: title → how many people on this server scrobble it."""
    listenbrainz = listenbrainz or {}
    titles = lastfm.keys() | listenbrainz.keys()
    if not titles:
        return {}
    counts = sorted(everything, reverse=True)
    real = [c for c in counts if c >= REAL * counts[0]]
    whole = len(listenbrainz) >= KNOWS * len(titles) and len(real) > len(titles)
    ranks = blend(lastfm, listenbrainz, real if whole else None)
    listeners = sum(max(s.values(), default=0) for s in (lastfm, listenbrainz))
    sure = listeners / (listeners + PULL)
    out = {}
    for title in titles:
        among = score(ranks, lastfm.get(title), listenbrainz.get(title))
        assert among is not None
        out[title] = MIDDLE + sure * (among - MIDDLE)
    return {title: round(place, 2) for title, place in raised(out, here or {}).items()}


def raised(found: dict[str, float], here: Mapping[str, int]) -> dict[str, float]:
    """The places, with those of songs several people here listen to raised towards their rank
    among the artist's by that."""
    heard = {title: n for title, n in here.items() if title in found and n >= SEVERAL}
    ranked = sorted(heard.values(), reverse=True)
    out = dict(found)
    for title, people in heard.items():
        among = 100 * (1 - _middle(ranked, people) / len(found))
        out[title] += people / (people + AS_MUCH) * max(0.0, among - out[title])
    return out


def top_sums(songs: Iterable[tuple[int | None, int | None]], most: int) -> tuple[int | None, ...]:
    """An album's or an artist's listeners by each source: those of its `most` biggest songs
    added up. None from a source that knows less than half of what the other does: the sum
    would say how much it knows, not how many listen."""
    known = [
        sorted((n for n in counts if n is not None), reverse=True)[:most]
        for counts in zip(*songs, strict=True)
    ]
    enough = KNOWS * max((len(k) for k in known), default=0)
    return tuple(sum(k) if k and len(k) >= enough else None for k in known)


def scores_of[K: Hashable](
    counts: Mapping[K, tuple[int | None, ...]], artists: Mapping[K, Hashable]
) -> dict[K, float]:
    """Each one's score among them all, from its listeners by each source. `artists`: whose it
    is."""
    ranks = blend(
        {k: c[0] for k, c in counts.items() if c[0] is not None},
        {k: c[1] for k, c in counts.items() if c[1] is not None},
    )
    apart = apart_by(ranks, ((artists[k], c[0], c[1]) for k, c in counts.items()))
    found = ((k, score(ranks, c[0], c[1], apart.get(artists[k], 0.0))) for k, c in counts.items())
    return {k: round(s, 4) for k, s in found if s is not None}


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
    SELECT t.item_key, {LEAD} AS lead, t.title_norm, t.artist_item_key, t.album_item_key,
           coalesce(al.title_norm, '#' || t.album_item_key) AS album,
           nullif(t.popularity, 0) AS popularity, {LONG_ENOUGH} AS long,
           t.lastfm AS had_lastfm, t.listenbrainz AS had, t.score, t.place, t.place_filled,
           f.item_key IS NOT NULL AS given
    FROM tracks t
    LEFT JOIN network_filled f
      ON f.library_id = t.library_id AND f.item_key = t.item_key AND f.kind = 'listenbrainz'
    LEFT JOIN artists a ON a.library_id = t.library_id AND a.item_key = t.artist_item_key
    LEFT JOIN albums al ON al.library_id = t.library_id AND al.item_key = t.album_item_key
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
    SELECT c.source, k.name_key, c.titles FROM known k
    JOIN artist_counts c ON c.artist_mbid = k.mbid
    WHERE c.titles <> '{}'
    """
)
# (By the names the scrobbles were made under, as `LEAD` has them. Nothing's read when too few
# people scrobble here.)
_HERE = text(
    """
    SELECT artist, title, count(*) AS people
    FROM (
        SELECT split_part(artist_key, ' feat. ', 1) AS artist, track_key AS title
        FROM listens
        WHERE duplicate_of IS NULL AND (
            SELECT count(*) FROM users u WHERE EXISTS (SELECT 1 FROM listens WHERE user_id = u.id)
        ) >= :several
        GROUP BY 1, 2, user_id HAVING count(*) >= :often
    ) theirs
    GROUP BY artist, title HAVING count(*) >= :several
    """
)
# (What this server has asked ListenBrainz itself is its own word, whoever's it was before.)
_OWN_WORD = text(
    """
    DELETE FROM network_filled
    WHERE library_id = :library_id AND kind = 'listenbrainz' AND item_key = ANY(:keys)
    """
)
_SET = text(
    """
    UPDATE tracks t SET lastfm = n.lastfm, listenbrainz = n.listenbrainz, score = n.score,
                        place = n.place, place_filled = n.filled
    FROM unnest(CAST(:keys AS bigint[]), CAST(:lastfm AS bigint[]),
                CAST(:listenbrainz AS bigint[]), CAST(:scores AS real[]),
                CAST(:places AS real[]), CAST(:filled AS boolean[]))
         AS n(item_key, lastfm, listenbrainz, score, place, filled)
    WHERE t.library_id = :library_id AND t.item_key = n.item_key
    """
)


def _same(a: float | None, b: float | None, by: float) -> bool:
    return a == b if a is None or b is None else abs(a - b) < by


def artist_scores(rows: Iterable[Any], top_n: int) -> dict[int, float]:
    """Each artist's score by their biggest songs, a song's releases counted once. Rows have
    `artist_item_key`, `title_norm`, `lastfm` and `listenbrainz`."""
    songs: dict[int, dict[str, tuple[int, int]]] = defaultdict(dict)
    for r in rows:
        if r.artist_item_key is not None:
            had = songs[r.artist_item_key].get(r.title_norm, (0, 0))
            songs[r.artist_item_key][r.title_norm] = (
                max(had[0], r.lastfm or 0),
                max(had[1], r.listenbrainz or 0),
            )
    return scores_of(
        {
            artist: top_sums([(a or None, b or None) for a, b in theirs.values()], top_n)
            for artist, theirs in songs.items()
        },
        {artist: artist for artist in songs},
    )


@dataclass(frozen=True, slots=True)
class _Row:
    """A track, as `_TRACKS` reads it, and its listeners by asking Last.fm and ListenBrainz
    (`had_lastfm`, `had`: as kept; `given`: ListenBrainz's are what other servers say)."""

    asked: int | None
    asked_listenbrainz: int | None
    item_key: int
    lead: str | None
    title_norm: str
    artist_item_key: int | None
    album_item_key: int | None
    album: str | None
    popularity: int | None
    long: bool
    had_lastfm: int | None
    had: int | None
    score: float | None
    place: float | None
    place_filled: bool
    given: bool

    @property
    def lastfm(self) -> int | None:
        return self.asked or self.popularity

    @property
    def listenbrainz(self) -> int | None:
        return self.asked_listenbrainz or (self.had if self.given else None)


async def recompute_places(
    db: AsyncSession, library_id: int, settings: LibrarySettings | None = None
) -> int:
    """Work out every score and place anew. Returns how many tracks changed; the caller
    commits."""
    settings = settings or await get_library_settings(db)
    said: dict[str, dict[str, dict[str, int]]] = {LASTFM: {}, LISTENBRAINZ: {}}
    for source, name, titles in (await db.execute(_COUNTS, {"library_id": library_id})).all():
        said[source][name] = titles
    counts = said[LISTENBRAINZ]
    none: dict[str, int] = {}
    here: dict[str, dict[str, int]] = defaultdict(dict)
    for artist, title, people in await db.execute(
        _HERE, {"several": SEVERAL, "often": MORE_THAN_ONCE}
    ):
        here[artist][title] = people
    rows = [
        _Row(
            said[LASTFM].get(r.lead, none).get(r.title_norm) or None,  # (0: it isn't listed)
            counts.get(r.lead, none).get(r.title_norm),
            *r,
        )
        for r in (await db.execute(_TRACKS, {"library_id": library_id})).all()
    ]
    # Songs, each by the most popular version of it: among everything here, and by artist.
    heard: dict[tuple[str | int | None, str], tuple[int, int]] = {}
    lastfm: dict[str, dict[str, int]] = defaultdict(dict)
    listenbrainz: dict[str, dict[str, int]] = defaultdict(dict)
    albums: dict[int, list[tuple[int | None, int | None]]] = defaultdict(list)
    whose: dict[int, int | None] = {}  # the albums' artists
    for r in rows:
        song = (r.lead or r.artist_item_key, r.title_norm)
        had = heard.get(song, (0, 0))
        heard[song] = (max(had[0], r.lastfm or 0), max(had[1], r.listenbrainz or 0))
        if r.album_item_key is not None:
            albums[r.album_item_key].append((r.lastfm, r.listenbrainz))
            whose[r.album_item_key] = r.artist_item_key
        if r.long and r.lead:
            for n, kept in ((r.lastfm, lastfm), (r.listenbrainz, listenbrainz)):
                if n:
                    kept[r.lead][r.title_norm] = max(kept[r.lead].get(r.title_norm, 0), n)
    ranks = blend(
        {song: n for song, (n, _) in heard.items() if n},
        {song: n for song, (_, n) in heard.items() if n},
    )
    apart = apart_by(ranks, ((song[0], a or None, b or None) for song, (a, b) in heard.items()))
    found = {
        lead: places(
            lastfm.get(lead, none),
            listenbrainz.get(lead, none),
            counts.get(lead, none).values(),
            here.get(lead, none),
        )
        for lead in lastfm.keys() | listenbrainz.keys()
    }

    of: dict[tuple[int | None, str | None], list[float]] = defaultdict(list)
    for r in rows:
        if r.long and (r.lastfm or r.listenbrainz) and r.lead:
            of[r.artist_item_key, r.album].append(found[r.lead][r.title_norm])
    of_album = {key: round(median(known), 2) for key, known in of.items()}
    of_artist = {lead: round(median(known.values()), 2) for lead, known in found.items()}

    changed: list[tuple[int, int | None, int | None, float | None, float | None, bool]] = []
    for r in rows:
        guessed = False
        place = None
        if r.long:
            # (Another version of a counted song is that song.)
            place = found.get(r.lead or "", {}).get(r.title_norm)
            if place is None:
                guessed = True
                place = of_album.get(
                    (r.artist_item_key, r.album), of_artist.get(r.lead or "", MIDDLE)
                )
        points = score(ranks, r.lastfm, r.listenbrainz, apart.get(r.lead or r.artist_item_key, 0.0))
        if (
            r.had_lastfm != r.asked
            or r.had != r.listenbrainz
            or r.place_filled != guessed
            or not _same(r.place, place, 0.005)
            or not _same(r.score, points, MOVED)
        ):
            changed.append((r.item_key, r.asked, r.listenbrainz, points, place, guessed))
    own_word = [r.item_key for r in rows if r.given and r.asked_listenbrainz]
    if own_word:
        await db.execute(_OWN_WORD, {"library_id": library_id, "keys": own_word})
    if changed:
        keys, asked, theirs, scores, at, filled = zip(*changed, strict=True)
        await db.execute(
            _SET,
            {
                "library_id": library_id,
                "keys": list(keys),
                "lastfm": list(asked),
                "listenbrainz": list(theirs),
                "scores": list(scores),
                "places": list(at),
                "filled": list(filled),
            },
        )
    await _keep(
        db,
        "albums",
        library_id,
        scores_of(
            {key: top_sums(songs, settings.album_top_n) for key, songs in albums.items()}, whose
        ),
    )
    await _keep(db, "artists", library_id, artist_scores(rows, settings.artist_top_n))
    return len(changed)


async def _keep(db: AsyncSession, table: str, library_id: int, scores: dict[int, float]) -> None:
    """Albums' or artists' scores, where they moved."""
    await db.execute(
        text(
            f"""
            UPDATE {table} i SET score = n.score
            FROM {table} was
            LEFT JOIN unnest(CAST(:keys AS bigint[]), CAST(:scores AS real[]))
                 AS n(item_key, score) ON n.item_key = was.item_key
            WHERE was.library_id = :library_id
              AND i.library_id = was.library_id AND i.item_key = was.item_key
              AND ((i.score IS NULL) <> (n.score IS NULL) OR abs(i.score - n.score) >= :moved)
            """  # noqa: S608 - one of two tables' names
        ),
        {
            "library_id": library_id,
            "keys": list(scores),
            "scores": list(scores.values()),
            "moved": MOVED,
        },
    )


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
