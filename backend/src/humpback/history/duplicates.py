"""Spotting the same play recorded by two sources.

Plexamp plays can also reach Last.fm, and Last.fm history can be copied into ListenBrainz
(by ListenBrainz's own importer or by scrobbling to both). Each play should count once.
Precedence: a Plex listen is kept over the others, then the imported ones in IMPORTED's order.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import TextClause, text
from sqlalchemy.ext.asyncio import AsyncSession


def _pairing(primary: str, others: tuple[str, ...], window: str) -> TextClause:
    """Mark `others` listens that duplicate a `primary` listen of the same song.

    Pairs are matched one-to-one, nearest first, so a song played twice in a row keeps
    both plays. A primary listen may itself be a duplicate (of a Plex play); the other
    listen then points at it and is still skipped by stats.

    The `+ 0` keeps Postgres from planning with the user's id on both sides. Just after an
    import, its statistics say that user has about one listen, so it would compare every
    listen with every other one. This way it looks each one up by user, artist, and track.
    """
    other_sources = ", ".join(f"'{s}'" for s in others)
    return text(
        f"""
        WITH candidates AS (
            SELECT o.id AS other_id, p.id AS primary_id,
                   abs(extract(epoch FROM o.listened_at - p.listened_at)) AS gap
            FROM listens p
            JOIN listens o
              ON o.user_id = p.user_id + 0
             AND o.artist_key = p.artist_key
             AND o.track_key = p.track_key
             AND abs(extract(epoch FROM o.listened_at - p.listened_at)) <= {window}
            WHERE p.user_id = :user_id
              AND p.source = '{primary}'
              AND o.source IN ({other_sources})
              AND o.duplicate_of IS NULL
              AND NOT EXISTS (
                  SELECT 1 FROM listens d
                  WHERE d.duplicate_of = p.id AND d.source IN ({other_sources})
              )
              AND (CAST(:since AS timestamptz) IS NULL OR p.listened_at >= :since)
              AND (CAST(:until AS timestamptz) IS NULL OR p.listened_at <= :until)
        ),
        nearest AS (
            SELECT DISTINCT ON (other_id) other_id, primary_id, gap
            FROM candidates ORDER BY other_id, gap, primary_id
        ),
        pairs AS (
            SELECT DISTINCT ON (primary_id) other_id, primary_id
            FROM nearest ORDER BY primary_id, gap, other_id
        )
        UPDATE listens SET duplicate_of = pairs.primary_id
        FROM pairs WHERE listens.id = pairs.other_id
        """  # noqa: S608 - only constant source names are interpolated
    )


# The sources imported from elsewhere, in the order one is kept over another.
IMPORTED = ("lastfm", "listenbrainz", "librefm", "maloja", "spotify", "applemusic")

_PASSES = (
    # Plex records the end of a play and we store end minus duration; scrobblers record the
    # start. Allow the song's duration + 5 minutes (15 minutes when it's unknown).
    _pairing("plex", IMPORTED, "coalesce(p.duration_ms / 1000, 600) + 300"),
    # A play of a library of our own (its start is known, but the same allowance does).
    _pairing("own", IMPORTED, "coalesce(p.duration_ms / 1000, 600) + 300"),
    # The same play in two services keeps (about) its time: allow 2 minutes.
    *(_pairing(primary, IMPORTED[i + 1 :], "120") for i, primary in enumerate(IMPORTED[:-1])),
)


async def mark_duplicates(
    db: AsyncSession,
    user_id: int,
    since: dt.datetime | None = None,
    until: dt.datetime | None = None,
) -> int:
    """Mark a user's listens that duplicate another source's listen. Returns how many.

    `since` and `until` limit the check to primary listens from and up to those times (e.g.
    just captured, or around a page of imported plays).
    """
    marked = 0
    for statement in _PASSES:
        while True:  # each pass pairs one listen per primary listen; repeat for the rest
            result = await db.execute(
                statement, {"user_id": user_id, "since": since, "until": until}
            )
            count = int(getattr(result, "rowcount", 0) or 0)
            marked += count
            if count == 0:
                break
    return marked
