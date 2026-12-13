"""Collections: albums, artists or tracks picked by hand, in an order, seen by everyone
using the library and changed by whoever made one or the library's owner
(humpback.own_collections)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.db import get_sessionmaker
from humpback.db.models import Album, Artist
from tests.fakes import CSRF, FakePlex
from tests.own import signed_in
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import HEAD, _keys, _library, _titles

pytestmark = pytest.mark.db


async def _keys_of(model: type[Album] | type[Artist], sid: int) -> dict[str, int]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(select(model.title, model.item_key).where(model.library_id == sid))
        return {title: key for title, key in rows}


async def test_collections_made_changed_played_and_removed(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    base = f"/api/libraries/{mine}/collections"
    albums = await _keys_of(Album, sid)
    artists = await _keys_of(Artist, sid)
    tracks = await _keys(sid)

    # Made of albums: what isn't an album of the library is left out, each album once.
    made = await owner.post(
        base,
        json={
            "title": "  Trip hop and more ",
            "kind": "album",
            "summary": "Rainy days",
            "item_keys": [albums["Dummy"], tracks["Glory Box"], albums["Dummy"], 999_999],
        },
        headers=CSRF,
    )
    assert made.status_code == 201, made.text
    c = made.json()
    assert (c["title"], c["kind"], c["count"], c["mine"]) == ("Trip hop and more", "album", 1, True)
    cid = c["id"]
    added = await owner.post(
        f"{base}/{cid}/items",
        json={"item_keys": [albums["OK Computer"], albums["Dummy"]]},
        headers=CSRF,
    )
    assert added.json()["added"] == 1
    shown = (await owner.get(f"{base}/{cid}")).json()
    assert [i["title"] for i in shown["items"]] == ["Dummy", "OK Computer"]
    assert shown["items"][0]["subtitle"] == "Portishead"

    # Put in another order, renamed: then it plays in that order, album by album.
    put = await owner.patch(
        f"{base}/{cid}",
        json={"title": "Two albums", "item_keys": [albums["OK Computer"], albums["Dummy"]]},
        headers=CSRF,
    )
    assert put.status_code == 200 and put.json()["title"] == "Two albums"
    queue = await owner.post(
        f"/api/libraries/{mine}/player/queues",
        json={"kind": "collection", "key": cid},
        headers=HEAD,
    )
    assert queue.status_code == 200, queue.text
    played = _titles(queue.json())
    assert played[:2] == ["Paranoid Android", "Karma Police"]
    assert set(played[2:]) >= {"Mysterons", "Glory Box"}

    # Of tracks and of artists too.
    of_tracks = await owner.post(
        base,
        json={
            "title": "Two",
            "kind": "track",
            "item_keys": [tracks["Karma Police"], tracks["Glory Box"]],
        },
        headers=CSRF,
    )
    assert of_tracks.json()["count"] == 2
    tid = of_tracks.json()["id"]
    queue = await owner.post(
        f"/api/libraries/{mine}/player/queues",
        json={"kind": "collection", "key": tid},
        headers=HEAD,
    )
    assert _titles(queue.json()) == ["Karma Police", "Glory Box"]
    of_artists = await owner.post(
        base, json={"title": "Bands", "kind": "artist", "item_keys": [artists["Radiohead"]]},
        headers=CSRF,
    )  # fmt: skip
    assert of_artists.json()["count"] == 1
    assert [c["title"] for c in (await owner.get(base)).json()] == ["Bands", "Two", "Two albums"]
    bad = await owner.post(base, json={"title": " ", "kind": "album"}, headers=CSRF)
    assert bad.status_code == 400

    # Everyone using the library sees them; only whoever made one (or the owner) changes it.
    friend = await signed_in(app, "friend", admin=owner)
    theirs = next(
        s["id"] for s in (await friend.get("/api/libraries")).json() if s["kind"] == "own"
    )
    seen = (await friend.get(f"/api/libraries/{theirs}/collections")).json()
    assert {c["title"]: c["mine"] for c in seen} == {
        "Bands": False,
        "Two": False,
        "Two albums": False,
    }
    refused = await friend.patch(
        f"/api/libraries/{theirs}/collections/{cid}", json={"title": "Mine now"}, headers=CSRF
    )
    assert refused.status_code == 403
    assert (
        await friend.delete(f"/api/libraries/{theirs}/collections/{cid}", headers=CSRF)
    ).status_code == 403
    queue = await friend.post(
        f"/api/libraries/{theirs}/player/queues",
        json={"kind": "collection", "key": tid},
        headers=HEAD,
    )
    assert _titles(queue.json()) == ["Karma Police", "Glory Box"]
    their_own = await friend.post(
        f"/api/libraries/{theirs}/collections", json={"title": "Friend's", "kind": "track"},
        headers=CSRF,
    )  # fmt: skip
    fid = their_own.json()["id"]
    assert their_own.json()["mine"] is True
    # The owner can change anyone's.
    assert (
        await owner.patch(f"{base}/{fid}", json={"summary": "Tidied"}, headers=CSRF)
    ).status_code == 200
    # Nothing in it: nothing to play.
    empty = await owner.post(
        f"/api/libraries/{mine}/player/queues",
        json={"kind": "collection", "key": fid},
        headers=HEAD,
    )
    assert empty.status_code == 422

    # Removed: the albums stay in the library.
    assert (await owner.delete(f"{base}/{cid}", headers=CSRF)).status_code == 204
    assert (await owner.get(f"{base}/{cid}")).status_code == 404
    assert await _keys_of(Album, sid) == albums
