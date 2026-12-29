"""Rating queues: which songs, albums or artists to rate next.

Pools: *listened* (played at least once, by its play count or the listening history), *unrated*,
or *all*. Orders:

- *weighted*: random, weighted towards what's been played more (and, among unplayed
  items, what's more popular), so a queue isn't ten unknown songs in a row.
- *plays* / *popular*: most played or most popular first, but artists are drawn at
  random (weighted by their best remaining item) so one artist doesn't fill the queue.
- *known* (Guess the intro's well-known songs): any of each artist's KNOWN_TOP most popular,
  drawn at random (the more popular a little likelier), so a round isn't always the hit.
- *obscure* (the game's deep cuts): least popular first.

Songs released several times (remasters, compilations) appear once, as the earliest
release; a rating on any release counts as rated. Skits and the like (library.queries.SHORT_MS)
aren't asked about: their ratings count for nothing.
"""

from __future__ import annotations

import random
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.library.queries import LONG_ENOUGH
from humpback.playlists.hits import SPREAD, audience

Kind = Literal["track", "album", "artist"]
Pool = Literal["listened", "unrated", "all"]
Order = Literal["weighted", "plays", "popular", "known", "obscure"]

# How popular something is, for an order: by its score, and for a track first by its place
# among its artist's (humpback.sync.places), so a hit by someone few know comes before an album
# track by someone everybody does. (Albums and artists have no place: 100.)
POPULAR = "coalesce(place, 100) * coalesce(score, 0)"

# Weighted random: weight = (plays + 1)^ALPHA x (1 + place x LIKED x score squared), the place
# and the score as shares of 100.
ALPHA = 0.7
LIKED = 8  # how many times likelier the most popular comes up
# Interleaving: an artist's chance = (its best remaining metric + 1)^BETA.
BETA = 0.6
# Candidates fetched per page for the plays / popular orders.
CANDIDATES = 400
# No artist twice within this many items (when there are enough artists).
ARTIST_GAP = 5
# The known order: each artist's this many most popular items.
KNOWN_TOP = 5

_POOLS = {
    "listened": "plays > 0",
    "unrated": "user_rating IS NULL",
    "all": "TRUE",
}
_ORDER_SQL = {
    "weighted": (
        "-ln(random() + 1e-12) / (power(plays + 1, :alpha) "
        f"* (1 + coalesce(place, 100) / 100 * {LIKED} * power(coalesce(score, 0) / 100, 2)))"
    ),
    "plays": "plays DESC, coalesce(score, 0) DESC, item_key",
    "popular": f"{POPULAR} DESC, plays DESC, item_key",
    # Weighted random (Efraimidis-Spirakis), by the square root of its audience: a hit five times
    # as popular as the artist's fifth-best song is only about twice as likely.
    "known": f"-ln(random() + 1e-12) / power(10, score * {SPREAD / 2})",
    # Deep cuts (the game): the least popular of each artist's first, but only items with known
    # popularity.
    "obscure": "(score IS NULL), place, score, item_key",
}

