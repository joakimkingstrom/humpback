"""Running totals of what this server has done for other servers, kept for good: what
can't be counted afterwards because the things themselves come and go.

Counted loosely when several requests land at once (it's for an achievement, not a bill).
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.instance import get_instance_value, put_instance_value

KEY = "network.totals"
GIVEN = "given"  # answers from the source given to other servers, paired or of the open network
PLAYED = "played"  # tracks people here played from libraries paired servers share with them


async def get(db: AsyncSession) -> dict[str, int]:
    kept = await get_instance_value(db, KEY)
    out: dict[str, int] = {}
    if isinstance(kept, dict):
        for name, value in kept.items():
            try:
                out[str(name)] = int(value)
            except TypeError, ValueError:
                continue
    return out


async def add(db: AsyncSession, name: str, count: int) -> None:
    """Add to a total. The caller commits."""
    if count <= 0:
        return
    now = await get(db)
    await put_instance_value(db, KEY, {**now, name: now.get(name, 0) + count})
