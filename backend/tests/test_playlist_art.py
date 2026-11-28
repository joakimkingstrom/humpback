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

from plekstender.playlists import images
from plekstender.playlists.artwork import ArtStyle, fit, render
from tests.fakes import CSRF, FakePlex
from tests.test_discover import picture
from tests.test_sync import owner_with_library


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
        ArtStyle(background="radial", position="center", panel=True, tag="Plekstender"),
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
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/playlist-art/presets"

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
            f"/api/servers/{sid}/playlist-art/preview",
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
    from plekstender.artwork import fetch as fetch_mod
    from plekstender.config import get_settings
    from plekstender.db import get_sessionmaker
    from plekstender.db.instance import set_fanart_api_key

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
    owner, sid = await owner_with_library(app, plex)
    async with get_sessionmaker()() as db:
        await set_fanart_api_key(db, get_settings(), "f" * 32)
        await db.commit()
    shown = (
        await owner.post(
            f"/api/servers/{sid}/playlist-art/preview",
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
