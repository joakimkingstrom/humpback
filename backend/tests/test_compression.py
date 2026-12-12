"""Text answers go compressed to a browser that takes it; small ones, music and pictures
go as they are."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from tests.fakes import FakePlex, client_for
from tests.own import COVERS, keep_covers, owner_with_own_library

pytestmark = pytest.mark.db


async def test_json_is_compressed_and_music_is_not(app: FastAPI, plex: FakePlex) -> None:
    plex.library.part_files = {300: bytes(range(256)) * 40}
    owner, sid = await owner_with_own_library(app)
    anyone = client_for(app)

    schema = await anyone.get("/api/openapi.json", headers={"Accept-Encoding": "gzip"})
    assert schema.status_code == 200 and schema.headers["content-encoding"] == "gzip"
    assert "accept-encoding" in schema.headers["vary"].lower()
    assert schema.json()["info"]["title"] == "Humpback"
    # Much smaller on the way than it is.
    assert int(schema.headers["content-length"]) < len(schema.content) / 4

    plain = await anyone.get("/api/openapi.json", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.content == schema.content

    small = await anyone.get("/api/health", headers={"Accept-Encoding": "gzip"})
    assert small.status_code == 200 and "content-encoding" not in small.headers

    song = await owner.get(
        f"/api/libraries/{sid}/player/tracks/300/stream",
        params={"player": "test-player-0001"},
        headers={"Accept-Encoding": "gzip"},
    )
    assert song.status_code == 200 and song.headers["content-type"] == "audio/flac"
    assert "content-encoding" not in song.headers
    assert song.headers["content-length"] == str(256 * 40)

    keep_covers()
    cover = await owner.get(
        f"/api/libraries/{sid}/image",
        params={"path": COVERS[200]},
        headers={"Accept-Encoding": "gzip"},
    )
    assert cover.status_code == 200 and "content-encoding" not in cover.headers
