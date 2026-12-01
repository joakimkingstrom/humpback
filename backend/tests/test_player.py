"""The player: songs streamed through Plekstender, with seeking."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from tests.fakes import FakePlex, sign_in
from tests.test_sync import connect, owner_with_library, run_queued_syncs

pytestmark = pytest.mark.db

PLAYER = "test-player-0001"


async def test_stream_with_ranges(app: FastAPI, plex: FakePlex) -> None:
    data = bytes(range(256)) * 40
    plex.library.part_files = {300: data}
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/player/tracks/300/stream"

    whole = await owner.get(url, params={"player": PLAYER})
    assert whole.status_code == 200, whole.text
    assert whole.content == data
    assert whole.headers["content-type"] == "audio/flac"
    assert whole.headers["accept-ranges"] == "bytes"
    assert "srv-owner" not in whole.text  # the token stays on the server

    part = await owner.get(url, params={"player": PLAYER}, headers={"Range": "bytes=1000-1099"})
    assert part.status_code == 206
    assert part.content == data[1000:1100]
    assert part.headers["content-range"] == f"bytes 1000-1099/{len(data)}"

    assert (await owner.get(url)).status_code == 422  # which player?
    assert (await owner.get(url, params={"player": "x"})).status_code == 422
    bad = await owner.get(url, params={"player": PLAYER}, headers={"Range": "lines=1-2"})
    assert bad.status_code == 416
    past = await owner.get(url, params={"player": PLAYER}, headers={"Range": "bytes=99999-"})
    assert past.status_code == 416
    missing = await owner.get(f"/api/servers/{sid}/player/tracks/999/stream?player={PLAYER}")
    assert missing.status_code == 404


async def test_stream_only_what_the_user_can_see(app: FastAPI, plex: FakePlex) -> None:
    plex.library.part_files = {305: b"secret", 304: b"shared"}
    await owner_with_library(app, plex)
    friend, _ = await sign_in(app, plex, "friend-token")
    sid = await connect(friend)
    await run_queued_syncs()
    base = f"/api/servers/{sid}/player/tracks"
    assert (await friend.get(f"{base}/304/stream", params={"player": PLAYER})).status_code == 200
    # Hidden from this user in Plex: not streamed to them either.
    assert (await friend.get(f"{base}/305/stream", params={"player": PLAYER})).status_code == 404
