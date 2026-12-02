"""Public links: an admin setting (only with an https address), a link to an album or a song
that anyone can listen to without logging in, within its plays an hour, until it's revoked or
it expires; and nothing else works without logging in."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from plekstender import origins, sharing
from plekstender.db import get_sessionmaker
from plekstender.db.models import ShareLink
from tests.fakes import CSRF, FakePlex, client_for, sign_in
from tests.test_sync import connect, owner_with_library, run_queued_syncs

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    sharing.forget_counts()
    yield
    origins.forget()
    sharing.forget_counts()


async def test_public_links(app: FastAPI, plex: FakePlex) -> None:
    data = bytes(range(256)) * 40
    plex.library.part_files = {300: data, 301: data[:500]}
    owner, sid = await owner_with_library(app, plex)

    # Off, and only possible with an https address.
    status = (await owner.get("/api/sharing")).json()
    assert (status["enabled"], status["can_enable"]) == (False, False)
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": 2000, "plays_per_hour": 2}
    assert (await owner.put("/api/admin/sharing", json=on, headers=CSRF)).status_code == 422
    shared = {"kind": "album", "rating_key": 200, "expiry": "never"}
    url = f"/api/servers/{sid}/shares"
    assert (await owner.post(url, json=shared, headers=CSRF)).status_code == 403
    origins.add("https://music.example.org")
    turned = await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    assert turned.status_code == 200, turned.text
    assert turned.json()["address"] == "https://music.example.org"

    made = await owner.post(url, json=shared, headers=CSRF)
    assert made.status_code == 201, made.text
    link = made.json()
    assert (link["title"], link["subtitle"], link["by"]) == ("OK Computer", "Radiohead", "owner")
    assert len(link["token"]) >= 30

    # Anyone (no login) can listen: what it is, and its songs in ranges.
    stranger = client_for(app)
    page = await stranger.get(f"/api/s/{link['token']}")
    assert page.status_code == 200, page.text
    assert page.headers["x-robots-tag"].startswith("noindex")
    assert [t["title"] for t in page.json()["tracks"]] == ["Paranoid Android", "Karma Police"]
    song = await stranger.get(f"/api/s/{link['token']}/tracks/0/stream")
    assert song.status_code == 200 and song.content == data
    part = await stranger.get(
        f"/api/s/{link['token']}/tracks/0/stream", headers={"Range": "bytes=100-199"}
    )
    assert part.status_code == 206 and part.content == data[100:200]
    assert (await stranger.get(f"/api/s/{link['token']}/tracks/9/stream")).status_code == 404
    # Its plays an hour: two here (a range further on isn't a new play).
    assert (await stranger.get(f"/api/s/{link['token']}/tracks/1/stream")).status_code == 200
    again = await stranger.get(f"/api/s/{link['token']}/tracks/0/stream")
    assert again.status_code == 429
    listed = (await owner.get("/api/shares")).json()
    assert [(x["title"], x["plays"]) for x in listed] == [("OK Computer", 2)]

    # Nothing else works without logging in.
    assert (await stranger.get(f"/api/servers/{sid}/player/tracks/300/stream")).status_code == 401
    assert (await stranger.get("/api/shares")).status_code == 401
    assert (await stranger.get("/api/s/not-a-token")).status_code == 404

    # Someone else can't revoke it; its maker can, and it stops working.
    friend, _ = await sign_in(app, plex, "friend-token")
    await connect(friend)
    await run_queued_syncs()
    assert (await friend.delete(f"/api/shares/{link['id']}", headers=CSRF)).status_code == 404
    assert (await owner.delete(f"/api/shares/{link['id']}", headers=CSRF)).status_code == 204
    assert (await stranger.get(f"/api/s/{link['token']}")).status_code == 404
    assert (await owner.get("/api/shares")).json() == []


async def test_a_link_ends(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "7", "bandwidth_mb": None, "plays_per_hour": None}
    await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    body = {"kind": "song", "rating_key": 304, "expiry": "1"}
    link = (await owner.post(f"/api/servers/{sid}/shares", json=body, headers=CSRF)).json()
    assert link["subtitle"] == "Portishead" and link["expires_at"] is not None
    stranger = client_for(app)
    assert (await stranger.get(f"/api/s/{link['token']}")).json()["tracks"][0][
        "title"
    ] == "Glory Box"
    # Past its day: gone.
    async with get_sessionmaker()() as db:
        past = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
        await db.execute(update(ShareLink).values(expires_at=past))
        await db.commit()
    assert (await stranger.get(f"/api/s/{link['token']}")).status_code == 404
    # And when public links are turned off, none works.
    async with get_sessionmaker()() as db:
        await db.execute(update(ShareLink).values(expires_at=None))
        await db.commit()
    assert (await stranger.get(f"/api/s/{link['token']}")).status_code == 200
    await owner.put("/api/admin/sharing", json={**on, "enabled": False}, headers=CSRF)
    assert (await stranger.get(f"/api/s/{link['token']}")).status_code == 404
