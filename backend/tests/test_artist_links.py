"""Islands and hubs: each artist's links to the library's other artists, by Plex's similar
lists (either way), for Play's home."""

from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy import text

from plekstender.db import get_sessionmaker
from tests.fakes import FakePlex
from tests.test_sync import owner_with_library


async def test_islands_and_hubs(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    # Radiohead lists Portishead (and Muse, not in the library); Portishead lists Massive
    # Attack (not in it either). Secret Band lists Radiohead.
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "INSERT INTO similar_artists (server_id, artist_rating_key, position, name)"
                " SELECT server_id, 102, 0, 'radiohead' FROM artists WHERE rating_key = 102"
            )
        )
        await db.commit()
    url = f"/api/servers/{sid}/library/artist-links"
    hubs = (await owner.get(url, params={"order": "hubs"})).json()
    assert [(a["title"], a["links"]) for a in hubs][0] == ("Radiohead", 2)
    assert sorted((a["title"], a["links"]) for a in hubs) == [
        ("Portishead", 1),
        ("Radiohead", 2),
        ("Secret Band", 1),
    ]
    islands = (await owner.get(url, params={"order": "islands", "limit": 2})).json()
    assert [a["links"] for a in islands] == [1, 1]
    assert "Radiohead" not in [a["title"] for a in islands]
