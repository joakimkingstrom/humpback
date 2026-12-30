"""Derived popularity for albums and artists: the listeners shown with them, by Last.fm. (What
things are compared and sorted by is their score, from every source: humpback.sync.places.)

Plex only has popularity (`ratingCount`, Last.fm listeners) on tracks, so:
- album popularity  = sum of its N most popular tracks (default 3)
- artist popularity = sum of its N most popular *songs* (default 10), where releases of
  the same song (remasters, compilations...) count once, using the most popular release.

Summing the top tracks (rather than all) keeps artists with huge discographies or many
compilations from outranking artists with a few very popular songs. N is set by admins
on the Settings page (see humpback.db.instance.LibrarySettings).
"""

from __future__ import annotations

import asyncio
import bisect
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.instance import LibrarySettings, get_library_settings
from humpback.sync.places import artist_scores, recompute_places

# A track's listeners: Last.fm's own word goes first (humpback.popularity_lastfm).
_LISTENERS_OF = "coalesce(lastfm, popularity)"

# (None where no track has a number any more.)
_ALBUMS = text(
    f"""
    UPDATE albums a SET popularity = s.p
    FROM albums was
    LEFT JOIN (
        SELECT album_item_key, sum(p) AS p
        FROM (
            SELECT album_item_key, {_LISTENERS_OF} AS p,
                   row_number() OVER (PARTITION BY album_item_key
                                      ORDER BY {_LISTENERS_OF} DESC) AS rn
            FROM tracks
            WHERE library_id = :library_id AND {_LISTENERS_OF} IS NOT NULL
        ) ranked
        WHERE rn <= :top_n
        GROUP BY album_item_key
    ) s ON s.album_item_key = was.item_key
    WHERE was.library_id = :library_id
      AND a.library_id = was.library_id AND a.item_key = was.item_key
      AND a.popularity IS DISTINCT FROM s.p
    """  # noqa: S608 - constant SQL fragments, values are bound parameters
)

# Per-artist sum of the top N songs; shared by the update and the settings preview.
_ARTIST_SCORES = f"""
    SELECT artist_item_key, sum(p) AS p
    FROM (
        SELECT artist_item_key, p,
               row_number() OVER (PARTITION BY artist_item_key ORDER BY p DESC) AS rn
        FROM (
            SELECT artist_item_key, title_norm, max({_LISTENERS_OF}) AS p
            FROM tracks
            WHERE library_id = :library_id AND {_LISTENERS_OF} IS NOT NULL
            GROUP BY artist_item_key, title_norm
        ) songs
    ) ranked
    WHERE rn <= :top_n
    GROUP BY artist_item_key
"""  # noqa: S608 - constant SQL fragments

_ARTISTS = text(
    f"""
    UPDATE artists a SET popularity = s.p
    FROM artists was
    LEFT JOIN ({_ARTIST_SCORES}) s ON s.artist_item_key = was.item_key
    WHERE was.library_id = :library_id
      AND a.library_id = was.library_id AND a.item_key = was.item_key
      AND a.popularity IS DISTINCT FROM s.p
    """  # noqa: S608 - constant SQL fragment, values are bound parameters
)

# Plex's album artist for compilations isn't a real artist; it would top every ranking.
VARIOUS_ARTISTS_MBID = "89ad4ac3-39f7-470e-963a-56509c546377"
VARIOUS_ARTISTS_TITLES = ("various artists", "various", "va")

_VISIBLE = text(
    """
    SELECT a.item_key, a.title, a.score
    FROM artists a
    JOIN user_item_state s
      ON s.user_id = :user_id AND s.library_id = a.library_id AND s.item_key = a.item_key
    WHERE a.library_id = :library_id AND a.section_key = ANY(:sections)
      AND lower(btrim(a.title)) <> ALL(:various_titles)
      AND a.mbid IS DISTINCT FROM :various_mbid
    """
)
_LISTENERS = text(
    f"""
    SELECT artist_item_key, title_norm, nullif(max({_LISTENERS_OF}), 0) AS lastfm,
           max(listenbrainz) AS listenbrainz
    FROM tracks
    WHERE library_id = :library_id AND ({_LISTENERS_OF} > 0 OR listenbrainz IS NOT NULL)
    GROUP BY artist_item_key, title_norm
    """  # noqa: S608 - constant SQL fragments
)


@dataclass(frozen=True)
class PreviewRow:
    item_key: int
    title: str
    popularity: int | None
    current_rank: int


async def recompute_popularity(
    db: AsyncSession, library_id: int, settings: LibrarySettings | None = None
) -> None:
    settings = settings or await get_library_settings(db)
    # (First, as it puts what Last.fm says on the tracks, which the sums go by.)
    await recompute_places(db, library_id, settings)
    await db.execute(_ALBUMS, {"library_id": library_id, "top_n": settings.album_top_n})
    await db.execute(_ARTISTS, {"library_id": library_id, "top_n": settings.artist_top_n})


async def preview_artist_ranking(
    db: AsyncSession,
    *,
    user_id: int,
    library_id: int,
    sections: list[str],
    artist_top_n: int,
    limit: int = 20,
) -> list[PreviewRow]:
    visible = (
        await db.execute(
            _VISIBLE,
            {
                "user_id": user_id,
                "library_id": library_id,
                "sections": sections,
                "various_titles": list(VARIOUS_ARTISTS_TITLES),
                "various_mbid": VARIOUS_ARTISTS_MBID,
            },
        )
    ).all()
    songs = (await db.execute(_LISTENERS, {"library_id": library_id})).all()
    scores = await asyncio.to_thread(artist_scores, songs, artist_top_n)
    # (As they're shown: Last.fm's listeners.)
    listeners = await db.execute(
        text(_ARTIST_SCORES), {"library_id": library_id, "top_n": artist_top_n}
    )
    sums: dict[int, Any] = {artist: total for artist, total in listeners.all()}
    now = sorted(-r.score for r in visible if r.score is not None)
    best = sorted((r for r in visible if r.item_key in scores), key=lambda r: r.title)
    best.sort(key=lambda r: -scores[r.item_key])
    return [
        PreviewRow(
            r.item_key,
            r.title,
            int(sums[r.item_key]) if r.item_key in sums else None,
            1 + (bisect.bisect_left(now, -r.score) if r.score is not None else len(now)),
        )
        for r in best[:limit]
    ]
