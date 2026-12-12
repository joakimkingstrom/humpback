"""Playlist images: fitting the name, drawing the image, and a server's presets."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image, ImageFont

from humpback.playlists import images
from humpback.playlists.artwork import ArtStyle, fit, render
from tests.fakes import CSRF, FakePlex
from tests.own import COVERS, kept_playlists, owner_with_own_library
from tests.test_discover import picture


@pytest.fixture
def bundled_font(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Any font will do for layout: Pillow's own instead of a Google font."""
    real = ImageFont.truetype

    def truetype(font: Any, size: float = 10, *args: Any, **kwargs: Any) -> Any:
        if isinstance(font, (str, Path)):  # a font file: Pillow's own font instead
            return ImageFont.load_default(size)
        return real(font, size, *args, **kwargs)  # Pillow's own, read from memory

    monkeypatch.setattr(ImageFont, "truetype", truetype)
    return tmp_path / "unused.ttf"


def test_a_short_name_is_big_and_a_long_one_wraps(bundled_font: Path) -> None:
    short = fit(ArtStyle(), "Rock", bundled_font)
    assert (short.lines, short.fits) == (["ROCK"], True)
    assert short.font_px == 200  # as large as "normal" goes
    long = fit(ArtStyle(), "What 1000mods has been playing lately", bundled_font)
    assert long.fits and 2 <= len(long.lines) <= 3
    assert long.font_px < short.font_px


def test_text_size_changes_how_big_a_name_can_get(bundled_font: Path) -> None:
    sizes = [
        fit(ArtStyle(text_size=s), "Rock", bundled_font).font_px
        for s in ("smaller", "normal", "larger")
    ]
    assert sizes == sorted(sizes) and len(set(sizes)) == 3


def test_a_name_too_long_to_read_is_cut_at_a_word(bundled_font: Path) -> None:
    title = "Songs about the sea, the sky, and everything in between that we ever loved and lost"
    result = fit(ArtStyle(text_case="none"), title, bundled_font)
    assert not result.fits
    assert result.font_px == 72  # never smaller than this at 1000 px
    assert len(result.lines) == 3
    assert result.shown.endswith("…")
    assert title.startswith(result.shown.removesuffix("…").rstrip())


@pytest.mark.parametrize(
    "style",
    [
        ArtStyle(background="solid"),
        ArtStyle(background="gradient"),
        ArtStyle(background="radial", position="center", panel=True, tag="Humpback"),
        ArtStyle(background="pattern", pattern="stripes", shadow=False),
        ArtStyle(background="pattern", pattern="dots", position="topleft"),
        ArtStyle(background="pattern", pattern="grid", text_size="larger"),
        ArtStyle(background="pattern", pattern="rings"),
        ArtStyle(background="covers"),
        ArtStyle(background="artist"),  # without a photo: a gradient
    ],
)
def test_every_background_renders(style: ArtStyle, bundled_font: Path) -> None:
    jpeg, result = render(style, "Best of new albums", bundled_font, seed=3, side=300)
    img = Image.open(io.BytesIO(jpeg))
    assert (img.format, img.size) == ("JPEG", (300, 300))
    assert result.fits


def test_seeds_give_another_take(bundled_font: Path) -> None:
    one, _ = render(ArtStyle(), "Rock", bundled_font, seed=1, side=200)
    two, _ = render(ArtStyle(), "Rock", bundled_font, seed=2, side=200)
    again, _ = render(ArtStyle(), "Rock", bundled_font, seed=1, side=200)
    assert one != two and one == again


def test_a_photo_and_covers_are_used(bundled_font: Path) -> None:
    photo = picture("JPEG", (640, 480))
    with_photo, _ = render(ArtStyle(background="artist"), "x", bundled_font, side=200, photo=photo)
    without, _ = render(ArtStyle(background="artist"), "x", bundled_font, side=200)
    assert with_photo != without
    covers, _ = render(
        ArtStyle(background="covers"), "x", bundled_font, side=200, covers=[photo, b"junk"]
    )
    assert Image.open(io.BytesIO(covers)).size == (200, 200)


def test_styles_are_checked() -> None:
    with pytest.raises(ValueError):
        ArtStyle(colors=["#fff", "not a colour", "#000"])
    with pytest.raises(ValueError):
        ArtStyle(font="../../etc/passwd")
    with pytest.raises(ValueError):
        ArtStyle(colors=["#fff"])