# One row per song (earliest release); rating and plays from the song's best release.
_TRACKS = f"""
    SELECT * FROM (
        SELECT t.item_key, t.title, t.artist_item_key AS artist_key,
               coalesce(t.original_title, ar.title) AS subtitle,
               al.title AS album_title, t.album_item_key, al.thumb, al.year,
               t.duration_ms, coalesce(t.lastfm, t.popularity) AS popularity, t.score, t.place,
               t.place_filled, t.listenbrainz, NULL::text AS summary,
               NULL::float AS critic_rating,
               max(s.user_rating) OVER song AS user_rating,
               max(greatest(s.view_count, s.listens)) OVER song AS plays,
               row_number() OVER (song ORDER BY al.year NULLS LAST, t.item_key) AS release
        FROM tracks t
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
        LEFT JOIN albums al ON al.library_id = t.library_id AND al.item_key = t.album_item_key
        LEFT JOIN artists ar
          ON ar.library_id = t.library_id AND ar.item_key = t.artist_item_key
        WHERE t.library_id = :library_id AND t.section_key = ANY(:sections) AND {LONG_ENOUGH}
        WINDOW song AS (PARTITION BY t.artist_item_key, t.title_norm)
    ) songs
    WHERE release = 1
"""  # noqa: S608
_ALBUMS = """
    SELECT al.item_key, al.title, al.artist_item_key AS artist_key,
           ar.title AS subtitle, NULL::text AS album_title, NULL::bigint AS album_item_key,
           al.thumb, al.year, NULL::int AS duration_ms, al.popularity, al.score,
           NULL::real AS place, false AS place_filled, NULL::bigint AS listenbrainz,
           al.summary,
           al.critic_rating, s.user_rating, greatest(s.view_count, s.listens) AS plays
    FROM albums al
    JOIN user_item_state s
      ON s.user_id = :user_id AND s.library_id = al.library_id AND s.item_key = al.item_key
    LEFT JOIN artists ar ON ar.library_id = al.library_id AND ar.item_key = al.artist_item_key
    WHERE al.library_id = :library_id AND al.section_key = ANY(:sections)
"""
_ARTISTS = """
    SELECT ar.item_key, ar.title, ar.item_key AS artist_key, NULL::text AS subtitle,
           NULL::text AS album_title, NULL::bigint AS album_item_key, ar.thumb,
           NULL::int AS year, NULL::int AS duration_ms, ar.popularity, ar.score,
           NULL::real AS place, false AS place_filled, NULL::bigint AS listenbrainz, ar.summary,
           NULL::float AS critic_rating, s.user_rating,
           greatest(s.view_count, s.listens) AS plays
    FROM artists ar
    JOIN user_item_state s
      ON s.user_id = :user_id AND s.library_id = ar.library_id AND s.item_key = ar.item_key
    WHERE ar.library_id = :library_id AND ar.section_key = ANY(:sections)
      AND lower(btrim(ar.title)) NOT IN ('various artists', 'various', 'va')
"""
_BASE: dict[str, str] = {"track": _TRACKS, "album": _ALBUMS, "artist": _ARTISTS}

# Genres (and other tags) live on artists and albums; songs inherit their album's tags,
# then their artist's, and artists their albums' (where most styles and moods are).
_TAG_FILTER = """
    AND EXISTS (
        SELECT 1 FROM item_tags it
        WHERE it.library_id = :library_id AND it.tag_id = :tag_id
          AND (
              it.item_key IN (items.item_key, items.album_item_key, items.artist_key)
              OR it.item_key IN (
                  SELECT al.item_key FROM albums al
                  WHERE al.library_id = :library_id AND al.artist_item_key = items.item_key
              )
          )
    )
"""


# The person's own part of the library only (humpback.my_library).
_MINE = """
    AND artist_key IN (
        SELECT y.artist_item_key FROM my_library_artists y
        WHERE y.user_id = :user_id AND y.library_id = :library_id AND y.beyond = 0
    )
"""


@dataclass
class QueueItem:
    item_key: int
    kind: Kind
    title: str
    artist_key: int | None
    subtitle: str | None
    album_title: str | None
    album_item_key: int | None
    thumb: str | None
    year: int | None
    duration_ms: int | None
    popularity: int | None
    summary: str | None
    critic_rating: float | None
    user_rating: float | None
    plays: int
    # How popular, 0 to 100: among the library's, and a track among its artist's
    # (humpback.sync.places); and its listeners on ListenBrainz.
    popularity_score: float | None = None
    popularity_place: float | None = None
    listenbrainz_listeners: int | None = None


