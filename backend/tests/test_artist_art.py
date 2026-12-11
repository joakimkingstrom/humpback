"""Play mode's artist pages: an artist's fanart.tv background and HD logo, fetched when first
asked for, kept, and not asked about again for a month."""

from __future__ import annotations

import io

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image
from sqlalchemy import select, update

from humpback import artist_art
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.instance import set_fanart_api_key
from humpback.db.models import Artist
from tests.fakes import CSRF, FakePlex
from tests.test_discover import FANART, picture
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db

RADIOHEAD = "a74b1b7f-71a5-4011-9441-d0b5e4122711"


async def test_artist_fanart(app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch) -> None:
    from humpback.artwork import fetch as fetch_mod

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
    assert (await owner.get(page)).json()["fanart"] == {
        "background": False,
        "logo": False,
        "background_chosen": False,
        "version": 0,
    }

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
    seen = (await owner.get(page)).json()["fanart"]
    # (A number for the pictures' addresses, which changes when a picture does.)
    assert seen.pop("version") > 0
    assert seen == {"background": True, "logo": True, "background_chosen": False}
    assert (await owner.get(f"{url}/poster")).status_code == 422
    assert (
        await owner.get(f"/api/servers/{sid}/library/artists/999999/fanart/logo")
    ).status_code == 404


def _logo(clear: bool, shade: int = 0) -> bytes:
    """A PNG logo: with a see-through background, or opaque all over."""
    img = Image.new("RGBA", (800, 310), (shade, shade, shade, 0 if clear else 255))
    img.paste((255, 255, 255, 255), (100, 100, 700, 210))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


