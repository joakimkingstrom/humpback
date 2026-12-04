"""Autoplay after an album: the artist's next (or previous) album, by release date."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from plekstender.db import get_sessionmaker
from plekstender.db.models import Album
from tests.fakes import FakePlex
from tests.test_sync import owner_with_library


@pytest.mark.db
async def test_the_artists_next_album(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)

    async def neighbour(key: int, direction: str = "next", wrap: bool = False) -> int | None:
        r = await owner.get(
            f"/api/servers/{sid}/player/albums/{key}/neighbour",
            params={"direction": direction, "wrap": str(wrap).lower()},
        )
        return r.json()["rating_key"] if r.status_code == 200 else None

    # Radiohead: OK Computer (21 May 1997), then OKNOTOK (2017); none after, none before.
    assert await neighbour(200) == 201
    assert await neighbour(201, "previous") == 200
    assert await neighbour(201) is None
    assert await neighbour(200, "previous") is None
    # Round again: after the newest, the oldest; before the oldest, the newest.
    assert await neighbour(201, wrap=True) == 200
    assert await neighbour(200, "previous", wrap=True) == 201

    # One in between (a year only: 1 January), and one without a date (left out).
    async with get_sessionmaker()() as db:
        await db.execute(
            update(Album).where(Album.rating_key == 202).values(artist_rating_key=100, year=2000)
        )
        await db.commit()
    assert await neighbour(200) == 202
    assert await neighbour(202) == 201
    assert await neighbour(201, "previous") == 202
    async with get_sessionmaker()() as db:
        await db.execute(update(Album).where(Album.rating_key == 202).values(year=None))
        await db.commit()
    assert await neighbour(200) == 201
    assert await neighbour(202) is None  # (no date: nowhere to go from)
    # An artist's only album: no other to go round to.
    async with get_sessionmaker()() as db:
        await db.execute(update(Album).where(Album.rating_key == 201).values(artist_rating_key=999))
        await db.commit()
    assert await neighbour(200, wrap=True) is None
    assert (
        await owner.get(
            f"/api/servers/{sid}/player/albums/200/neighbour", params={"direction": "sideways"}
        )
    ).status_code == 422
