"""Mix tapes and CDs kept to come back to, songs found for them, and a link to one made from
scratch (no playlist)."""

from __future__ import annotations

import base64
from collections.abc import Iterator

import pytest
from fastapi import FastAPI

from plekstender import origins, sharing
from tests.fakes import CSRF, FakePlex, sample_image, sign_in
from tests.test_sync import connect, owner_with_library, run_queued_syncs

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    yield
    origins.forget()
    sharing.forget_counts()


async def test_mixes_kept_and_found(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/mixes"

    # Songs to put on one: by title, or by their artist, with their lengths.
    found = (await owner.get(f"{base}/search", params={"q": "portishead"})).json()
    assert [s["title"] for s in found] == ["Glory Box"]
    assert found[0]["duration_ms"] is not None
    assert [
        s["title"] for s in (await owner.get(f"{base}/search", params={"q": "lucky"})).json()
    ] == ["Lucky"]

    # Kept from scratch (no playlist), with a picture; then changed.
    look = {"title": "To William", "note": "Listen to Tommy", "paper": "kraft"}
    picture = "data:image/png;base64," + base64.b64encode(sample_image()).decode()
    made = await owner.post(
        base,
        json={"kind": "tape", "look": look, "songs": [304, 300], "picture": picture},
        headers=CSRF,
    )
    assert made.status_code == 201, made.text
    mix = made.json()
    assert (mix["title"], mix["count"], mix["picture"], mix["playlist_id"]) == (
        "To William",
        2,
        True,
        None,
    )
    assert [s["title"] for s in mix["songs"]] == ["Glory Box", "Paranoid Android"]
    pic = await owner.get(f"{base}/{mix['id']}/picture")
    assert pic.status_code == 200 and pic.headers["content-type"] == "image/jpeg"
    changed = await owner.put(
        f"{base}/{mix['id']}",
        json={"kind": "cd", "look": {**look, "title": "For Ana"}, "songs": [300], "picture": ""},
        headers=CSRF,
    )
    assert changed.json()["kind"] == "cd" and changed.json()["picture"] is False
    assert [m["title"] for m in (await owner.get(base)).json()] == ["For Ana"]
    # A song twice, or one that's not there: no.
    twice = await owner.put(
        f"{base}/{mix['id']}", json={"kind": "cd", "look": look, "songs": [300, 300]}, headers=CSRF
    )
    assert twice.status_code == 422
    # Someone else can't see or change it.
    friend, _ = await sign_in(app, plex, "friend-token")
    await connect(friend)
    await run_queued_syncs()
    friend_sid = (await friend.get("/api/servers")).json()[0]["id"]
    assert (await friend.get(f"/api/servers/{friend_sid}/mixes/{mix['id']}")).status_code == 404
    # Thrown away.
    assert (await owner.delete(f"{base}/{mix['id']}", headers=CSRF)).status_code == 204
    assert (await owner.get(base)).json() == []


async def test_a_link_to_a_mix_made_from_scratch(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": None}
    await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    body = {"kind": "tape", "rating_key": 0, "songs": [304], "look": {"title": "To William"}}
    made = await owner.post(f"/api/servers/{sid}/shares", json=body, headers=CSRF)
    assert made.status_code == 201, made.text
