"""Deleting scrobbles: a few hundred thousand at once, so the worker does it, in batches."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Listen, ListenImport
from humpback.history.duplicates import IMPORTED
from humpback.history.listen_counts import refresh_listen_counts

# Scrobbles deleted at a time, each batch committed: a few hundred thousand don't make one
# long transaction.
DELETE_BATCH = 10_000


async def delete_scrobbles(db: AsyncSession, user_id: int, source: str | None) -> int:
    """Delete a user's scrobbles from one source, or all of them, in batches. An imported
    source's imports are forgotten too, so the next import fetches the whole history again.
    Then the play counts are worked out again. Commits. Returns how many were deleted."""
    mine = [Listen.user_id == user_id] + ([Listen.source == source] if source else [])
    deleted = 0
    while True:
        batch = select(Listen.id).where(*mine).limit(DELETE_BATCH).scalar_subquery()
        result = await db.execute(delete(Listen).where(Listen.id.in_(batch)))
        await db.commit()
        count = int(getattr(result, "rowcount", 0) or 0)
        deleted += count
        if count < DELETE_BATCH:
            break
    if source is None or source in IMPORTED:
        forget = delete(ListenImport).where(ListenImport.user_id == user_id)
        if source is not None:
            forget = forget.where(ListenImport.source == source)
        await db.execute(forget)
    await refresh_listen_counts(db, user_id)
    await db.commit()
    return deleted
