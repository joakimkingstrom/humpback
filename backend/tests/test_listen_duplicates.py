"""Finding the same play recorded by two sources, for somebody who has just imported."""

from __future__ import annotations

import datetime as dt

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, text

from humpback.db import get_sessionmaker
from humpback.db.models import Listen, User
from humpback.history.duplicates import _PASSES, mark_duplicates

pytestmark = pytest.mark.db

START = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)


def plays(user_id: int, source: str, count: int, seconds: int = 0) -> list[Listen]:
    return [
        Listen(
            user_id=user_id,
            source=source,
            listened_at=START + dt.timedelta(minutes=30 * i, seconds=seconds),
            artist_name=f"Artist {i % 20}",
            track_name=f"Track {i % 200}",
            artist_key=f"artist {i % 20}",
            track_key=f"track {i % 200}",
            duration_ms=200_000,
        )
        for i in range(count)
    ]


async def test_a_new_users_import_looks_plays_up_by_track(app: FastAPI) -> None:
    async with get_sessionmaker()() as db:
        known, new = (User(username=name, plex_token_enc="") for name in ("known", "new"))
        db.add_all([known, new])
        await db.flush()
        db.add_all(plays(known.id, "lastfm", 3000))
        await db.flush()
        # The statistics know one user's plays, and nothing about the other's.
        await db.execute(text("ANALYZE listens"))
        db.add_all([*plays(new.id, "lastfm", 600, 20), *plays(new.id, "own", 300)])
        await db.flush()

        # Matching only by user would compare every play with every other one.
        for statement in _PASSES:
            plan = await db.execute(
                text(f"EXPLAIN {statement.text}"),
                {"user_id": new.id, "since": None, "until": None},
            )
            lines = "\n".join(plan.scalars())
            assert "Join Filter: ((p.artist_key" not in lines, lines
            assert "Join Filter: ((o.artist_key" not in lines, lines

        assert await mark_duplicates(db, new.id) == 300
        marked = await db.execute(
            select(Listen.user_id, Listen.source, func.count())
            .where(Listen.duplicate_of.is_not(None))
            .group_by(Listen.user_id, Listen.source)
        )
        assert [tuple(row) for row in marked] == [(new.id, "lastfm", 300)]
