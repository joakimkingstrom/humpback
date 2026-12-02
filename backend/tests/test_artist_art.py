"""Play mode's artist pages: an artist's fanart.tv background and HD logo, fetched when first
asked for, kept, and not asked about again for a month."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from plekstender.config import get_settings
from plekstender.db import get_sessionmaker
from plekstender.db.instance import set_fanart_api_key
from plekstender.db.models import Artist
from tests.fakes import FakePlex
from tests.test_discover import FANART, picture
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db

RADIOHEAD = "a74b1b7f-71a5-4011-9441-d0b5e4122711"


async def test_artist_fanart(app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch) -> None:
    from plekstender.artwork import fetch as fetch_mod

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    asked = plex.router.get(f"https://webservice.fanart.tv/v3/music/{RADIOHEAD}").mock(
        return_value=httpx.Response(200, json={
            "artistbackground": [{"url": f"{FANART}/bg-1.jpg", "likes": "1"},
                                 {"url": f"{FANART}/bg-2.jpg", "likes": "7"}],
            "musiclogo": [{"url": f"{FANART}/sd.png", "likes": "5"}],
            "hdmusiclogo": [{"url": f"{FANART}/hd.png", "likes": "0"}],
        })
    )  # fmt: skip
    fetched: list[str] = []

    def image(request: httpx.Request) -> httpx.Response:
        fetched.append(request.url.path.rsplit("/", 1)[-1])
        if request.url.path.endswith(".png"):
            return httpx.Response(200, content=picture("PNG", (800, 310)))
        return httpx.Response(200, content=picture("JPEG", (1920, 1080)))

    plex.router.get(url__startswith=FANART).mock(side_effect=image)

    owner, sid = await owner_with_library(app, plex)
    async with get_sessionmaker()() as db:
        key = await db.scalar(select(Artist.rating_key).where(Artist.title == "Radiohead"))
        await db.execute(update(Artist).where(Artist.title == "Radiohead").values(mbid=RADIOHEAD))
        await db.commit()
    url = f"/api/servers/{sid}/library/artists/{key}/fanart"

    # No fanart.tv key: nothing (and the artist's page knows it, for Play's header).
    assert (await owner.get(f"{url}/background")).status_code == 404
    assert not asked.called
    page = f"/api/servers/{sid}/library/artists/{key}"
    assert (await owner.get(page)).json()["fanart"] == {"background": False, "logo": False}

    async with get_sessionmaker()() as db:
        await set_fanart_api_key(db, get_settings(), "f" * 32)
        await db.commit()
    assert (await owner.get(page)).json()["fanart"] is None  # (not asked yet)
    background = await owner.get(f"{url}/background")
    assert background.status_code == 200, background.text
    assert background.headers["content-type"] == "image/jpeg"
    # The most liked background, and the HD logo before the standard one.
    assert sorted(fetched) == ["bg-2.jpg", "hd.png"]
    logo = await owner.get(f"{url}/logo")
    assert logo.headers["content-type"] == "image/png"
    # Kept: fanart.tv isn't asked again (for a month), and the page knows what's there.
    assert asked.call_count == 1
    assert (await owner.get(page)).json()["fanart"] == {"background": True, "logo": True}
    assert (await owner.get(f"{url}/poster")).status_code == 422
    assert (
        await owner.get(f"/api/servers/{sid}/library/artists/999999/fanart/logo")
    ).status_code == 404


async def test_artists_that_sound_alike(app: FastAPI, plex: FakePlex) -> None:
    """"Sounds like": Plex's sonic neighbours that are artists in the library, closest first
    (none without the analysis)."""
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/library/artists/100/sounds-like"
    assert (await owner.get(url)).json() == []  # (no analysis: Plex says 404)
    plex.library.nearest[100] = [300, 102, 100, 101]  # a track, then artists (itself left out)
    found = (await owner.get(url)).json()
    assert [a["rating_key"] for a in found] == [102, 101]
    assert all(a["name"] for a in found)
