"""Plex's collections: listed, opened, and played (as Plex plays a collection)."""

from __future__ import annotations

from fastapi import FastAPI

from tests.fakes import FakePlex
from tests.test_player import HEAD
from tests.test_sync import owner_with_library


async def test_collections(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    listed = (await owner.get(f"/api/servers/{sid}/library/collections")).json()
    assert [(c["title"], c["kind"], c["count"]) for c in listed] == [("Summer", "album", 2)]
    key = listed[0]["rating_key"]
    # Its picture (Plex's covers together) comes through the image proxy.
    assert listed[0]["thumb"] == f"/library/collections/{key}/composite/1"
    image = await owner.get(f"/api/servers/{sid}/image", params={"path": listed[0]["thumb"]})
    assert image.status_code != 400

    found = (await owner.get(f"/api/servers/{sid}/library/collections/{key}")).json()
    assert found["collection"]["title"] == "Summer"
    assert [i["rating_key"] for i in found["items"]] == [201, 200]  # (its own order)
    assert all(i["artist_rating_key"] for i in found["items"])  # (the albums' artists)
    # Not a collection: not found.
    assert (await owner.get(f"/api/servers/{sid}/library/collections/200")).status_code == 404

    # Played: its albums' tracks, in its order.
    resp = await owner.post(
        f"/api/servers/{sid}/player/queues", json={"kind": "collection", "key": key}, headers=HEAD
    )
    assert resp.status_code == 200, resp.text
    albums = [i["album_rating_key"] for i in resp.json()["items"]]
    assert albums and albums[0] == 201 and set(albums) == {200, 201}