def interleave(
    items: Sequence[QueueItem],
    metric: Callable[[QueueItem], float],
    limit: int,
    rng: random.Random,
) -> list[QueueItem]:
    """Best-first per artist, artists drawn at random weighted by their best remaining item.

    `items` must already be sorted best first.
    """
    by_artist: dict[Any, deque[QueueItem]] = {}
    for item in items:
        by_artist.setdefault(item.artist_key or item.item_key, deque()).append(item)
    recent: deque[Any] = deque(maxlen=min(ARTIST_GAP, max(0, len(by_artist) - 1)))
    out: list[QueueItem] = []
    while by_artist and len(out) < limit:
        choices = [a for a in by_artist if a not in recent] or list(by_artist)
        weights = [(metric(by_artist[a][0]) + 1) ** BETA for a in choices]
        artist = rng.choices(choices, weights=weights)[0]
        out.append(by_artist[artist].popleft())
        if not by_artist[artist]:
            del by_artist[artist]
        if recent.maxlen:
            recent.append(artist)
    return out


async def build_queue(
    db: AsyncSession,
    *,
    user_id: int,
    library_id: int,
    sections: list[str],
    kind: Kind,
    pool: Pool,
    order: Order,
    exclude: list[int],
    limit: int,
    tag_id: int | None = None,
    mine: bool = False,
    rng: random.Random | None = None,
) -> list[QueueItem]:
    """The next `limit` items to rate, leaving out `exclude` (already shown this session).
    `mine`: only those in the person's own part of the library."""
    rng = rng or random.Random()  # noqa: S311 - shuffling, not security
    fetch = limit if order == "weighted" else max(CANDIDATES, limit)
    base = _BASE[kind]
    known = ""
    if order == "known":
        # Ranked among all the artist's items, before the pool and what's been shown.
        base = (
            "SELECT b.*, row_number() OVER (PARTITION BY b.artist_key "  # noqa: S608
            f"ORDER BY coalesce(b.score, 0) DESC, b.item_key) AS artist_rank FROM ({base}) b"
        )
        known = "AND artist_rank <= :known_top AND score IS NOT NULL "
    query = text(
        f"SELECT * FROM ({base}) items "  # noqa: S608 - constant SQL fragments
        f"WHERE {_POOLS[pool]} AND NOT (item_key = ANY(:exclude)) {known}"
        f"{_TAG_FILTER if tag_id is not None else ''}{_MINE if mine else ''}"
        f"ORDER BY {_ORDER_SQL[order]} LIMIT :fetch"
    )
    rows = await db.execute(
        query,
        {
            "user_id": user_id,
            "library_id": library_id,
            "sections": sections,
            "exclude": exclude,
            "fetch": fetch,
            "alpha": ALPHA,
            "tag_id": tag_id,
            "known_top": KNOWN_TOP,
        },
    )
    items = [
        QueueItem(
            item_key=r.item_key,
            kind=kind,
            title=r.title,
            artist_key=r.artist_key,
            subtitle=r.subtitle,
            album_title=r.album_title,
            album_item_key=r.album_item_key,
            thumb=r.thumb,
            year=r.year,
            duration_ms=r.duration_ms,
            popularity=r.popularity,
            summary=r.summary,
            critic_rating=r.critic_rating,
            user_rating=r.user_rating,
            plays=int(r.plays or 0),
            popularity_score=r.score,
            popularity_place=None if r.place_filled else r.place,
            listenbrainz_listeners=r.listenbrainz,
        )
        for r in rows.all()
    ]
    if order == "weighted":
        return items
    if order == "plays":
        return interleave(items, lambda i: float(i.plays), limit, rng)
    if order == "obscure":
        return interleave(items, lambda i: 0.0, limit, rng)  # every artist equally likely
    if order == "known":
        # Already in a random order; better-known artists come up a little more often.
        return interleave(items, lambda i: audience(i.popularity_score or 0) ** 0.5, limit, rng)
    return interleave(items, lambda i: audience(i.popularity_score or 0), limit, rng)
