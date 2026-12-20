"""Library → Artists says each artist's main genre: of their own genres, the one most of
their albums have too; with none of their own, the one most of their albums have."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select

from humpback.db import get_sessionmaker
from humpback.db.models import ItemTag, Tag
from tests.fakes import FakePlex
from tests.own import owner_with_own_library

pytestmark = pytest.mark.db


async def test_each_artist_has_their_main_genre(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/library/artists"
    async with get_sessionmaker()() as db:
        rock = await db.scalar(select(Tag).where(Tag.library_id == sid, Tag.name == "Rock"))
        assert rock is not None
        # Radiohead is Rock and Alternative, one album each: Rock on the second album too.
        db.add(ItemTag(library_id=sid, item_key=201, tag_id=rock.id))
        # Portishead has no genre of their own: their album's.
        await db.execute(delete(ItemTag).where(ItemTag.library_id == sid, ItemTag.item_key == 101))
        await db.commit()

    found = (await owner.get(base)).json()["items"]
    assert {a["title"]: a["genre"] for a in found} == {
        "Portishead": "Trip Hop",
        "Radiohead": "Rock",
        "Secret Band": "Rock",
    }
    by_country = (await owner.get(base, params={"sort": "country"})).json()["items"]
    assert {a["title"]: a["genre"] for a in by_country}["Radiohead"] == "Rock"
