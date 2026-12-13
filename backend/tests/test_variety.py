"""Spreading what the DJs and the stations pick (humpback.player.variety)."""

from __future__ import annotations

import datetime as dt
import random
from collections import Counter

import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from humpback.db import get_sessionmaker
from humpback.db.models import LibraryConnection, User, UserItemState
from humpback.player.variety import along, closest, draw, heard_lately, popularity_weight
from tests.fakes import FakePlex
from tests.own import owner_with_own_library


def test_not_always_the_closest() -> None:
    rng = random.Random(7)  # noqa: S311 - a test's picks
    items = list(range(10))  # closest first
    firsts = Counter(closest(items, 1, lambda _: 1.0, rng)[0] for _ in range(2000))
    assert set(firsts) == {0, 1, 2, 3, 4}  # (any of the closest five)
    assert firsts[0] > firsts[4]  # (the closer, the likelier)
    two = closest(items, 2, lambda _: 1.0, rng)
    assert len(two) == 2 and two == sorted(two)  # (kept in order)
    # Heard lately: much less likely.
    heard = Counter(
        closest(items, 1, lambda x: 0.08 if x == 0 else 1.0, rng)[0] for _ in range(2000)
    )
    assert heard[0] < firsts[0] / 3


def test_along_a_path_and_by_weight() -> None:
    rng = random.Random(3)  # noqa: S311 - a test's picks
    path = list(range(9))
    picks = [along(path, 3, lambda _: 1.0, rng) for _ in range(300)]
    assert all(len(p) == 3 and p == sorted(p) for p in picks)
    assert all(p[0] < 3 <= p[1] < 6 <= p[2] for p in picks)  # (one from each stretch)
    assert len({tuple(p) for p in picks}) > 5  # (not the same points each time)
    assert along(path, 0, lambda _: 1.0, rng) == []
    assert draw([], lambda _: 1.0, rng) is None
    # A hit leans rather than decides: a million listeners isn't a hundred times a thousand.
    assert popularity_weight(1_000_000) / popularity_weight(1_000) < 40


@pytest.mark.db
async def test_heard_lately(app: FastAPI, plex: FakePlex) -> None:
    await owner_with_own_library(app)
    now = dt.datetime(2026, 12, 4, 12, tzinfo=dt.UTC)
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(select(User.id).where(User.username == "owner"))
        conn = await db.scalar(
            select(LibraryConnection).where(LibraryConnection.user_id == user_id)
        )
        assert conn is not None and user_id is not None
        for key, days in ((300, 1), (301, 5), (302, 10), (303, 40)):
            await db.execute(
                update(UserItemState)
                .where(UserItemState.user_id == user_id, UserItemState.item_key == key)
                .values(last_viewed_at=now - dt.timedelta(days=days))
            )
        await db.execute(
            update(UserItemState)
            .where(UserItemState.user_id == user_id, UserItemState.item_key == 304)
            .values(last_listened_at=now - dt.timedelta(hours=6))
        )
        await db.commit()
        lately = await heard_lately(db, conn, user_id, now=now)
    assert lately[300] < lately[301] < lately[302] < 1
    assert lately[304] == lately[300]  # (a listen in the history counts too)
    assert 303 not in lately  # (over a fortnight ago)
