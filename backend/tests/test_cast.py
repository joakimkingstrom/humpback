"""Casting: the admin's Cast app (and the receiver's address to register), a song's signed
links for a Chromecast, and those links working without a login until they run out."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy import text

from plekstender import casting, origins
from plekstender.config import get_settings
from plekstender.db import get_sessionmaker
from tests.fakes import CSRF, FakePlex, client_for
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    yield
    origins.forget()


def test_links_are_signed_and_run_out() -> None:
    settings = get_settings()
    token = casting.sign(settings, 3, 300, now=1000)
    assert casting.verify(settings, token, now=1000 + 60) == (3, 300)
    assert casting.verify(settings, token, now=1000 + casting.LINK_FOR + 1) is None
    us, _key, until, mac = token.split(".")
    assert casting.verify(settings, f"{us}.301.{until}.{mac}", now=1000) is None  # (another song)
    assert casting.verify(settings, "not-a-token", now=1000) is None


async def test_casting(app: FastAPI, plex: FakePlex) -> None:
    plex.library.part_files = {300: b"paranoid android"}
    owner, sid = await owner_with_library(app, plex)

    # By default plekstender.com's receiver (Google's default while it isn't registered);
    # this app's own receiver's address at each https address, for an admin's own.
    origins.add("https://music.example.org")
    cast = (await owner.get("/api/cast")).json()
    assert cast == {
        "app_id": casting.HOSTED_APP_ID,
        "receiver": "plekstender",
        "own_app_id": None,
        "hosted": "https://plekstender.com/cast/receiver.html",
        "hosted_ready": casting.HOSTED_APP_ID is not None,
        "receivers": ["https://music.example.org/cast/receiver.html"],
    }
    bad = await owner.put(
        "/api/admin/cast", json={"receiver": "own", "app_id": "nope"}, headers=CSRF
    )
    assert bad.status_code == 422
    no_id = await owner.put("/api/admin/cast", json={"receiver": "own"}, headers=CSRF)
    assert no_id.status_code == 422
    put = await owner.put(
        "/api/admin/cast", json={"receiver": "own", "app_id": "A1B2C3D4"}, headers=CSRF
    )
    assert put.status_code == 200 and put.json()["app_id"] == "A1B2C3D4"
    # Google's: no app to start; the admin's own id is kept for later.
    google = await owner.put(
        "/api/admin/cast", json={"receiver": "google", "app_id": "A1B2C3D4"}, headers=CSRF
    )
    assert (google.json()["app_id"], google.json()["own_app_id"]) == (None, "A1B2C3D4")
    # Saved before there was a choice: an app id was the admin's own.
    async with get_sessionmaker()() as db:
        await casting.set_settings(db, casting.CastSettings(app_id="0F0F0F0F"))
        await db.execute(
            text("UPDATE instance_settings SET value = value - 'receiver' WHERE key = 'casting'")
        )
        await db.commit()
    assert (await owner.get("/api/cast")).json()["app_id"] == "0F0F0F0F"

    media = await owner.post(
        f"/api/servers/{sid}/cast/media", json={"rating_key": 300}, headers=CSRF
    )
    assert media.status_code == 200, media.text
    links = media.json()
    assert links["url"].startswith("http://testserver/api/cast/s/")
    assert links["content_type"] == "audio/flac"

    # A Chromecast (no login) plays it.
    tv = client_for(app)
    song = await tv.get(links["url"].removeprefix("http://testserver"))
    assert song.status_code == 200 and song.content == b"paranoid android"
    assert (await tv.get("/api/cast/s/3.300.99999999999.forged")).status_code == 404
    # Not someone else's song, nor one that isn't there.
    missing = await owner.post(
        f"/api/servers/{sid}/cast/media", json={"rating_key": 999}, headers=CSRF
    )
    assert missing.status_code == 404
