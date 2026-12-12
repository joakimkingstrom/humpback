"""Your playlists that Humpback doesn't build: listed for Play, and made ones it builds."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from tests.fakes import CSRF, FakePlex
from tests.test_sync import owner_with_library


@pytest.mark.db
async def test_other_playlists(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    lib = plex.library
    lib.playlists[900] = {
        "token": "srv-owner",
        "title": "Road trip",
        "summary": "Long drives",
        "items": [304, 300, 304],
    }
    lib.playlists[901] = {
        "token": "srv-owner",
        "title": "All 5 stars",
        "smart": True,
        "items": [300],
    }
    lib.playlists[902] = {"token": "srv-friend", "title": "Not mine", "items": [300]}
    base = f"/api/libraries/{sid}/playlists"

    listed = (await owner.get(f"{base}/other")).json()
    assert [(p["key"], p["title"], p["smart"], p["tracks"]) for p in listed] == [
        (901, "All 5 stars", True, 1),
        (900, "Road trip", False, 3),
    ]
    assert listed[1]["picture"] == "/playlists/900/composite/1700000000"
    # Its picture comes through the image proxy (a playlist's composite is allowed).
    image = await owner.get(f"/api/libraries/{sid}/image", params={"path": listed[1]["picture"]})
    assert image.status_code != 400

    # A smart one plays as it is; a regular one comes in, the same playlist, in its order.
    smart = await owner.post(f"{base}/other/901/adopt", headers=CSRF)
    assert smart.status_code == 422
    made = await owner.post(f"{base}/other/900/adopt", headers=CSRF)
    assert made.status_code == 201, made.text
    body = made.json()
    assert (body["name"], body["description"], body["playlist_key"], body["status"]) == (
        "Road trip",
        "Long drives",
        900,
        "ok",
    )
    assert body["definition"]["tracks"] == [304, 300]
    assert body["definition"]["order"] == "listed"
    assert body["last_result"]["count"] == 2
    assert lib.playlists[900]["items"] == [304, 300, 304]  # nothing changed in Plex

    # Now it's Humpback's: not listed again, not brought in twice; someone else's: not found.
    assert [p["key"] for p in (await owner.get(f"{base}/other")).json()] == [901]
    assert (await owner.post(f"{base}/other/900/adopt", headers=CSRF)).status_code == 409
    assert (await owner.post(f"{base}/other/902/adopt", headers=CSRF)).status_code == 404
