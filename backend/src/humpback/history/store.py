"""Writing listens."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Listen, ListenImport
from humpback.history.duplicates import mark_duplicates
from humpback.history.lastfm import Scrobble
from humpback.sync.parse import normalise_artist, normalise_title


def scrobble_row(user_id: int, import_id: int | None, source: str, s: Scrobble) -> dict[str, Any]:
    return {
        "user_id": user_id,
        "import_id": import_id,
        "source": source,
        "listened_at": s.listened_at,
        "artist_name": s.artist,
        "album_name": s.album,
        "track_name": s.track,
        "artist_key": normalise_artist(s.artist),
        "album_key": normalise_title(s.album) if s.album else None,
        "track_key": normalise_title(s.track),
        "artist_mbid": s.artist_mbid,
        "release_mbid": s.release_mbid,
        "recording_mbid": s.recording_mbid,
    }


async def insert_listens(db: AsyncSession, rows: list[dict[str, Any]]) -> int:
    """Insert listens, skipping ones already stored. Returns how many were new."""
    if not rows:
        return 0
    stmt = (
        insert(Listen)
        .values(rows)
        .on_conflict_do_nothing(constraint="uq_listens_play")
        .returning(Listen.id)
    )
    return len((await db.execute(stmt)).all())


# How far another source's record of a play can be from it: duplicates.py allows the track's
# length and five minutes; a day leaves room to spare.
NEAR = dt.timedelta(days=1)


async def add_listens(db: AsyncSession, user_id: int, rows: list[dict[str, Any]]) -> int:
    """Insert a page of imported listens and mark the duplicates among them and the plays
    around them, in the caller's transaction. Committed together, an imported play is never
    seen before it's been compared with the other sources. Returns how many were new."""
    added = await insert_listens(db, rows)
    if added:
        times = [row["listened_at"] for row in rows]
        await mark_duplicates(db, user_id, min(times) - NEAR, max(times) + NEAR)
    return added


async def stopped_import(db: AsyncSession, job: ListenImport, cancel: bool) -> str:
    """Wind up an import asked to stop: cancelled, the plays it added are removed again (the
    ones it found already there stay; stopped, what it added is kept, each page already compared
    with the other sources as it was stored). What to tell the user. Caller commits."""
    if not cancel:
        return "Stopped. What it imported is kept; resuming carries on from there."
    result = await db.execute(
        delete(Listen).where(Listen.user_id == job.user_id, Listen.import_id == job.id)
    )
    removed = int(getattr(result, "rowcount", 0) or 0)
    job.stats = {**job.stats, "added": 0}
    job.progress = {}
    noun = "scrobble" if removed == 1 else "scrobbles"
    return f"Cancelled: the {removed} {noun} it imported were removed."
