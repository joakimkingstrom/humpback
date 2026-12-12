"""Spreading what the DJs and the stations pick, so the same few tracks don't keep coming back.

- What you've heard lately (Plex's last play, or a listen in your history) is less likely to be
  picked again: much less for the last couple of days, a little less for the last fortnight.
- Of the tracks that sound most like one, or along a sonic path, one is drawn at random from
  the closest few (closer more likely), not always the very closest: Plex's answers are the same
  each time, so always taking the first would play the same tracks after the same track.
- Popularity leans, rather than decides: a hit with a million listeners isn't picked a hundred
  times as often as an album track.
"""

from __future__ import annotations

import datetime as dt
import math
import random
from collections.abc import Callable, Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import LibraryConnection, UserItemState

RECENT_DAYS = 14
# How likely a track heard this long ago is, against one not heard lately.
HEARD = ((2, 0.08), (7, 0.25), (RECENT_DAYS, 0.55))
CLOSEST = 5  # a "closest" pick is drawn from this many


async def heard_lately(
    db: AsyncSession, us: LibraryConnection, user_id: int, now: dt.datetime | None = None
) -> dict[int, float]:
    """The tracks heard in the last fortnight, each with how likely it is to be picked again
    (against 1 for the rest)."""
    now = now or dt.datetime.now(dt.UTC)
    since = now - dt.timedelta(days=RECENT_DAYS)
    epoch = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)
    last = func.greatest(
        func.coalesce(UserItemState.last_viewed_at, epoch),
        func.coalesce(UserItemState.last_listened_at, epoch),
    )
    rows = await db.execute(
        select(UserItemState.rating_key, last).where(
            UserItemState.user_id == user_id,
            UserItemState.library_id == us.library_id,
            UserItemState.item_type == "track",
            or_(UserItemState.last_viewed_at >= since, UserItemState.last_listened_at >= since),
        )
    )
    out: dict[int, float] = {}
    for key, at in rows.all():
        if at is None:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=dt.UTC)
        days = (now - at).total_seconds() / 86400
        out[key] = next((f for most, f in HEARD if days <= most), 1.0)
    return out


def popularity_weight(popularity: int | None) -> float:
    """How much a track's popularity (Last.fm listeners) counts: by its square root."""
    return math.sqrt((popularity or 0) + 100)


def draw[T](items: Sequence[T], weight: Callable[[T], float], rng: random.Random) -> T | None:
    """One of them, by weight."""
    if not items:
        return None
    weights = [max(weight(i), 1e-6) for i in items]
    return rng.choices(list(items), weights=weights, k=1)[0]


def closest[T](
    items: Sequence[T], n: int, weight: Callable[[T], float], rng: random.Random
) -> list[T]:
    """n of the closest few (items are closest first): the closer more likely, each also by
    `weight`; kept in their order."""
    pool = list(items[: max(CLOSEST, n * 3)])
    if len(pool) <= n:
        return pool
    # A weighted sample without replacement (u^(1/w), highest wins), closer weighing more.
    keyed = sorted(
        (
            (rng.random() ** (1 / max(weight(x) / math.sqrt(i + 1), 1e-6)), i)
            for i, x in enumerate(pool)
        ),
        reverse=True,
    )
    return [pool[i] for i in sorted(i for _, i in keyed[:n])]


def along[T](
    items: Sequence[T], n: int, weight: Callable[[T], float], rng: random.Random
) -> list[T]:
    """n of the items spread along them (in order): one drawn from each of n stretches, not
    always the same points (as `evenly` takes)."""
    if n <= 0 or not items:
        return []
    if n >= len(items):
        return list(items)
    out: list[T] = []
    for i in range(n):
        part = items[round(i * len(items) / n) : round((i + 1) * len(items) / n)]
        pick = draw(part, weight, rng)
        if pick is not None:
            out.append(pick)
    return out
