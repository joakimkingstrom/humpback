"""Spreading what the DJs and the stations pick, so the same few tracks don't keep coming back.

- What you've heard lately (the last play, or a listen in your history) is less likely to be
  picked again: much less for the last couple of days, a little less for the last fortnight.
- Of the tracks that sound most like one, or along a sonic path, one is drawn at random from
  the closest few (closer more likely), not always the very closest: the answers are the same
  each time, so always taking the first would play the same tracks after the same track.
- Popularity leans, rather than decides: a hit with a million listeners isn't picked a hundred
  times as often as an album track.
- The artists of the last tracks heard aren't picked again while there's anything else to
  pick: those of the last twenty, fewer in a library with few artists.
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
# The artists of the last this many tracks heard (the one playing among them) are left out of
# the DJs' picks; in a library with fewer than ten times as many artists, a tenth of its
# artists. Only what was heard in the last day counts, besides the queue's own.
ARTIST_GAP = 20
HEARD_FOR = dt.timedelta(days=1)


async def heard_lately(
    db: AsyncSession, conn: LibraryConnection, user_id: int, now: dt.datetime | None = None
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
        select(UserItemState.item_key, last).where(
            UserItemState.user_id == user_id,
            UserItemState.library_id == conn.library_id,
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


async def heard_last(
    db: AsyncSession, conn: LibraryConnection, user_id: int, n: int, now: dt.datetime | None = None
) -> list[int]:
    """The last `n` tracks heard in the last day, the latest first."""
    if n <= 0:
        return []
    since = (now or dt.datetime.now(dt.UTC)) - HEARD_FOR
    epoch = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)
    last = func.greatest(
        func.coalesce(UserItemState.last_viewed_at, epoch),
        func.coalesce(UserItemState.last_listened_at, epoch),
    )
    rows = await db.scalars(
        select(UserItemState.item_key)
        .where(
            UserItemState.user_id == user_id,
            UserItemState.library_id == conn.library_id,
            UserItemState.item_type == "track",
            last >= since,
        )
        .order_by(last.desc())
        .limit(n)
    )
    return list(rows)


def artist_gap(artists: int) -> int:
    """How many of the last tracks heard keep their artists out of the DJs' picks, in a
    library with this many artists: none with fewer than ten."""
    return min(ARTIST_GAP, artists // 10)


def spaced[T](
    items: Sequence[T], artist: Callable[[T], object], recent: Sequence[object]
) -> tuple[list[T], int]:
    """The items by none of the `recent` artists (those of the last tracks heard, the latest
    first). When that leaves none: by none of the latest half of them, and so on. Also says
    how many of the last tracks counted (0: none)."""
    n = len(recent)
    while n > 0:
        out = set(recent[:n])
        kept = [i for i in items if artist(i) not in out]
        if kept:
            return kept, n
        n //= 2
    return list(items), 0


def popularity_weight(place: float | None) -> float:
    """How much a track's popularity counts among its artist's, by its place there (0 to 100,
    humpback.sync.places): the biggest five times as much as the least, the middle twice."""
    return 0.2 + 0.8 * ((50 if place is None else place) / 100) ** 2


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
