"""Bringing over what people have on a Plex library to the library of Plekstender's own: the
one-off step from Plex to standing alone.

Both libraries are in the same tables, so nothing is asked of Plex: the last sync's mirror is
read. A track here is the Plex track with the same file (Plex's path for it, through the
server's folder mapping, is this library's path), or failing that the one track with the same
artist, album and title. Albums and artists follow their tracks.

For each person with both libraries, what they had there comes here: the rating (unless
they've rated it here since), the play and skip counts (the higher of the two) and when it
was last played. Nothing is taken away, here or there, so it can be run again: after a sync
of Plex, or once more files have been read.

The plays themselves need no bringing over: the listening history is one for all sources,
and matches whichever library has the track.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import and_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.db.models import Album, PlexServer, Track, UserItemState
from plekstender.sync.parse import normalise_title

CHUNK = 20000
_COPY = text(
    """
    UPDATE user_item_state o SET
        user_rating = COALESCE(o.user_rating, p.user_rating),
        last_rated_at = CASE WHEN o.user_rating IS NULL THEN p.last_rated_at
                             ELSE o.last_rated_at END,
        view_count = GREATEST(o.view_count, p.view_count),
        skip_count = GREATEST(o.skip_count, p.skip_count),
        last_viewed_at = GREATEST(o.last_viewed_at, p.last_viewed_at)
    FROM unnest(CAST(:theirs AS bigint[]), CAST(:ours AS bigint[])) AS m(theirs, ours)
    JOIN user_item_state p ON p.server_id = :plex AND p.rating_key = m.theirs
    WHERE o.server_id = :own AND o.rating_key = m.ours AND o.user_id = p.user_id
      AND (p.user_rating IS NOT NULL OR p.view_count > 0 OR p.skip_count > 0)
    """
)


async def _tracks(db: AsyncSession, server_id: int) -> list[Any]:
    rows = await db.execute(
        select(
            Track.rating_key,
            Track.file_path,
            Track.artist_key,
            Track.title_norm,
            Album.title,
            Track.album_rating_key,
            Track.artist_rating_key,
        )
        .outerjoin(
            Album,
            and_(Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key),
        )
        .where(Track.server_id == server_id)
    )
    return list(rows.all())


def _named(row: Any) -> tuple[str, str, str]:
    return (row[2] or "", normalise_title(row[4] or ""), row[3] or "")


def pair(plex: PlexServer, theirs: list[Any], ours: list[Any]) -> dict[int, int]:
    """Plex's track → ours: by the file, else by the names where that's one track on each
    side."""
    by_path = {row[1]: row[0] for row in ours if row[1]}
    there, here = plex.plex_path_prefix, plex.local_path_prefix
    pairs: dict[int, int] = {}
    for row in theirs:
        path = row[1]
        if path and there and here and path.startswith(there.rstrip("/") + "/"):
            path = here.rstrip("/") + path[len(there.rstrip("/")) :]
        if path in by_path:
            pairs[row[0]] = by_path[path]
    taken = set(pairs.values())
    names_here = Counter(_named(row) for row in ours)
    names_there = Counter(_named(row) for row in theirs)
    by_name = {_named(row): row[0] for row in ours if row[0] not in taken}
    for row in theirs:
        name = _named(row)
        if row[0] in pairs or not all(name) or names_here[name] != 1 or names_there[name] != 1:
            continue
        if name in by_name:
            pairs[row[0]] = by_name[name]
    return pairs


def _parents(
    pairs: dict[int, int], theirs: list[Any], ours: list[Any], column: int
) -> dict[int, int]:
    """Plex's album (or artist) → ours: the one most of its paired tracks are on."""
    ours_of = {row[0]: row[column] for row in ours}
    votes: dict[int, Counter[int]] = {}
    for row in theirs:
        mine = ours_of.get(pairs.get(row[0], -1))
        if row[column] is not None and mine is not None:
            votes.setdefault(row[column], Counter())[mine] += 1
    return {parent: counted.most_common(1)[0][0] for parent, counted in votes.items()}


async def from_plex(db: AsyncSession, own: PlexServer, plex: PlexServer) -> dict[str, int]:
    """Bring over what people have on `plex`'s library. Returns how much matched and how many
    ratings and play counts came over. The caller commits."""
    theirs, ours = await _tracks(db, plex.id), await _tracks(db, own.id)
    tracks = pair(plex, theirs, ours)
    matched = {
        **tracks,
        **_parents(tracks, theirs, ours, 5),
        **_parents(tracks, theirs, ours, 6),
    }
    before = await _carried(db, own.id)
    keys = list(matched.items())
    for start in range(0, len(keys), CHUNK):
        part = keys[start : start + CHUNK]
        await db.execute(
            _COPY,
            {
                "theirs": [k for k, _ in part],
                "ours": [k for _, k in part],
                "plex": plex.id,
                "own": own.id,
            },
        )
    after = await _carried(db, own.id)
    return {
        "tracks": len(theirs),
        "matched": len(tracks),
        "ratings": after[0] - before[0],
        "played": after[1] - before[1],
    }


async def _carried(db: AsyncSession, server_id: int) -> tuple[int, int]:
    """(ratings, items with plays) on the library, everyone's together."""
    row = (
        await db.execute(
            select(text("count(user_rating)"), text("count(*) FILTER (WHERE view_count > 0)"))
            .select_from(UserItemState)
            .where(UserItemState.server_id == server_id)
        )
    ).one()
    return int(row[0]), int(row[1])
