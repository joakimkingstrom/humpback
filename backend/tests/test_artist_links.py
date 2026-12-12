"""Islands and hubs: each artist's links to the library's other artists, by Plex's similar
lists (either way), for Play's home."""

from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy import text

from humpback.db import get_sessionmaker
from tests.fakes import FakePlex
from tests.own import owner_with_own_library
from tests.test_sync import owner_with_library


async def test_islands_and_hubs(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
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
    assert (hubs[0]["title"], hubs[0]["links"]) == ("Radiohead", 2)
    assert sorted((a["title"], a["links"]) for a in hubs) == [
        ("Portishead", 1),
        ("Radiohead", 2),
        ("Secret Band", 1),
    ]
    islands = (await owner.get(url, params={"order": "islands", "limit": 2})).json()
    assert [a["links"] for a in islands] == [1, 1]
    assert "Radiohead" not in [a["title"] for a in islands]


async def test_sonic_neighbours_count_too(app: FastAPI, plex: FakePlex) -> None:
    """Plex's sonic analysis (scanned weekly) links artists as well: Portishead sounds like
    Secret Band, who has no similar list but is now known; a server without sonic analysis
    is given up on after a few."""
    import datetime as dt

    import httpx

    from humpback import sonic
    from humpback.config import get_settings

    owner, sid = await owner_with_library(app, plex)
    plex.library.nearest = {101: [102]}
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        server_id = await db.scalar(text("SELECT server_id FROM user_servers LIMIT 1"))
        assert await sonic.due(db, dt.datetime.now(dt.UTC)) == [server_id]
        assert await sonic.scan(db, http, get_settings(), server_id) == 1
        assert await sonic.due(db, dt.datetime.now(dt.UTC)) == []
    url = f"/api/servers/{sid}/library/artist-links"
    hubs = (await owner.get(url, params={"order": "hubs"})).json()
    assert sorted((a["title"], a["links"]) for a in hubs) == [
        ("Portishead", 2),
        ("Radiohead", 1),
        ("Secret Band", 1),
    ]

    # No sonic analysis: nothing for the first few, so the rest aren't asked about.
    plex.library.nearest = {}
    plex.library.requests.clear()
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        assert await sonic.scan(db, http, get_settings(), server_id) == 0
    hubs = (await owner.get(url, params={"order": "hubs"})).json()
    assert sorted((a["title"], a["links"]) for a in hubs) == [("Portishead", 1), ("Radiohead", 1)]