async def test_the_owner_chooses_an_artists_logo(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    from humpback.artwork import fetch as fetch_mod

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    plex.router.get(f"https://webservice.fanart.tv/v3/music/{RADIOHEAD}").mock(
        return_value=httpx.Response(200, json={
            "hdmusiclogo": [{"id": "11", "url": f"{FANART}/liked.png", "likes": "9"},
                            {"id": "12", "url": f"{FANART}/other.png", "likes": "2"},
                            {"id": "13", "url": f"{FANART}/opaque.png", "likes": "5"}],
            "musiclogo": [{"id": "x;y", "url": f"{FANART}/odd.png", "likes": "50"}],
            "artistbackground": [{"id": "21", "url": f"{FANART}/back.png", "likes": "3"}],
        })
    )  # fmt: skip
    fetched: list[str] = []

    def image(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        fetched.append(name)
        return httpx.Response(
            200, content=_logo(name != "opaque.png", 40 if "other" in name else 0)
        )

    plex.router.get(url__startswith=FANART).mock(side_effect=image)
    owner, sid = await owner_with_library(app, plex)
    async with get_sessionmaker()() as db:
        key = await db.scalar(select(Artist.rating_key).where(Artist.title == "Radiohead"))
        await db.execute(update(Artist).where(Artist.title == "Radiohead").values(mbid=RADIOHEAD))
        await set_fanart_api_key(db, get_settings(), "f" * 32)
        await db.commit()
    url = f"/api/servers/{sid}/library/artists/{key}/fanart"
    folder = artist_art.folder(get_settings())
    for left in folder.glob(f"{RADIOHEAD}*"):  # (another test's pictures of the same artist)
        left.unlink()

    # By itself: the most liked one.
    first = await owner.get(f"{url}/logo")
    assert first.status_code == 200 and first.headers["cache-control"] == "private, no-cache"
    # To choose from: the see-through ones, most liked first (the opaque one isn't offered,
    # nor one with an id that isn't a number).
    found = (await owner.get(f"{url}/logo/choices")).json()
    assert found == {
        "choices": [{"id": "11", "likes": 9}, {"id": "12", "likes": 2}],
        "chosen": None,
        "note": None,
    }
    small = await owner.get(f"{url}/logo/choices/12")
    assert small.status_code == 200 and small.headers["content-type"] == "image/png"
    assert (await owner.get(f"{url}/logo/choices/13")).status_code == 404
    looked = len(fetched)
    await owner.get(f"{url}/logo/choices")
    assert len(fetched) == looked  # (each is looked at once)

    # Another one chosen: it's the artist's logo from then on, and a look at fanart.tv a
    # month later doesn't put the most liked one back.
    assert (
        await owner.put(f"{url}/logo", json={"id": "13"}, headers=CSRF)
    ).status_code == 422  # (not see-through)
    assert (await owner.put(f"{url}/logo", json={"id": "99"}, headers=CSRF)).status_code == 422
    assert (await owner.put(f"{url}/logo", json={"id": "12"}, headers=CSRF)).status_code == 204
    chosen = await owner.get(f"{url}/logo")
    assert chosen.content != first.content and chosen.headers["etag"] != first.headers["etag"]
    unchanged = await owner.get(f"{url}/logo", headers={"If-None-Match": chosen.headers["etag"]})
    assert unchanged.status_code == 304
    assert (await owner.get(f"{url}/logo/choices")).json()["chosen"] == "12"
    (folder / f"{RADIOHEAD}.checked").unlink()
    assert (await owner.get(f"{url}/logo")).content == chosen.content

    # An upload: only with a see-through background.
    opaque = await owner.post(f"{url}/logo", content=_logo(False), headers=CSRF)
    assert opaque.status_code == 422 and "see-through" in opaque.json()["detail"]
    assert (
        await owner.post(f"{url}/logo", content=b"not a picture", headers=CSRF)
    ).status_code == 422
    assert (
        await owner.post(f"{url}/logo", content=_logo(True, 90), headers=CSRF)
    ).status_code == 204
    assert (await owner.get(f"{url}/logo/choices")).json()["chosen"] == "upload"
    assert (await owner.get(f"{url}/logo")).content != chosen.content

    # The header picture is chosen the same way; any picture will do for it, and a chosen
    # one is said to be, so it comes before the library's own.
    page = f"/api/servers/{sid}/library/artists/{key}"
    assert (await owner.get(page)).json()["fanart"]["background_chosen"] is False
    seen_before = (await owner.get(page)).json()["fanart"]["version"]
    assert (await owner.get(f"{url}/background/choices")).json() == {
        "choices": [{"id": "21", "likes": 3}],
        "chosen": None,
        "note": None,
    }
    assert (
        await owner.post(f"{url}/background", content=_logo(False, 70), headers=CSRF)
    ).status_code == 204
    assert (await owner.get(f"{url}/background/choices")).json()["chosen"] == "upload"
    assert (await owner.get(page)).json()["fanart"]["background_chosen"] is True
    assert (await owner.get(page)).json()["fanart"]["version"] >= seen_before
    assert (
        await owner.put(f"{url}/background", json={"id": "21"}, headers=CSRF)
    ).status_code == 204
    assert (await owner.delete(f"{url}/background", headers=CSRF)).status_code == 204
    assert (await owner.get(f"{url}/logo/choices")).json()["chosen"] == "upload"  # (untouched)

    # And back to the most liked.
    assert (await owner.delete(f"{url}/logo", headers=CSRF)).status_code == 204
    assert (await owner.get(f"{url}/logo")).content == first.content
    assert (await owner.get(f"{url}/logo/choices")).json()["chosen"] is None


async def test_artists_that_sound_alike(app: FastAPI, plex: FakePlex) -> None:
    """Sounds like: Plex's sonic neighbours that are artists in the library, closest first
    (none without the analysis)."""
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/library/artists/100/sounds-like"
    assert (await owner.get(url)).json() == []  # (no analysis: Plex says 404)
    plex.library.nearest[100] = [300, 102, 100, 101]  # a track, then artists (itself left out)
    found = (await owner.get(url)).json()
    assert [a["rating_key"] for a in found] == [102, 101]
    assert all(a["name"] for a in found)
