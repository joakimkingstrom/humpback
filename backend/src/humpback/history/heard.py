"""Heard so far: the share of the library's songs played (Plex's count or the history's,
which includes imported Last.fm and ListenBrainz scrobbles). Each song once, whatever
versions it has (by artist and title, as Rediscover and the covers lookup count them): heard
when any of them was."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.kept import Kept

# Each count reads every track the person can see (a tenth to a third of a second for a
# large library), and it's asked for on every load of Play's home and by every open tab's
# achievements: under load it was over a third of all the database's work. The numbers move
# slowly (a song heard for the first time), so each person's are kept an hour, in each
# process.
_kept: Kept[tuple[int, int]] = Kept(keep_for=3600.0)


def forget() -> None:
    """(For tests: nothing kept.)"""
    _kept.forget()


_HEARD = """
    SELECT count(*) AS songs, count(*) FILTER (WHERE heard) AS heard
    FROM (
        SELECT bool_or(greatest(coalesce(s.view_count, 0), coalesce(s.listens, 0)) > 0) AS heard
        FROM tracks t
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.library_id = t.library_id AND s.rating_key = t.rating_key
        WHERE {where}
        GROUP BY t.library_id, t.artist_rating_key, t.title_norm
    ) songs
"""


async def heard_so_far(
    db: AsyncSession, user_id: int, library_id: int | None = None, sections: list[str] | None = None
) -> tuple[int, int]:
    """(songs heard, songs) in one server's libraries, or in everything the person can see."""
    key = ("songs", user_id, library_id, tuple(sections or []))
    if (known := _kept.get(key)) is not None:
        return known
    where = "true"
    params: dict[str, Any] = {"user_id": user_id}
    if library_id is not None:
        where = "t.library_id = :library_id AND t.section_key = ANY(:sections)"
        params |= {"library_id": library_id, "sections": sections or []}
    row = (await db.execute(text(_HEARD.format(where=where)), params)).one()
    return _kept.put(key, (int(row.heard), int(row.songs)))


def share(heard: int, songs: int) -> int:
    """Whole per cent, rounded down; 100 only when every song's been heard."""
    if not songs:
        return 0
    return 100 if heard >= songs else 100 * heard // songs


# Artists and albums: heard when any of their tracks was (an artist's own count, or an
# album's, isn't always kept).
_HEARD_ITEMS = """
    SELECT count(*) AS items,
           count(*) FILTER (WHERE EXISTS (
               SELECT 1 FROM tracks t
               JOIN user_item_state ts
                 ON ts.user_id = :user_id AND ts.library_id = t.library_id
                AND ts.rating_key = t.rating_key
               WHERE t.library_id = i.library_id AND t.{link} = i.rating_key
                 AND greatest(coalesce(ts.view_count, 0), coalesce(ts.listens, 0)) > 0
           )) AS heard
    FROM {table} i
    JOIN user_item_state s
      ON s.user_id = :user_id AND s.library_id = i.library_id AND s.rating_key = i.rating_key
    WHERE i.library_id = :library_id AND i.section_key = ANY(:sections)
"""


async def heard_items(
    db: AsyncSession, user_id: int, library_id: int, sections: list[str], kind: str
) -> tuple[int, int]:
    """(heard, all) of the artists or albums you can see: heard when any of their tracks was
    played (Plex's count or the history's, scrobbles included)."""
    table, link = {
        "artist": ("artists", "artist_rating_key"),
        "album": ("albums", "album_rating_key"),
    }[kind]
    key = (kind, user_id, library_id, tuple(sections))
    if (known := _kept.get(key)) is not None:
        return known
    params = {"user_id": user_id, "library_id": library_id, "sections": sections}
    query = text(_HEARD_ITEMS.format(table=table, link=link))
    row = (await db.execute(query, params)).one()
    return _kept.put(key, (int(row.heard), int(row.items)))
