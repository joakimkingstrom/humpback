"""Heard so far: the share of the library's songs played (Plex's count or the history's,
which includes imported Last.fm and ListenBrainz scrobbles). Each song once, whatever
versions it has (by artist and title, as Rediscover and the covers lookup count them): heard
when any of them was."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_HEARD = """
    SELECT count(*) AS songs, count(*) FILTER (WHERE heard) AS heard
    FROM (
        SELECT bool_or(greatest(coalesce(s.view_count, 0), coalesce(s.listens, 0)) > 0) AS heard
        FROM tracks t
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.server_id = t.server_id AND s.rating_key = t.rating_key
        WHERE {where}
        GROUP BY t.server_id, t.artist_rating_key, t.title_norm
    ) songs
"""


async def heard_so_far(
    db: AsyncSession, user_id: int, server_id: int | None = None, sections: list[str] | None = None
) -> tuple[int, int]:
    """(songs heard, songs) in one server's libraries, or in everything the person can see."""
    where = "true"
    params: dict[str, Any] = {"user_id": user_id}
    if server_id is not None:
        where = "t.server_id = :server_id AND t.section_key = ANY(:sections)"
        params |= {"server_id": server_id, "sections": sections or []}
    row = (await db.execute(text(_HEARD.format(where=where)), params)).one()
    return int(row.heard), int(row.songs)


def share(heard: int, songs: int) -> int:
    """Whole per cent, rounded down; 100 only when every song's been heard."""
    if not songs:
        return 0
    return 100 if heard >= songs else 100 * heard // songs
