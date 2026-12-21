"""Library → Artists, sorted by country: A to Z by the country's name, then by artist name,
artists with no country (yet) last."""

from __future__ import annotations

import datetime as dt

import pytest
from fastapi import FastAPI
from sqlalchemy import text

from humpback.db import get_sessionmaker
from humpback.db.models import ArtistArea
from tests.fakes import FakePlex
from tests.own import owner_with_own_library

pytestmark = pytest.mark.db


async def test_artists_by_country(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/library/artists"
    async with get_sessionmaker()() as db:
        # Portishead: MusicBrainz says Sweden (for the test). Radiohead has Plex's "United
        # Kingdom"; Secret Band isn't known anywhere.
        name_key = await db.scalar(text("SELECT name_key FROM artists WHERE item_key = 101"))
        await db.execute(text("DELETE FROM artist_areas WHERE key = :k"), {"k": f"name:{name_key}"})
        db.add(
            ArtistArea(
                key=f"name:{name_key}", country_code="SE", checked_at=dt.datetime.now(dt.UTC)
            )
        )
        await db.commit()

    everyone = (await owner.get(base, params={"sort": "country"})).json()
    assert [(a["title"], a["country_code"]) for a in everyone["items"]] == [
        ("Portishead", "SE"),  # Sweden
        ("Radiohead", "GB"),  # United Kingdom
        ("Secret Band", None),
    ]
    assert everyone["total"] == 3
    # The other way round: Z to A by country, the unknown ones still last.
    back = (await owner.get(base, params={"sort": "country", "reverse": "true"})).json()
    assert [a["title"] for a in back["items"]] == ["Radiohead", "Portishead", "Secret Band"]
    # A page of it, and a search within it.
    page = (await owner.get(base, params={"sort": "country", "offset": 1, "limit": 1})).json()
    assert [a["title"] for a in page["items"]] == ["Radiohead"]
    assert page["total"] == 3
    found = (await owner.get(base, params={"sort": "country", "q": "head"})).json()
    assert [a["title"] for a in found["items"]] == ["Portishead", "Radiohead"]
    # Other sorts don't say (it costs a lookup).
    plain = (await owner.get(base)).json()
    assert {a["country_code"] for a in plain["items"]} == {None}

    async with get_sessionmaker()() as db:  # areas are kept across tests: leave it clean
        await db.execute(text("DELETE FROM artist_areas WHERE key = :k"), {"k": f"name:{name_key}"})
        await db.commit()