pytestmark = pytest.mark.db


async def test_presets(
    app: FastAPI, plex: FakePlex, bundled_font: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def font_file(*_args: Any) -> Path:
        return bundled_font

    monkeypatch.setattr(images, "font_file", font_file)
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/playlist-art/presets"

    # The starter set, the first time: a default for one-click playlists, and one for gigs.
    starters = (await owner.get(url)).json()
    assert [p["name"] for p in starters] == [name for name, *_ in images.STARTERS]
    assert [p["name"] for p in starters if p["is_default"]] == ["Amber night"]
    gigs = next(p for p in starters if p["for_gigs"])
    assert (gigs["name"], gigs["style"]["background"]) == ("Artist photo", "artist")

    # The owner adds, changes, and chooses the default; only offered fonts.
    style = ArtStyle(background="solid", font="Anton", text_size="smaller").model_dump()
    made = await owner.post(url, json={"name": "Mine", "style": style}, headers=CSRF)
    assert made.status_code == 201, made.text
    mine = made.json()
    bad = await owner.put(
        f"{url}/{mine['id']}",
        json={"name": "Mine", "style": {**style, "font": "Comic Sans"}},
        headers=CSRF,
    )
    assert bad.status_code == 422
    renamed = await owner.put(
        f"{url}/{mine['id']}", json={"name": "Ours", "style": style}, headers=CSRF
    )
    assert renamed.json()["name"] == "Ours"
    roles = (
        await owner.put(f"{url}/{mine['id']}/role", json={"role": "default"}, headers=CSRF)
    ).json()
    assert [p["name"] for p in roles if p["is_default"]] == ["Ours"]
    # A default can't be deleted; another can.
    assert (await owner.delete(f"{url}/{mine['id']}", headers=CSRF)).status_code == 409
    amber = next(p for p in roles if p["name"] == "Amber night")
    assert (await owner.delete(f"{url}/{amber['id']}", headers=CSRF)).status_code == 204
    assert "Amber night" not in [p["name"] for p in (await owner.get(url)).json()]

    # A preview: the image, and whether the name fits.
    shown = (
        await owner.post(
            f"/api/libraries/{sid}/playlist-art/preview",
            json={"style": style, "title": "Songs for a long drive", "seed": 2, "size": 240},
            headers=CSRF,
        )
    ).json()
    assert shown["fits"] is True and shown["shown"] == "SONGS FOR A LONG DRIVE"
    head, data = shown["image"].split(",", 1)
    assert head == "data:image/jpeg;base64"
    assert Image.open(io.BytesIO(base64.b64decode(data))).size == (240, 240)


async def test_preview_with_an_artist_photo(
    app: FastAPI, plex: FakePlex, bundled_font: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from humpback.artwork import fetch as fetch_mod
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker
    from humpback.db.instance import set_fanart_api_key

    async def font_file(*_args: Any) -> Path:
        return bundled_font

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(images, "font_file", font_file)
    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    images._fanart.clear()
    mbid = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
    plex.library.items[100]["Guid"] = [{"id": f"mbid://{mbid}"}]
    plex.router.get(f"https://webservice.fanart.tv/v3/music/{mbid}").mock(
        return_value=httpx.Response(200, json={
            "artistthumb": [{"url": "https://assets.fanart.tv/fanart/music/thumb.jpg"}],
            "artistbackground": [{"url": "https://assets.fanart.tv/fanart/music/bg.jpg"}],
        })
    )  # fmt: skip
    plex.router.get(url__startswith="https://assets.fanart.tv/").mock(
        return_value=httpx.Response(200, content=picture("JPEG", (1000, 1000)))
    )
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        await set_fanart_api_key(db, get_settings(), "f" * 32)
        await db.commit()
    shown = (
        await owner.post(
            f"/api/libraries/{sid}/playlist-art/preview",
            json={
                "style": ArtStyle(background="artist").model_dump(),
                "title": "Radiohead pre-gig playlist",
                "artist_key": 100,
                "size": 200,
            },
            headers=CSRF,
        )
    ).json()
    assert shown["photos"] == 2
    # The photos to choose from, with small versions through Humpback.
    photos = (
        await owner.get(
            f"/api/libraries/{sid}/playlist-art/artist-photos", params={"artist_key": 100}
        )
    ).json()
    assert [p["url"] for p in photos] == [
        "https://assets.fanart.tv/fanart/music/thumb.jpg",
        "https://assets.fanart.tv/fanart/music/bg.jpg",
    ]
    small = await owner.get(photos[0]["thumb"])
    assert small.status_code == 200 and small.headers["content-type"] == "image/jpeg"
    elsewhere = await owner.get(
        f"/api/libraries/{sid}/playlist-art/artist-photo",
        params={"url": "https://example.com/x.jpg"},
    )
    assert elsewhere.status_code == 404


async def test_a_playlists_image_is_kept(app: FastAPI, plex: FakePlex) -> None:
    """A new playlist gets the default preset's image, kept when it's built; the same
    image isn't written again; "Make another" (a new seed) is; none leaves it as it was."""
    from humpback.config import get_settings
    from humpback.own_playlists import poster_path
    from tests.test_playlists import run_queued_builds

    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/playlists"
    body: dict[str, Any] = {"name": "Radiohead essentials", "definition": {"artists": [100]}}
    created = (await owner.post(base, json=body, headers=CSRF)).json()
    assert created["art"]["kind"] == "preset"  # the server's default, unless chosen
    [built] = await run_queued_builds()
    assert built.status == "ok", built.error
    file = poster_path(get_settings().data_dir, built.playlist_key)
    jpeg = file.read_bytes()
    assert (await kept_playlists())[built.playlist_key]["pictured"]
    assert Image.open(io.BytesIO(jpeg)).size == (1000, 1000)
    # The playlists page shows the same image, and a few album covers are kept too.
    shown = await owner.get(f"{base}/{created['id']}/image")
    assert shown.status_code == 200 and shown.content == jpeg
    assert built.last_result["covers"]
    assert (await owner.get(f"{base}/9999/image")).status_code == 404

    # Rebuilt unchanged: the image is the same, so it isn't written again.
    written = file.stat().st_mtime_ns
    await owner.post(f"{base}/{created['id']}/build", headers=CSRF)
    await run_queued_builds()
    assert file.stat().st_mtime_ns == written

    # Another take on the preset, or its own colours: a new image.
    body["art"] = {"kind": "preset", "seed": 5, "colors": ["#000000", "#ffffff", "#ff0000"]}
    await owner.put(f"{base}/{created['id']}", json=body, headers=CSRF)
    await run_queued_builds()
    another = file.read_bytes()
    assert another != jpeg

    # None: nothing written.
    body["art"] = {"kind": "none"}
    await owner.put(f"{base}/{created['id']}", json=body, headers=CSRF)
    await run_queued_builds()
    assert file.read_bytes() == another


async def test_an_uploaded_image(app: FastAPI, plex: FakePlex) -> None:
    from tests.test_playlists import run_queued_builds

    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/playlist-art/uploads"
    bad = await owner.post(
        url, content=b"not an image", headers={**CSRF, "content-type": "application/octet-stream"}
    )
    assert bad.status_code == 422
    made = await owner.post(
        url,
        content=picture("PNG", (1200, 800)),
        headers={**CSRF, "content-type": "application/octet-stream"},
    )
    upload_id = made.json()["upload_id"]
    shown = (
        await owner.post(
            f"/api/libraries/{sid}/playlist-art/preview",
            json={
                "style": ArtStyle().model_dump(),
                "title": "Mine",
                "upload": upload_id,
                "name_on_image": False,
                "size": 200,
            },
            headers=CSRF,
        )
    ).json()
    assert shown["image"].startswith("data:image/jpeg;base64,")
    body = {
        "name": "Mine",
        "definition": {"artists": [100]},
        "art": {"kind": "upload", "upload": upload_id, "name_on_upload": False},
    }
    assert (
        await owner.post(f"/api/libraries/{sid}/playlists", json=body, headers=CSRF)
    ).status_code == 201
    [built] = await run_queued_builds()
    assert built.status == "ok"
    assert [p["pictured"] for p in (await kept_playlists()).values()] == [True]
    # Ids are checked.
    wrong = await owner.post(
        f"/api/libraries/{sid}/playlists",
        json={**body, "art": {"kind": "upload", "upload": "../../etc"}},
        headers=CSRF,
    )
    assert wrong.status_code == 422


async def test_unsplash_photos(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Searching Unsplash with the admin's key, telling it when a photo is chosen, and a
    playlist's image made from one (with the name on it)."""
    from humpback.artwork import fetch as fetch_mod
    from tests.test_playlists import run_queued_builds

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    pinged: list[str] = []

    def search(request: httpx.Request) -> httpx.Response:
        if request.headers["Authorization"] != "Client-ID " + "u" * 43:
            return httpx.Response(401)
        return httpx.Response(200, json={"total_pages": 3, "results": [{
            "id": "abc", "alt_description": "a night road",
            "urls": {"small": "https://images.unsplash.com/photo-1?w=400", "regular": "https://images.unsplash.com/photo-1?w=1080"},
            "user": {"name": "A Photographer", "links": {"html": "https://unsplash.com/@someone"}},
            "links": {"html": "https://unsplash.com/photos/abc", "download_location": "https://api.unsplash.com/photos/abc/download?ixid=x"},
        }]})  # fmt: skip

    def download(request: httpx.Request) -> httpx.Response:
        pinged.append(str(request.url))
        return httpx.Response(200, json={"url": "x"})

    plex.router.get("https://api.unsplash.com/search/photos").mock(side_effect=search)
    plex.router.get("https://api.unsplash.com/photos/abc/download").mock(side_effect=download)
    plex.router.get(url__startswith="https://images.unsplash.com/").mock(
        return_value=httpx.Response(200, content=picture("JPEG", (1080, 720)))
    )
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/playlist-art/unsplash"
    # No key yet: nothing to search.
    assert (await owner.get(url, params={"q": "night"})).json() == {
        "configured": False,
        "results": [],
        "pages": 0,
    }
    wrong = await owner.put("/api/admin/unsplash", json={"api_key": "w" * 43}, headers=CSRF)
    assert wrong.status_code == 400
    assert (
        await owner.put("/api/admin/unsplash", json={"api_key": "u" * 43}, headers=CSRF)
    ).json() == {
        "configured": True,
        "source": "settings",
    }
    found = (await owner.get(url, params={"q": "night"})).json()
    [photo] = found["results"]
    assert (found["pages"], photo["photographer"]) == (3, "A Photographer")
    assert (
        photo["page_url"]
        == "https://unsplash.com/photos/abc?utm_source=humpback&utm_medium=referral"
    )
    chosen = await owner.post(
        f"{url}/chosen", json={"download_location": photo["download_location"]}, headers=CSRF
    )
    assert chosen.status_code == 204 and pinged == [
        "https://api.unsplash.com/photos/abc/download?ixid=x"
    ]
    elsewhere = await owner.post(
        f"{url}/chosen", json={"download_location": "https://example.com/x"}, headers=CSRF
    )
    assert elsewhere.status_code == 502

    body = {
        "name": "Night drive",
        "definition": {"artists": [100]},
        "art": {
            "kind": "photo",
            "unsplash": {
                k: photo[k] for k in ("id", "url", "photographer", "photographer_url", "page_url")
            },
        },
    }
    assert (
        await owner.post(f"/api/libraries/{sid}/playlists", json=body, headers=CSRF)
    ).status_code == 201
    [built] = await run_queued_builds()
    assert built.status == "ok"
    assert [p["pictured"] for p in (await kept_playlists()).values()] == [True]


async def test_a_mixs_picture_uses_its_own_albums(
    app: FastAPI, plex: FakePlex, bundled_font: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def font_file(*_args: Any) -> Path:
        return bundled_font

    asked: list[list[str]] = []

    async def album_covers(_client: Any, thumbs: list[str]) -> list[bytes]:
        asked.append(thumbs)
        return [picture("JPEG", (300, 300))]

    monkeypatch.setattr(images, "font_file", font_file)
    monkeypatch.setattr(images, "album_covers", album_covers)
    owner, sid = await owner_with_own_library(app)
    style = ArtStyle(background="covers").model_dump()
    body = {"style": style, "title": "Mix", "size": 240, "name_on_image": False}

    # A mix's tracks: their albums' covers, each once, in the tracks' order.
    made = await owner.post(
        f"/api/libraries/{sid}/playlist-art/preview",
        json={**body, "songs": [303, 300, 301, 302]},
        headers=CSRF,
    )
    assert made.status_code == 200, made.text
    assert asked[-1] == [COVERS[201], COVERS[200]]

    # None (or none known): the library's best-known albums, as before.
    await owner.post(f"/api/libraries/{sid}/playlist-art/preview", json=body, headers=CSRF)
    assert len(asked[-1]) >= 3
