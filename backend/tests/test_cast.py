"""Casting: the admin's Cast app (and the receiver's address to register), a song's signed
links for a Chromecast, and those links working without a login until they run out."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import text

from humpback import casting, origins
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from tests.fakes import CSRF, FakePlex, client_for
from tests.own import owner_with_own_library
from tests.test_game import audio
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
    conn, _key, until, mac = token.split(".")
    assert casting.verify(settings, f"{conn}.301.{until}.{mac}", now=1000) is None  # (another song)
    assert casting.verify(settings, "not-a-token", now=1000) is None


async def test_casting(app: FastAPI, plex: FakePlex) -> None:
    plex.library.part_files = {300: b"paranoid android"}
    owner, sid = await owner_with_own_library(app)

    # By default plekstender.com's receiver (Google's default while it isn't registered);
    # this app's own receiver's address at each https address, for an admin's own.
    origins.add("https://music.example.org")
    cast = (await owner.get("/api/cast")).json()
    assert cast == {
        "app_id": casting.HOSTED_APP_ID,
        "receiver": "humpback",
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
        f"/api/libraries/{sid}/cast/media", json={"item_key": 300}, headers=CSRF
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
        f"/api/libraries/{sid}/cast/media", json={"item_key": 999}, headers=CSRF
    )
    assert missing.status_code == 404


def test_picture_links_are_signed_and_run_out() -> None:
    settings = get_settings()
    path = "/library/metadata/300/thumb/1700000000"
    token = casting.sign_picture(settings, 3, path, now=1000)
    assert casting.verify_picture(settings, token, now=1000 + 60) == (3, path)
    assert casting.verify_picture(settings, token, now=1000 + casting.LINK_FOR + 1) is None
    conn, until, _coded, mac = token.split(".")
    other = base64.urlsafe_b64encode(b"/library/metadata/301/thumb/1").decode().rstrip("=")
    assert casting.verify_picture(settings, f"{conn}.{until}.{other}.{mac}", now=1000) is None
    # A track's link isn't a picture's, nor the other way round.
    assert casting.verify_picture(settings, casting.sign(settings, 3, 300), now=1000) is None
    assert casting.verify(settings, token, now=1000) is None


async def test_a_games_pictures_for_a_chromecast(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    cover = "/library/metadata/200/thumb/1700000000"
    signed = await owner.post(
        f"/api/libraries/{sid}/cast/pictures",
        json={"paths": [cover, "https://example.com/elsewhere.jpg"]},
        headers=CSRF,
    )
    assert signed.status_code == 200, signed.text
    link, elsewhere = signed.json()["urls"]
    assert link.startswith("http://testserver/api/cast/p/") and elsewhere is None
    too_many = await owner.post(
        f"/api/libraries/{sid}/cast/pictures", json={"paths": [cover] * 65}, headers=CSRF
    )
    assert too_many.status_code == 422

    # A Chromecast (no login) shows it, sized.
    tv = client_for(app)
    picture = await tv.get(link.removeprefix("http://testserver"), params={"size": 600})
    assert picture.status_code == 200, picture.text
    assert picture.headers["content-type"] == "image/jpeg"
    assert picture.headers["access-control-allow-origin"] == "*"
    assert (await tv.get("/api/cast/p/3.99999999999.Zm9v.forged")).status_code == 404


async def test_a_games_clips_for_a_chromecast(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    plex.library.part_files = {300: audio(tmp_path, "a", 2.0, 12.0)}
    owner, sid = await owner_with_own_library(app)
    clip = await owner.post(f"/api/libraries/{sid}/cast/clip", json={"item_key": 300}, headers=CSRF)
    assert clip.status_code == 200, clip.text
    out = clip.json()
    assert out["url"].startswith("http://testserver/api/cast/k/")
    assert 1500 <= out["start_ms"] <= 2000  # just before the music starts at 2 s

    tv = client_for(app)
    played = await tv.get(out["url"].removeprefix("http://testserver"))
    assert played.status_code == 200
    assert played.headers["content-type"] == "audio/mp4" and played.content[4:8] == b"ftyp"
    part = await tv.get(
        out["url"].removeprefix("http://testserver"), headers={"Range": "bytes=0-99"}
    )
    assert part.status_code == 206 and len(part.content) == 100
    assert (await tv.get("/api/cast/k/3.300.99999999999.forged")).status_code == 404
    missing = await owner.post(
        f"/api/libraries/{sid}/cast/clip", json={"item_key": 999}, headers=CSRF
    )
    assert missing.status_code == 404
