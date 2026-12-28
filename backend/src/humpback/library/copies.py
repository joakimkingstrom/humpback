"""The same song more than once in the library: which release's copy to play, where the app does
the choosing (a radio, a DJ, MOAR!). The artist's own album, single, or live release first, then
a compilation of theirs, and a various artists album last."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import LibraryConnection
from humpback.federation import shared
from humpback.library.queries import LONG_ENOUGH, VARIOUS

_VARIOUS = (
    "coalesce(lower(ar.title) IN (" + ", ".join(f"'{v}'" for v in sorted(VARIOUS)) + "), false)"
)

# For a track `t`, its album `al`, and the album's artist `ar`:
# whose song it is (on a various artists album, the track's own artist),
WHOSE = f"""coalesce(
    CASE WHEN {_VARIOUS} THEN t.artist_key ELSE nullif(ar.name_key, '') END,
    CAST(t.artist_item_key AS text))"""
# and how far down the list its release is: 0 the artist's own, 1 a compilation of theirs,
# 2 a various artists album.
RELEASE = f"CASE WHEN {_VARIOUS} THEN 2 WHEN al.release_type = 'Compilation' THEN 1 ELSE 0 END"
# The order to choose in: the person's own before a friend's, then by release.
BEST_FIRST = f"t.section_key = '{shared.SECTION}', {RELEASE}"

_JOINS = """
    LEFT JOIN albums al ON al.library_id = t.library_id AND al.item_key = t.album_item_key
    LEFT JOIN artists ar ON ar.library_id = t.library_id AND ar.item_key = t.artist_item_key
"""

_LESSER = f"""
    WITH asked AS (
        SELECT t.item_key, t.artist_key, t.title_norm, t.section_key, {RELEASE} AS release
        FROM tracks t {_JOINS}
        WHERE t.library_id = :library_id AND t.item_key = ANY(:keys)
    )
    SELECT a.item_key FROM asked a
    WHERE a.release > 0 AND EXISTS (
        SELECT 1 FROM tracks t
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.library_id = t.library_id AND s.item_key = t.item_key
        {_JOINS}
        WHERE t.library_id = :library_id AND t.artist_key = a.artist_key
          AND t.title_norm = a.title_norm AND t.section_key = ANY(:sections)
          AND (t.section_key != :shared OR a.section_key = :shared)
          AND {LONG_ENOUGH} AND {RELEASE} < a.release
    )
"""  # noqa: S608 - constant SQL fragments


async def lesser_copies(
    db: AsyncSession, conn: LibraryConnection, user_id: int, keys: Sequence[int]
) -> set[int]:
    """Those of the tracks that are on a compilation while the person has the song on a better
    release (a friend's counts only against another friend's)."""
    if not keys:
        return set()
    rows = await db.scalars(
        text(_LESSER),
        {
            "library_id": conn.library_id,
            "user_id": user_id,
            "keys": list(keys),
            "sections": conn.music_section_keys,
            "shared": shared.SECTION,
        },
    )
    return set(rows)
