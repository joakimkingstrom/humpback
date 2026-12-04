"""Plex's own mixes ("Mixes for you", as Plexamp has them): listed, played, kept."""

from __future__ import annotations

import re

import pytest
from fastapi import FastAPI

from tests.fakes import CSRF, FakePlex
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db

PLAYER = {"X-Plekstender-Player": "player-0001"}


async def test_plex_mixes(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)

    got = await owner.get(f"/api/servers/{sid}/player/mixes")
    assert got.status_code == 200, got.text
    mixes = got.json()
    # (Not one whose key isn't a library path.)
    assert [(m["title"], m["key"]) for m in mixes] == [
        ("Radiohead Mix", "/library/metadata/300,301,302"),
        ("Trip Hop Mix", "/library/metadata/304,300"),
    ]
    assert mixes[0]["subtitle"] == "Radiohead, Portishead and more"
    assert mixes[0]["thumb"] == "/library/metadata/9100/composite/1"
    assert mixes[0]["covers"] == []
    # Without a picture the app can show: its albums' covers, one per album, in its order.
    assert mixes[1]["thumb"] is None
    assert mixes[1]["covers"]
    assert len(set(mixes[1]["covers"])) == len(mixes[1]["covers"]) <= 4
    assert all(re.match(r"^/library/metadata/\d+/thumb", c) for c in mixes[1]["covers"])

    # Played as Plexamp plays it: a play queue of its tracks.
    queue = await owner.post(
        f"/api/servers/{sid}/player/queues",
        json={"kind": "mix", "mix": mixes[1]["key"]},
        headers={**CSRF, **PLAYER},
    )
    assert queue.status_code == 200, queue.text
    assert [i["rating_key"] for i in queue.json()["items"]] == [304, 300]

    # Its tracks, in order, to keep it as a playlist.
    tracks = await owner.get(
        f"/api/servers/{sid}/player/mixes/tracks", params={"key": mixes[0]["key"]}
    )
    assert tracks.json() == [300, 301, 302]

    # Not a path outside the library.
    for bad in ("/somewhere/else", "/library/../admin", "http://example.com/x"):
        assert (
            await owner.get(f"/api/servers/{sid}/player/mixes/tracks", params={"key": bad})
        ).status_code == 422
        refused = await owner.post(
            f"/api/servers/{sid}/player/queues",
            json={"kind": "mix", "mix": bad},
            headers={**CSRF, **PLAYER},
        )
        assert refused.status_code == 422
