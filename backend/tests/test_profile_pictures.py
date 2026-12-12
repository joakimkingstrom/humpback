"""Profile pictures: upload, change, take away."""

from __future__ import annotations

import io

import pytest
from fastapi import FastAPI
from PIL import Image

from tests.fakes import CSRF, FakePlex, sample_image
from tests.own import owner_with_own_library

pytestmark = pytest.mark.db


async def test_a_profile_picture(app: FastAPI, plex: FakePlex) -> None:
    owner, _sid = await owner_with_own_library(app)
    me = (await owner.get("/api/auth/me")).json()
    raw = {**CSRF, "content-type": "application/octet-stream"}

    # Not an image: refused, nothing changes.
    bad = await owner.post("/api/auth/me/picture", content=b"not a picture", headers=raw)
    assert bad.status_code == 422
    assert (await owner.get("/api/auth/me")).json()["thumb_url"] == me["thumb_url"]

    # A wide picture: its middle is kept, square.
    done = await owner.post(
        "/api/auth/me/picture", content=sample_image("JPEG", (900, 600)), headers=raw
    )
    assert done.status_code == 200, done.text
    first = done.json()["thumb_url"]
    assert first.startswith(f"/api/auth/users/{me['id']}/picture?v=")
    got = await owner.get(first)
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(got.content)).size == (512, 512)
    assert (await owner.get("/api/auth/me/profile")).json()["thumb_url"] == first

    # Another one (see-through, small): a new address, so no browser shows the old one.
    done = await owner.post("/api/auth/me/picture", content=sample_image("PNG"), headers=raw)
    second = done.json()["thumb_url"]
    assert second != first
    assert Image.open(io.BytesIO((await owner.get(second)).content)).size == (120, 120)

    # Taken away.
    gone = await owner.delete("/api/auth/me/picture", headers=CSRF)
    assert gone.status_code == 200 and gone.json()["thumb_url"] is None
    assert (await owner.get(second)).status_code == 404
