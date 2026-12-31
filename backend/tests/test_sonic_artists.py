"""Which artists sound like which, from our own analysis (a library of Humpback's own)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select, update

from humpback import sonic_artists
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import (
    Artist,
    ItemTag,
    Library,
    LibraryConnection,
    SonicImport,
    SonicNeighbour,
    SonicScan,
    SoniversePoint,
    Tag,
)
from tests.fakes import CSRF, FakePlex
from tests.test_sonic_file import _folder, _read, results_file
from tests.test_sonic_region import numbers
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db


def test_an_artists_nearest_are_the_closest_first(tmp_path: Path) -> None:
    numbers(
        tmp_path,
        {
            "a1": [1, 0, 0, 0], "a2": [0.9, 0.1, 0, 0],  # one artist, two tracks
            "b1": [0.8, 0.6, 0, 0],
            "c1": [0, 1, 0, 0],
            "d1": [0, 0, -1, 0], "d2": [-1, 0, 0, 0],  # nothing like the first
        },
    )  # fmt: skip
    tracks = {1: ["a1", "a2"], 2: ["b1"], 3: ["c1"], 4: ["d1", "d2"], 5: ["not analysed"]}
    found = sonic_artists.nearest(tmp_path, tracks)
    assert found[1] == [2, 3]  # (the closest first; never what points the other way)
    assert found[2][0] in (1, 3) and set(found[2]) == {1, 3}
    assert 5 not in found and all(5 not in near for near in found.values())
    assert sonic_artists.nearest(tmp_path, {1: ["a1"]}) == {}


async def test_sounds_like_on_a_library_of_our_own(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    owner, sid = await owner_with_library(app, plex)
    library_id = await _folder()
    path = tmp_path / "sonic.db"
    # Radiohead (100) has 300 and 301, Portishead (101) 304, the third artist (102) 305.
    vectors = {300: [1, 0, 0, 0], 301: [1, 0.1, 0, 0], 304: [0.9, 0.3, 0, 0], 305: [0.2, 1, 0, 0]}
    results_file(path, vectors)
    data_dir = get_settings().data_dir
    assert await _read(path) == {library_id: 4}
    numbers(data_dir, {f"flac-md5:{key:032x}": vector for key, vector in vectors.items()})
    url = f"/api/libraries/{sid}/library/artists/100/sounds-like"
    soniverse = f"/api/libraries/{sid}/soniverse"
    # A Plex server has no analysis of ours to place its artists by.
    assert (await owner.get(soniverse)).json()["state"] == "unavailable"
    async with get_sessionmaker()() as db:
        # A Plex server's are Plex's to say: nothing is worked out for it.
        assert await sonic_artists.scan_due(db, data_dir) == {}
        # (Say it were a library of our own.)
        await db.execute(update(Library).values(kind="own"))
        await db.execute(update(LibraryConnection).values(connection_kind="own"))
        await db.commit()
        assert await sonic_artists.scan_due(db, data_dir) == {library_id: 6}
        links = await db.execute(
            select(
                SonicNeighbour.artist_item_key,
                SonicNeighbour.neighbour_item_key,
                SonicNeighbour.rank,
            ).order_by(SonicNeighbour.artist_item_key, SonicNeighbour.rank)
        )
        assert [tuple(row) for row in links] == [
            (100, 101, 0), (100, 102, 1), (101, 100, 0), (101, 102, 1), (102, 101, 0),
            (102, 100, 1),
        ]  # fmt: skip
        # Not again until the analysis has been read since, and a day has gone by.
        assert await sonic_artists.scan_due(db, data_dir) == {}
        # A library with no soniverse yet (worked out before there was one) gets one at the
        # next look, not a day later; then that's that.
        await db.execute(delete(SoniversePoint))
        await db.commit()
        assert await sonic_artists.scan_due(db, data_dir) == {library_id: 6}
        # So does one placed before the genres came from the tags too.
        await db.execute(update(SoniversePoint).values(genres=None))
        await db.commit()
        assert await sonic_artists.scan_due(db, data_dir) == {library_id: 6}
        assert await sonic_artists.scan_due(db, data_dir) == {}
        later = dt.datetime.now(dt.UTC) + dt.timedelta(days=2)
        assert await sonic_artists.scan_due(db, data_dir, later) == {}
        # A genre corrected in the tags: they move, a day after the last time.
        at = SoniversePoint.artist_item_key == 101
        assert "reggae" not in (await db.scalar(select(SoniversePoint.genres).where(at)) or [])
        tag = Tag(library_id=library_id, kind="genre", name="Roots Reggae")
        db.add(tag)
        await db.flush()
        db.add(ItemTag(library_id=library_id, item_key=101, tag_id=tag.id))
        await db.commit()
        assert await sonic_artists.scan_due(db, data_dir) == {}
        assert await sonic_artists.scan_due(db, data_dir, later) == {library_id: 6}
        assert "reggae" in (await db.scalar(select(SoniversePoint.genres).where(at)) or [])
        assert await sonic_artists.scan_due(db, data_dir, later) == {}
        await db.execute(update(SonicImport).values(imported_at=later))
        await db.commit()
        assert await sonic_artists.scan_due(db, data_dir, later) == {library_id: 6}
        assert (await db.scalar(select(SonicScan.links))) == 6
    # The artist's page: the closest first.
    near = (await owner.get(url)).json()
    assert [a["item_key"] for a in near] == [101, 102]
    assert near[0]["name"] == "Portishead"
    # The soniverse is worked out with them: everybody placed, with who they sound like.
    found = (await owner.get(soniverse)).json()
    assert found["state"] == "ready" and found["made_at"]
    by_key = {a["key"]: a for a in found["artists"]}
    assert set(by_key) == {100, 101, 102}
    assert by_key[101]["name"] == "Portishead" and by_key[101]["tracks"] == 1
    assert by_key[100]["near"] == [101, 102]
    assert len(by_key[100]["p3"]) == 3 and len(by_key[100]["p2"]) == 2
    # Playing them: their tracks.
    played = await owner.post(f"{soniverse}/tracks", json={"artists": [101]}, headers=CSRF)
    assert played.json() == {"item_keys": [304]}
    # What compilations go under is nobody to place: it's left off the map.
    async with get_sessionmaker()() as db:
        named = Artist.library_id == library_id, Artist.item_key == 102
        await db.execute(update(Artist).where(*named).values(title="Various Artists"))
        await db.commit()
    found = (await owner.get(soniverse)).json()
    assert {a["key"] for a in found["artists"]} == {100, 101}
