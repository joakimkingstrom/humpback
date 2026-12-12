"""Per-item listen counts: a user's history (Plex plays + imports) matched to the library.

Stored on `user_item_state.listens` (and, for tracks, the latest as `last_listened_at`), so
rating queues, sorting and playlists can use the whole history, not only the plays Plex has
recorded. Matching is by normalised names:
tracks by title and track or album artist; albums by album title too; artists by name.
Remasters and other releases of a song share its listens.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# The user's listens, an artist scrobbled under another name linked to the library's one
# ("Scrobbled, not in your library") counted as theirs.
_MINE = """
    SELECT coalesce(c.to_key, l.artist_key) AS artist_key, l.album_key, l.track_key,
           l.listened_at
    FROM listens l
    LEFT JOIN scrobbled_artist_choices c
      ON c.user_id = l.user_id AND c.artist_key = l.artist_key AND c.to_key IS NOT NULL
    WHERE l.user_id = :user_id AND l.duplicate_of IS NULL
"""

_GROUPED = f"""
    mine AS ({_MINE}),
    la AS (
        SELECT artist_key, album_key, track_key, count(*) AS n, max(listened_at) AS last_at
        FROM mine
        GROUP BY artist_key, album_key, track_key
    )
"""  # noqa: S608 - constant SQL fragment

_RESET = text(
    "UPDATE user_item_state SET listens = 0, last_listened_at = NULL "
    "WHERE user_id = :user_id AND (listens <> 0 OR last_listened_at IS NOT NULL)"
)

_TRACKS = text(
    f"""
    WITH {_GROUPED},
    lt AS (
        SELECT artist_key, track_key, sum(n) AS n, max(last_at) AS last_at
        FROM la GROUP BY artist_key, track_key
    ),
    counts AS (
        SELECT t.library_id, t.rating_key, sum(lt.n) AS n, max(lt.last_at) AS last_at
        FROM user_item_state s
        JOIN tracks t ON t.library_id = s.library_id AND t.rating_key = s.rating_key
        LEFT JOIN artists ar
          ON ar.library_id = t.library_id AND ar.rating_key = t.artist_rating_key
        JOIN lt ON lt.track_key = t.title_norm AND lt.artist_key IN (t.artist_key, ar.name_key)
        WHERE s.user_id = :user_id AND s.item_type = 'track'
        GROUP BY t.library_id, t.rating_key
    )
    UPDATE user_item_state s SET listens = counts.n, last_listened_at = counts.last_at
    FROM counts
    WHERE s.user_id = :user_id AND s.library_id = counts.library_id
      AND s.rating_key = counts.rating_key
    """  # noqa: S608 - constant SQL fragment
)

_ALBUMS = text(
    f"""
    WITH {_GROUPED},
    counts AS (
        SELECT al.library_id, al.rating_key, sum(la.n) AS n
        FROM user_item_state s
        JOIN albums al ON al.library_id = s.library_id AND al.rating_key = s.rating_key
        JOIN tracks t ON t.library_id = al.library_id AND t.album_rating_key = al.rating_key
        LEFT JOIN artists ar
          ON ar.library_id = al.library_id AND ar.rating_key = al.artist_rating_key
        JOIN la
          ON la.album_key = al.title_norm
         AND la.track_key = t.title_norm
         AND la.artist_key IN (t.artist_key, ar.name_key)
        WHERE s.user_id = :user_id AND s.item_type = 'album'
        GROUP BY al.library_id, al.rating_key
    )
    UPDATE user_item_state s SET listens = counts.n
    FROM counts
    WHERE s.user_id = :user_id AND s.library_id = counts.library_id
      AND s.rating_key = counts.rating_key
    """  # noqa: S608 - constant SQL fragment
)

_ARTISTS = text(
    f"""
    WITH counts AS (
        SELECT ar.library_id, ar.rating_key, l.n
        FROM user_item_state s
        JOIN artists ar ON ar.library_id = s.library_id AND ar.rating_key = s.rating_key
        JOIN (
            SELECT artist_key, count(*) AS n FROM ({_MINE}) mine
            GROUP BY artist_key
        ) l ON l.artist_key = ar.name_key
        WHERE s.user_id = :user_id AND s.item_type = 'artist'
    )
    UPDATE user_item_state s SET listens = counts.n
    FROM counts
    WHERE s.user_id = :user_id AND s.library_id = counts.library_id
      AND s.rating_key = counts.rating_key
    """  # noqa: S608 - constant SQL fragment
)


# Listens without a length (Last.fm, ListenBrainz) take it from the matched library track.
_DURATIONS = text(
    """
    WITH unknown AS (
        SELECT DISTINCT artist_key, track_key FROM listens
        WHERE user_id = :user_id AND duration_ms IS NULL
    ),
    found AS (
        SELECT DISTINCT ON (u.artist_key, u.track_key)
               u.artist_key, u.track_key, t.duration_ms
        FROM unknown u
        JOIN tracks t ON t.title_norm = u.track_key AND t.duration_ms IS NOT NULL
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.library_id = t.library_id AND s.rating_key = t.rating_key
        LEFT JOIN artists ar
          ON ar.library_id = t.library_id AND ar.rating_key = t.artist_rating_key
        WHERE u.artist_key IN (t.artist_key, ar.name_key)
        ORDER BY u.artist_key, u.track_key, t.rating_key
    )
    UPDATE listens l SET duration_ms = found.duration_ms
    FROM found
    WHERE l.user_id = :user_id AND l.duration_ms IS NULL
      AND l.artist_key = found.artist_key AND l.track_key = found.track_key
    """
)


async def refresh_listen_counts(db: AsyncSession, user_id: int) -> None:
    """Recompute a user's listen counts on every server they've synced, and fill in the
    length of listens that have none from the matching library track. Caller commits."""
    params = {"user_id": user_id}
    await db.execute(_RESET, params)
    for statement in (_DURATIONS, _TRACKS, _ALBUMS, _ARTISTS):
        await db.execute(statement, params)
