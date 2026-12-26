"""Artist artwork: transforms, text logos, the safe fetcher, sources and the editor API."""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from PIL import Image, ImageFont
from sqlalchemy import delete, update

from humpback.artwork import fetch as fetch_mod
from humpback.artwork import folders, service, sources, text
from humpback.artwork.images import ImageError, Transform, apply_transform, open_image, to_png
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Artist, ArtistArtwork, ArtistPictureCount, ArtistPictureVersion
from tests.fakes import CSRF, FakePlex, sample_image
from tests.own import chosen_pictures, connection, owner_with_own_library, signed_in

FANART_KEY = "f" * 32
RADIOHEAD = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
PORTISHEAD = "8f6bd1e4-fbe1-4f50-aa9b-94c450ec0f11"


def pixel_box(img: Image.Image, background: tuple[int, int, int]) -> tuple[int, int, int, int]:
    """Bounding box of pixels that differ from the background."""
    bg = Image.new("RGB", img.size, background)
    from PIL import ImageChops

    box = ImageChops.difference(img.convert("RGB"), bg).getbbox()
    assert box is not None
    return box


# --- images ---------------------------------------------------------------------------------


def test_transform_fits_logo_into_80_percent_of_a_square() -> None:
    logo = open_image(sample_image("PNG", (300, 120)))  # white box 200 x 80 inside
    out = apply_transform(logo, Transform())
    assert out.size == (1000, 1000)
    left, top, right, bottom = pixel_box(out, (0, 0, 0))
    assert right - left == 800  # the visible box is cropped, then fitted to 80%
    assert (left + right) // 2 == 500 and (top + bottom) // 2 == 500


def test_transform_options() -> None:
    logo = open_image(sample_image("PNG", (300, 120)))
    small = apply_transform(logo, Transform(fit=False, zoom=1.0))
    left, _, right, _ = pixel_box(small, (0, 0, 0))
    assert abs((right - left) - 200) <= 1  # zoom 1 = original size
    inverted = apply_transform(logo, Transform(invert=True, background="#ffffff"))
    assert inverted.getpixel((500, 500)) == (0, 0, 0)  # white logo turned black
    assert inverted.getpixel((5, 5)) == (255, 255, 255)
    tinted = apply_transform(logo, Transform(tint="#ff0000"))
    r, g, b = tinted.getpixel((500, 500))  # type: ignore[misc]
    assert r == 255 and g < 200 and b < 200
    with pytest.raises(ValueError):
        Transform(tint="red")


def test_open_image_rejects_non_images() -> None:
    with pytest.raises(ImageError):
        open_image(b"<svg xmlns='http://www.w3.org/2000/svg'/>")
    with pytest.raises(ImageError):
        open_image(b"not an image at all")
    assert open_image(sample_image("JPEG")).format == "JPEG"


def test_text_logo(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    # Any font will do for layout: use Pillow's bundled one instead of a Google font.
    bundled = ImageFont.load_default(400)
    monkeypatch.setattr(text.ImageFont, "truetype", lambda *_a, **_k: bundled)
    spec = text.TextLogo(text="Guns N' Roses", font="Anton", rows=2, case="upper", color="#ff0000")
    img = text.render_text(spec, tmp_path / "unused.ttf")
    assert img.mode == "RGBA"
    assert img.height > img.width / 3  # two lines
    with pytest.raises(ValueError):
        text.TextLogo(text="x", font="../../etc/passwd")


def test_text_logo_with_a_shadow(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    bundled = ImageFont.load_default(400)
    monkeypatch.setattr(text.ImageFont, "truetype", lambda *_a, **_k: bundled)
    plain = text.render_text(text.TextLogo(text="Air", font="Anton"), tmp_path / "x.ttf")
    spec = text.TextLogo(text="Air", font="Anton", shadow=True)
    shaded = text.render_text(spec, tmp_path / "x.ttf")
    # Room for the shadow round it, still see-through at the edges, and dark somewhere.
    assert shaded.width > plain.width and shaded.height > plain.height
    assert shaded.getpixel((0, 0))[3] == 0  # type: ignore[index]
    dark = [p for p in shaded.getdata() if p[3] > 60 and max(p[:3]) < 40]
    assert dark


def _bundled(monkeypatch: pytest.MonkeyPatch) -> None:
    bundled = ImageFont.load_default(400)
    monkeypatch.setattr(text.ImageFont, "truetype", lambda *_a, **_k: bundled)


def test_a_logo_with_an_outline_in_its_own_colour(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    _bundled(monkeypatch)
    spec = text.TextLogo(text="Air", font="Anton", outline=True, outline_color="#ff0000")
    img = text.render_text(spec, tmp_path / "x.ttf")
    plain = text.render_text(text.TextLogo(text="Air", font="Anton"), tmp_path / "x.ttf")
    assert img.width > plain.width
    assert any(p[3] > 200 and p[0] > 200 and p[1] < 40 for p in img.getdata())


def test_an_underlined_logo(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    _bundled(monkeypatch)
    plain = text.render_text(text.TextLogo(text="Air", font="Anton"), tmp_path / "x.ttf")
    under = text.render_text(
        text.TextLogo(text="Air", font="Anton", underline=True), tmp_path / "x.ttf"
    )
    assert under.height > plain.height


@pytest.mark.parametrize("align", ["left", "center", "right"])
def test_lines_are_aligned_as_asked(
    align: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    _bundled(monkeypatch)
    spec = text.TextLogo(text="Godspeed You Black I", font="Anton", rows=2, align=align)  # type: ignore[arg-type]
    img = text.render_text(spec, tmp_path / "x.ttf")
    # The short second line ("Black I"): where its ink starts and ends.
    row = img.crop((0, img.height - 20, img.width, img.height)).getchannel("A").getbbox()
    assert row is not None
    left, right = row[0], img.width - row[2]
    if align == "left":
        assert left < right / 4
    elif align == "right":
        assert right < left / 4
    else:
        assert abs(left - right) < 50


async def test_bold_and_italic_are_the_familys_own(tmp_path: Any) -> None:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        family = request.url.params.get("family", "")
        if request.url.host == "fonts.googleapis.com":
            asked.append(family)
            if ":" in family and "700" in family:
                return httpx.Response(400)
            return httpx.Response(200, text="src: url(https://fonts.gstatic.com/x.ttf)")
        return httpx.Response(200, content=b"font")

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        italic = text.TextLogo(text="Air", font="Raleway", italic=True)
        assert (await text.styled_font(http, tmp_path, italic)).name == "Raleway-400i.ttf"
        bold = text.TextLogo(text="Air", font="Raleway", bold=True, italic=True)
        with pytest.raises(text.NoStyle, match="no bold italic"):
            await text.styled_font(http, tmp_path, bold)
        before = len(asked)
        with pytest.raises(text.NoStyle):
            await text.styled_font(http, tmp_path, bold)
        assert len(asked) == before  # (what it lacks is remembered)
    assert (tmp_path / "Raleway.ttf").exists() and (tmp_path / "Raleway-700i.none").exists()


# --- safe fetcher ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.216.34", True),
        ("2606:2800:220:1::1", True),
        ("127.0.0.1", False),
        ("10.0.0.2", False),
        ("192.168.1.10", False),
        ("169.254.169.254", False),
        ("::1", False),
        ("::ffff:10.0.0.1", False),
        ("fd00::1", False),
        ("0.0.0.0", False),  # noqa: S104
        # A carrier's shared range, which Tailscale's addresses are in, and its own service.
        ("100.64.0.1", False),
        ("100.100.100.100", False),
        ("64:ff9b::a00:1", False),  # (10.0.0.1, through a translator)
        ("64:ff9b::5db8:d822", True),  # (93.184.216.34, through a translator)
        ("224.0.0.1", False),
    ],
)
def test_public_addresses(address: str, public: bool) -> None:
    assert fetch_mod.is_public(address) is public


async def test_fetch_refuses_private_targets_and_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    hosts = {"cdn.example.com": ["93.184.216.34"], "internal.example.com": ["10.0.0.5"]}

    async def resolve(host: str) -> list[str]:
        return hosts.get(host, ["127.0.0.1"])

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    with respx.mock() as router:
        router.get("https://cdn.example.com/logo.png").mock(
            return_value=httpx.Response(200, content=b"png", headers={"content-type": "image/png"})
        )
        router.get("https://cdn.example.com/hop").mock(
            return_value=httpx.Response(302, headers={"location": "https://internal.example.com/x"})
        )
        router.get("https://cdn.example.com/huge").mock(
            return_value=httpx.Response(200, content=b"x" * 2000)
        )
        async with httpx.AsyncClient() as http:
            assert await fetch_mod.fetch(http, "https://cdn.example.com/logo.png") == (
                b"png",
                "image/png",
            )
            for url in (
                "file:///etc/passwd",
                "http://localhost/admin",
                "https://cdn.example.com:8443/logo.png",
                "https://user:pw@cdn.example.com/logo.png",
                "https://cdn.example.com/hop",
            ):
                with pytest.raises(fetch_mod.FetchError):
                    await fetch_mod.fetch(http, url)
            with pytest.raises(fetch_mod.FetchError, match="too large"):
                await fetch_mod.fetch(http, "https://cdn.example.com/huge", max_bytes=1000)


# --- sources --------------------------------------------------------------------------------


def fanart_response(mbid: str) -> dict[str, Any]:
    def logo(n: int, likes: int, lang: str = "en") -> dict[str, Any]:
        return {
            "id": str(500 + n),
            "url": f"https://assets.fanart.tv/fanart/music/{mbid}/logo-{n}.png",
            "likes": str(likes),
            "lang": lang,
        }

    return {"hdmusiclogo": [logo(1, 2), logo(2, 9)], "musiclogo": [logo(3, 9), logo(4, 30)]}


async def test_fanart_logos_are_sorted_by_likes() -> None:
    with respx.mock() as router:
        router.get(f"https://webservice.fanart.tv/v3/music/{RADIOHEAD}").mock(
            return_value=httpx.Response(200, json=fanart_response(RADIOHEAD))
        )
        async with httpx.AsyncClient() as http:
            logos = await sources.fanart_logos(
                http, "https://webservice.fanart.tv/v3", FANART_KEY, RADIOHEAD
            )
    assert [c.url.rsplit("/", 1)[1] for c in logos] == [
        "logo-4.png",  # 30 likes
        "logo-2.png",  # 9 likes, HD before SD
        "logo-3.png",
        "logo-1.png",
    ]
    assert logos[0].thumb_url and "/preview/" in logos[0].thumb_url


async def test_image_search_ranking() -> None:
    shop = "https://shop.redbubble.com/t.jpg"
    logo = "https://logos.example.org/radiohead.png"
    photo = "https://photos.example.org/band.jpg"
    results = [
        {"img_src": shop, "url": "https://www.redbubble.com/x", "title": "Radiohead logo T-shirt"},
        {"img_src": logo, "url": "https://logos.example.org", "title": "Radiohead logo PNG"},
        {"img_src": logo, "url": "https://dup.example.org", "title": "dup"},
        # Watermarked: never shown, whether the picture or its page is there.
        {"img_src": "https://c8.alamy.com/comp/X/radiohead.jpg", "title": "Radiohead logo PNG"},
        {"img_src": "https://cdn.example.org/a.png", "url": "https://www.alamy.com/x"},
        {"img_src": photo, "url": "https://photos.example.org", "resolution": "1200 x 800"},
        # (Bing's way of writing it.)
        {"img_src": "https://wide.example.org/b.jpg", "resolution": "1920\u00d71080"},
    ]
    with respx.mock() as router:
        router.get("http://searxng:8080/search").mock(
            return_value=httpx.Response(200, json={"results": results})
        )
        async with httpx.AsyncClient() as http:
            found = await sources.search_images(http, "http://searxng:8080", "Radiohead logo")
    assert [c.url for c in found] == [
        "https://logos.example.org/radiohead.png",
        "https://photos.example.org/band.jpg",
        "https://wide.example.org/b.jpg",
        "https://shop.redbubble.com/t.jpg",
    ]
    assert (found[1].width, found[1].height) == (1200, 800)
    assert (found[2].width, found[2].height) == (1920, 1080)


@pytest.mark.db
async def test_a_header_search_kept_without_sizes_is_asked_again(app: FastAPI) -> None:
    from humpback.artwork import service
    from humpback.db.models import ImageSearchCache

    async with get_sessionmaker()() as db:
        db.add(ImageSearchCache(query="header:abba band", results=[
            {"url": "https://wide.example.org/b.jpg", "thumb_url": None, "label": None,
             "width": None, "height": None, "extra": {}},
        ]))  # fmt: skip
        await db.commit()
    wide = {"img_src": "https://wide.example.org/b.jpg", "resolution": "1920\u00d71080"}
    with respx.mock() as router:
        asked = router.get("http://searxng:8080/search").mock(
            return_value=httpx.Response(200, json={"results": [wide]})
        )
        async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
            found = await service.cached_search(
                db, http, "http://searxng:8080", "ABBA band", kind="header"
            )
            assert asked.call_count == 1 and found[0].width == 1920
            # (Now kept with its size: not asked again.)
            await service.cached_search(db, http, "http://searxng:8080", "abba band", "header")
            assert asked.call_count == 1


@pytest.mark.db
async def test_a_kept_search_leaves_out_blocked_sites(app: FastAPI) -> None:
    from humpback.artwork import service
    from humpback.db.models import ImageSearchCache

    def found(url: str, label: str) -> dict[str, object]:
        return {"url": url, "thumb_url": None, "label": label, "width": None, "height": None,
                "extra": {}}  # fmt: skip

    async with get_sessionmaker()() as db:
        db.add(ImageSearchCache(query="portishead logo", results=[
            found("https://c8.alamy.com/comp/X/a.jpg", "www.alamy.com"),
            found("https://cdn.example.org/b.png", "www.alamy.com"),
            found("https://logos.example.org/c.png", "logos.example.org"),
        ]))  # fmt: skip
        await db.commit()
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        kept = await service.cached_search(db, http, "http://searxng:8080", "Portishead logo")
    assert [c.url for c in kept] == ["https://logos.example.org/c.png"]


# --- API ------------------------------------------------------------------------------------


@pytest.fixture
def web(plex: FakePlex, monkeypatch: pytest.MonkeyPatch) -> respx.MockRouter:
    """fanart.tv, MusicBrainz and their image hosts, all on public addresses."""

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    monkeypatch.setattr(sources, "MB_INTERVAL", 0)
    router = plex.router
    for mbid in (RADIOHEAD, "a74b1b7f", PORTISHEAD):  # the fake library's MBID is short
        router.get(f"https://webservice.fanart.tv/v3/music/{mbid}").mock(
            return_value=httpx.Response(200, json=fanart_response(mbid))
        )
    router.get(url__regex=r"https://assets\.fanart\.tv/(fanart|preview)/.*").mock(
        return_value=httpx.Response(
            200, content=sample_image("PNG"), headers={"content-type": "image/png"}
        )
    )
    router.get("https://images.example-agent.com/radiohead.jpg").mock(
        return_value=httpx.Response(200, content=sample_image("JPEG"))
    )
    router.get("https://musicbrainz.org/ws/2/artist").mock(
        return_value=httpx.Response(
            200,
            json={
                "artists": [
                    {
                        "id": "11111111-2222-4333-8444-555555555555",
                        "name": "Portishead Tribute",
                        "score": 95,
                    },
                    {"id": PORTISHEAD, "name": "Portishead", "score": 100},
                ]
            },
        )
    )
    return router


async def setup(app: FastAPI, plex: FakePlex) -> tuple[httpx.AsyncClient, int]:
    owner, sid = await owner_with_own_library(app)
    resp = await owner.put("/api/admin/fanart", json={"api_key": FANART_KEY}, headers=CSRF)
    assert resp.status_code == 200, resp.text
    return owner, sid


def jpeg_size(data: bytes) -> tuple[int, int]:
    img = Image.open(io.BytesIO(data))
    assert img.format == "JPEG"
    return img.size


@pytest.mark.db
async def test_artwork_editor_flow(app: FastAPI, plex: FakePlex, web: respx.MockRouter) -> None:
    owner, sid = await setup(app, plex)
    base = f"/api/libraries/{sid}/artwork"

    page = (await owner.get(f"{base}/artists")).json()
    assert [(a["title"], a["status"], a["has_mbid"]) for a in page["items"]] == [
        ("Portishead", "none", False),
        ("Radiohead", "none", True),
        ("Secret Band", "none", False),
    ]
    assert page["counts"] == {"none": 3}

    # fanart.tv, most liked first; thumbnails come through the signed image proxy.
    fanart = (await owner.get(f"{base}/artists/100/candidates", params={"source": "fanart"})).json()
    assert [c["likes"] for c in fanart["candidates"]] == [30, 9, 9, 2]
    thumb = await owner.get(fanart["candidates"][0]["thumb"])
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/png"
    assert (await owner.get(f"{base}/image", params={"t": "forged.123.abc"})).status_code == 502

    # No MBID in the tags: found on MusicBrainz by exact name, and remembered.
    portishead = (
        await owner.get(f"{base}/artists/101/candidates", params={"source": "fanart"})
    ).json()
    assert len(portishead["candidates"]) == 4
    assert (await owner.get(f"{base}/artists")).json()["items"][0]["has_mbid"] is True

    search = (await owner.get(f"{base}/artists/100/candidates", params={"source": "search"})).json()
    assert search["candidates"] == [] and "isn't set up" in search["note"]

    # Preview and apply a fanart logo.
    body = {
        "source": {"kind": "candidate", "token": fanart["candidates"][0]["token"]},
        "transform": {"invert": True, "contrast": 1.2},
    }
    preview = await owner.post(f"{base}/artists/100/preview", json=body, headers=CSRF)
    assert preview.status_code == 200, preview.text
    assert jpeg_size(preview.content) == (1000, 1000)
    applied = await owner.post(f"{base}/artists/100/apply", json=body, headers=CSRF)
    assert applied.status_code == 200, applied.text
    assert (applied.json()["status"], applied.json()["source"]) == ("done", "fanart")
    # Its recipe, with fanart.tv's id: what other servers can be told (humpback.round_art).
    async with get_sessionmaker()() as db:
        row = await db.get(ArtistArtwork, (sid, 100))
        assert row is not None and row.settings["fanart_id"] == "504"
        assert row.settings["transform"]["invert"] is True and "by" not in row.settings
    # The new picture is the artist's, kept here.
    assert applied.json()["thumb"] == (await chosen_pictures("artist"))[100]
    shown = await owner.get(
        f"/api/libraries/{sid}/image", params={"path": applied.json()["thumb"], "size": 1000}
    )
    assert shown.status_code == 200 and jpeg_size(shown.content) == (1000, 1000)
    # Recently changed: the artist just done first.
    changed = (await owner.get(f"{base}/artists", params={"sort": "changed"})).json()["items"]
    assert changed[0]["item_key"] == 100
    # One artist on their own (from their page), as the list has them.
    one = await owner.get(f"{base}/artists/100")
    assert one.status_code == 200, one.text
    assert one.json() == changed[0]
    untouched = (await owner.get(f"{base}/artists/101")).json()
    assert (untouched["title"], untouched["status"], untouched["applied_at"]) == (
        "Portishead",
        "none",
        None,
    )
    assert (await owner.get(f"{base}/artists/999")).status_code == 404

    # Upload your own, or go on from the one it has.
    upload = await owner.post(
        f"{base}/uploads",
        content=sample_image("PNG"),
        headers={**CSRF, "content-type": "image/png"},
    )
    upload_id = upload.json()["upload_id"]
    for source in (
        {"kind": "upload", "upload_id": upload_id},
        {"kind": "current"},
    ):
        resp = await owner.post(
            f"{base}/artists/100/preview", json={"source": source}, headers=CSRF
        )
        assert resp.status_code == 200, (source, resp.text)
    bad = await owner.post(f"{base}/uploads", content=b"%PDF-1.4", headers=CSRF)
    assert bad.status_code == 422

    # Status by hand, and the filter.
    assert (
        await owner.put(f"{base}/artists/102/status", json={"status": "custom"}, headers=CSRF)
    ).status_code == 204
    custom = (await owner.get(f"{base}/artists", params={"status": "custom"})).json()
    assert [a["title"] for a in custom["items"]] == ["Secret Band"]
    assert custom["counts"] == {"none": 1, "done": 1, "custom": 1}

    # Everything still to do, in one go: only "none" changes.
    bulk = await owner.post(f"{base}/artists/bulk-status", json={"status": "done"}, headers=CSRF)
    assert bulk.status_code == 200, bulk.text
    assert bulk.json() == {"changed": 1}
    after = (await owner.get(f"{base}/artists")).json()
    assert after["counts"] == {"done": 2, "custom": 1}
    again = await owner.post(f"{base}/artists/bulk-status", json={"status": "custom"}, headers=CSRF)
    assert again.json() == {"changed": 0}
    refused = await owner.post(f"{base}/artists/bulk-status", json={"status": "none"}, headers=CSRF)
    assert refused.status_code == 422


@pytest.mark.db
async def test_a_picture_made_here_is_locked_and_kept(
    app: FastAPI, plex: FakePlex, web: respx.MockRouter
) -> None:
    owner, sid = await setup(app, plex)
    base = f"/api/libraries/{sid}/artwork"
    # Other servers made round pictures of the least liked logo: it's offered first, with
    # the recipe most of them made.
    made = Transform(white=True, background="#112233").model_dump()
    async with get_sessionmaker()() as db:
        radiohead = await db.get(Artist, (sid, 100))
        assert radiohead is not None and radiohead.mbid
        db.add(
            ArtistPictureCount(
                mbid=radiohead.mbid, kind="round", picture_id="501", servers=3, view=made
            )
        )
        await db.commit()
    fanart = (await owner.get(f"{base}/artists/100/candidates", params={"source": "fanart"})).json()
    first = fanart["candidates"][0]
    assert (first["likes"], first["servers"], first["transform"]) == (2, 3, made)
    assert [c["servers"] for c in fanart["candidates"][1:]] == [0, 0, 0]

    async def save(token: str, invert: bool) -> dict[str, Any]:
        body = {"source": {"kind": "candidate", "token": token}, "transform": {"invert": invert}}
        got = await owner.post(f"{base}/artists/100/apply", json=body, headers=CSRF)
        assert got.status_code == 200, got.text
        return dict(got.json())

    one = await save(first["token"], False)
    two = await save(fanart["candidates"][1]["token"], True)
    assert one["locked"] and two["locked"] and one["thumb"] != two["thumb"]
    assert (await owner.get(f"{base}/artists/100")).json()["locked"] is True
    listed = (await owner.get(f"{base}/artists")).json()["items"]
    assert {a["item_key"]: a["locked"] for a in listed} == {100: True, 101: False, 102: False}

    # Both kept, newest first, with their recipes.
    versions = (await owner.get(f"{base}/artists/100/versions")).json()
    newer, older = versions["versions"]
    assert versions["current"] == newer["id"]
    assert (older["source"], older["transform"]["invert"], older["kept"]) == ("fanart", False, True)
    small = await owner.get(f"{base}/artists/100/versions/{older['id']}", params={"small": True})
    assert small.status_code == 200 and small.headers["content-type"] == "image/jpeg"

    # The older one again: the same picture, locked.
    again = await owner.post(f"{base}/artists/100/versions/{older['id']}/use", headers=CSRF)
    assert again.status_code == 200, again.text
    assert (again.json()["thumb"], again.json()["locked"]) == (one["thumb"], True)

    # Unlocked: the library's picture again (none here), and the versions stay.
    gone = await owner.delete(f"{base}/artists/100/chosen", headers=CSRF)
    assert gone.status_code == 200, gone.text
    assert (gone.json()["locked"], gone.json()["thumb"]) == (False, None)
    assert 100 not in await chosen_pictures("artist")
    versions = (await owner.get(f"{base}/artists/100/versions")).json()
    assert versions["current"] is None and len(versions["versions"]) == 3
    missing = await owner.post(f"{base}/artists/101/versions/{older['id']}/use", headers=CSRF)
    assert missing.status_code == 422


@pytest.mark.db
async def test_an_artist_with_no_picture_gets_the_popular_one(
    app: FastAPI, plex: FakePlex, web: respx.MockRouter
) -> None:
    from humpback import round_art

    settings = get_settings()
    owner, sid = await setup(app, plex)
    base = f"/api/libraries/{sid}/artwork"
    made = Transform(white=True).model_dump()
    async with get_sessionmaker()() as db:
        radiohead = await db.get(Artist, (sid, 100))
        assert radiohead is not None and radiohead.mbid and radiohead.thumb is None
        mbid = radiohead.mbid
        db.add(ArtistPictureCount(mbid=mbid, kind="round", picture_id="501", servers=3, view=made))
        db.add(ArtistPictureCount(mbid=mbid, kind="round", picture_id="502", servers=1, view=None))
        await db.commit()

    async def fill() -> int:
        async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
            return await round_art.fill(db, http, settings)

    async def radiohead_now() -> dict[str, Any]:
        return dict((await owner.get(f"{base}/artists/100")).json())

    # Picked by itself: the most made recipe; not locked. Once is enough.
    assert await fill() == 1
    now = await radiohead_now()
    assert now["thumb"] and now["picked"] and not now["locked"]
    assert json.loads(round_art._note(settings, mbid).read_text())["id"] == "501"
    assert await fill() == 0

    # Made here: locked, and what was picked goes.
    fanart = (await owner.get(f"{base}/artists/100/candidates", params={"source": "fanart"})).json()
    body = {"source": {"kind": "candidate", "token": fanart["candidates"][0]["token"]}}
    chosen = (await owner.post(f"{base}/artists/100/apply", json=body, headers=CSRF)).json()
    assert chosen["locked"] and not chosen["picked"]
    assert await fill() == 0
    assert (await radiohead_now())["thumb"] == chosen["thumb"]

    # Unlocked: picked by itself again.
    await owner.delete(f"{base}/artists/100/chosen", headers=CSRF)
    assert await fill() == 1
    assert (await radiohead_now())["picked"] is True

    # Random popular: kept, until it's picked again for the artist.
    await owner.put("/api/own-library/picture-pick", json={"pick": "random"}, headers=CSRF)
    await fill()
    assert await fill() == 0
    ids = set()
    for _ in range(20):
        again = await owner.post(f"{base}/artists/100/pick-again", headers=CSRF)
        assert again.status_code == 200 and again.json()["picked"], again.text
        ids.add(json.loads(round_art._note(settings, mbid).read_text())["id"])
    assert ids == {"501", "502"}
    assert await fill() == 0


def test_which_recipe_is_picked() -> None:
    from humpback import round_art

    now = dt.datetime(2026, 12, 13, tzinfo=dt.UTC)
    counts = [("1", 2, None), ("2", 5, {"a": 1}), ("3", 2, None)]
    assert round_art._wanted(counts, "popular", None, now) == ("2", {"a": 1})
    assert (
        round_art._wanted(counts, "popular", {"id": "2", "transform": {"a": 1}, "at": now}, now)
        is None
    )
    # (The recipe most made changed: made again.)
    assert round_art._wanted(counts, "popular", {"id": "2", "transform": None, "at": now}, now) == (
        "2",
        {"a": 1},
    )
    wanted = round_art._wanted
    day = dt.timedelta(days=1)
    # Random popular: kept until it's picked again, for the artist (no note) or the library.
    kept = {"id": "9", "transform": None, "pick": "random", "at": now - dt.timedelta(days=400)}
    assert wanted(counts, "random", kept, now) is None  # (even no longer among the five)
    assert wanted(counts, "random", kept, now, again=now - day) in counts_picked(counts)
    assert wanted(counts, "random", None, now) in counts_picked(counts)
    assert wanted(counts, "random", kept | {"pick": "shuffle"}, now) is not None
    # Shuffle: kept as long as it says (visit: picked again at every look, here hourly).
    shuffled = kept | {"pick": "shuffle", "at": now - dt.timedelta(hours=3)}
    assert wanted(counts, "shuffle", shuffled, now, every=day) is None
    assert wanted(counts, "shuffle", shuffled, now, every=dt.timedelta(hours=1)) is not None
    assert wanted(counts, "shuffle", shuffled, now, every=None) is not None


def counts_picked(counts: list[tuple[str, int, Any]]) -> list[tuple[str, Any]]:
    return [(pid, made) for pid, _, made in counts]


@pytest.mark.db
async def test_the_same_logo_in_the_header_and_the_round_picture(
    app: FastAPI,
    plex: FakePlex,
    web: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    from humpback import artist_art, round_art

    settings = get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    owner, sid = await setup(app, plex)
    base = f"/api/libraries/{sid}/artwork/artists/100"
    header = f"/api/libraries/{sid}/library/artists/100/fanart/logo"
    raw = {**CSRF, "content-type": "application/octet-stream"}

    def logo(shade: int) -> bytes:
        img = Image.new("RGBA", (800, 310))
        img.paste((shade, shade, shade, 255), (100, 100, 700, 210))
        return to_png(img)

    async def from_header(**which: Any) -> dict[str, Any]:
        got = await owner.post(f"{header}/source", json=which, headers=CSRF)
        assert got.status_code == 200, got.text
        return dict(got.json())

    async def make(source: dict[str, Any], **how: Any) -> None:
        body = {"source": source, "transform": how}
        done = await owner.post(f"{base}/apply", json=body, headers=CSRF)
        assert done.status_code == 200, done.text

    # Nothing made here yet, and no logo in the header: both say so.
    none = await owner.get(f"{base}/source")
    assert none.status_code == 422 and "library's own picture" in none.json()["detail"]
    none = await owner.post(f"{header}/source", json={}, headers=CSRF)
    assert none.status_code == 422 and "no logo yet" in none.json()["detail"]

    # An uploaded header logo, adjusted: handed over as it was before, with the adjusting.
    assert (await owner.post(header, content=logo(200), headers=raw)).status_code == 204
    adjusted = await owner.put(f"{header}/adjust", json={"invert": True}, headers=CSRF)
    assert adjusted.status_code == 204
    given = await from_header()
    assert given["source"]["kind"] == "upload" and given["adjust"]["invert"] is True
    kept = tmp_path / "uploads" / f"{given['source']['upload_id']}.png"
    assert Image.open(kept).getpixel((400, 155)) == (200, 200, 200, 255)
    # (One of the versions: as it is, adjusted.)
    versions = (await owner.get(f"{header}/versions")).json()["versions"]
    older = await from_header(version=versions[0]["id"])
    kept = tmp_path / "uploads" / f"{older['source']['upload_id']}.png"
    assert older["adjust"] is None
    assert Image.open(kept).getpixel((400, 155)) == (55, 55, 55, 255)

    # The round picture made from it keeps the logo, for the header to have again.
    await make(given["source"], invert=True)
    back = (await owner.get(f"{base}/source")).json()
    assert back["original"] and back["transform"]["invert"] and back["id"] is None
    original = await owner.get(f"{base}/original")
    assert original.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(original.content)).getpixel((400, 155)) == (200, 200, 200, 255)
    assert artist_art.see_through(original.content)

    # A text: the text itself. One of fanart.tv's: its id. Only the finished picture: no.
    async with get_sessionmaker()() as db:
        artist = await db.get(Artist, (sid, 100))
        assert artist is not None
        words = {"text": "Radiohead", "font": "Anton"}
        for source, url, made in (
            ("text", None, {"text": words, "transform": {}}),
            ("fanart", None, {"fanart_id": "501", "transform": {"white": True}}),
            ("search", "https://logos.example.org/r.png", {"transform": {}}),
            ("upload", None, {"transform": {}}),
            ("library", None, {"transform": {}}),
        ):
            await round_art.record(db, settings, artist, b"jpeg", source, url, made, None)
        await db.commit()
    listed = (await owner.get(f"{base}/versions")).json()["versions"][:5]
    library, upload, search, fanart, text_ = [
        await owner.get(f"{base}/source", params={"version": v["id"]}) for v in listed
    ]
    assert text_.json()["text"]["text"] == "Radiohead"
    assert (fanart.json()["id"], fanart.json()["transform"]["white"]) == ("501", True)
    assert service.unsign_ref(settings, search.json()["token"]).endswith("/r.png")
    for refused in (upload, library):
        assert refused.status_code == 422 and "Only the finished" in refused.json()["detail"]
    assert (
        await owner.get(f"{base}/original", params={"version": listed[3]["id"]})
    ).status_code == 422

    # Kept with the version it was made for, and gone with it: once the header's versions
    # don't have the same file either.
    file = artist_art._version_file(settings, hashlib.sha256(original.content).hexdigest())

    async def let_go() -> None:
        async with get_sessionmaker()() as db:
            artist = await db.get(Artist, (sid, 100))
            assert artist is not None
            long_ago = dt.datetime.now(dt.UTC) - dt.timedelta(days=artist_art.VERSIONS_DAYS + 1)
            await db.execute(update(ArtistPictureVersion).values(updated_at=long_ago))
            for n in range(artist_art.VERSIONS_KEPT):
                made: dict[str, Any] = {"transform": {}}
                await round_art.record(db, settings, artist, b"%d" % n, "library", None, made, None)
            await db.commit()

    await let_go()
    assert file.is_file()
    async with get_sessionmaker()() as db:
        await db.execute(delete(ArtistPictureVersion))
        await db.commit()
    await make((await from_header())["source"])
    await let_go()
    assert not file.is_file()


@pytest.mark.db
async def test_a_fanart_logo_goes_between_the_header_and_the_round_picture(
    app: FastAPI,
    plex: FakePlex,
    web: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    from humpback import round_art

    settings = get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    owner, sid = await setup(app, plex)
    async with get_sessionmaker()() as db:
        await db.execute(update(Artist).where(Artist.item_key == 100).values(mbid=RADIOHEAD))
        await db.commit()
    base = f"/api/libraries/{sid}/artwork/artists/100"
    header = f"/api/libraries/{sid}/library/artists/100/fanart/logo"
    found = (await owner.get(f"{base}/candidates", params={"source": "fanart"})).json()
    ids = [c["id"] for c in found["candidates"]]
    assert ids and all(ids)

    # From the header, by its id: it's still known as fanart.tv's (what other servers count).
    given = await owner.post(f"{header}/source", json={"id": ids[0]}, headers=CSRF)
    assert given.status_code == 200, given.text
    assert given.json()["source"]["kind"] == "candidate"
    body = {"source": given.json()["source"], "transform": {"greyscale": True}}
    assert (await owner.post(f"{base}/apply", json=body, headers=CSRF)).status_code == 200
    async with get_sessionmaker()() as db:
        assert [r["id"] for r in (await round_art.own_choices(db, sid)).values()] == [ids[0]]
    back = (await owner.get(f"{base}/source")).json()
    assert (back["id"], back["transform"]["greyscale"]) == (ids[0], True)
    unknown = await owner.post(f"{header}/source", json={"id": "999999"}, headers=CSRF)
    assert unknown.status_code == 422


@pytest.mark.db
async def test_a_text_logo_in_the_header(
    app: FastAPI,
    plex: FakePlex,
    web: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    bundled = ImageFont.load_default(200)
    monkeypatch.setattr(text.ImageFont, "truetype", lambda *_a, **_k: bundled)
    web.get("https://fonts.googleapis.com/css2").mock(
        return_value=httpx.Response(
            200, text="@font-face { src: url(https://fonts.gstatic.com/s/anton/v1/a.ttf); }"
        )
    )
    web.get("https://fonts.gstatic.com/s/anton/v1/a.ttf").mock(
        return_value=httpx.Response(200, content=b"ttf-bytes")
    )
    owner, sid = await setup(app, plex)
    url = f"/api/libraries/{sid}/library/artists/100"
    logo = {"text": "Radiohead", "font": "Anton", "color": "#ff0000"}

    # Seen before it's chosen: on a see-through background.
    seen = await owner.post(f"{url}/fanart/text-logo", json=logo, headers=CSRF)
    assert seen.status_code == 200 and seen.headers["content-type"] == "image/png"
    from humpback import artist_art

    assert artist_art.see_through(seen.content)
    unknown = await owner.post(
        f"{url}/fanart/text-logo", json=logo | {"font": "Nope"}, headers=CSRF
    )
    assert unknown.status_code == 422

    # Chosen: the logo, locked, kept as a version; not told to other servers.
    got = await owner.put(f"{url}/fanart/logo", json={"text": logo}, headers=CSRF)
    assert got.status_code == 204, got.text
    artist = (await owner.get(url)).json()
    assert artist["fanart"]["logo"] and artist["fanart"]["logo_chosen"]
    versions = (await owner.get(f"{url}/fanart/logo/versions")).json()
    assert [v["source"] for v in versions["versions"]] == ["text"]
    assert artist_art.own_choices(get_settings()) == {}


@pytest.mark.db
async def test_text_logo_preview(
    app: FastAPI,
    plex: FakePlex,
    web: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    from humpback.config import get_settings

    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    bundled = ImageFont.load_default(400)
    monkeypatch.setattr(text.ImageFont, "truetype", lambda *_a, **_k: bundled)

    def google_css(request: httpx.Request) -> httpx.Response:
        if request.url.params["family"] in ("Not A Real Font", "Buda"):
            return httpx.Response(400, text="Font family not found")
        return httpx.Response(
            200,
            text="@font-face { src: url(https://fonts.gstatic.com/s/anton/v1/a.ttf); }",
        )

    web.get("https://fonts.googleapis.com/css2").mock(side_effect=google_css)
    web.get("https://fonts.google.com/metadata/fonts").mock(return_value=httpx.Response(503))
    font_file = web.get("https://fonts.gstatic.com/s/anton/v1/a.ttf").mock(
        return_value=httpx.Response(200, content=b"ttf-bytes")
    )
    owner, sid = await setup(app, plex)
    body = {
        "source": {"kind": "text", "text": {"text": "Radiohead", "font": "Anton", "case": "upper"}}
    }
    for _ in range(2):
        resp = await owner.post(
            f"/api/libraries/{sid}/artwork/artists/100/preview", json=body, headers=CSRF
        )
        assert resp.status_code == 200, resp.text
    assert font_file.call_count == 1  # downloaded once, then cached
    assert (tmp_path / "fonts" / "Anton.ttf").read_bytes() == b"ttf-bytes"
    applied = await owner.post(
        f"/api/libraries/{sid}/artwork/artists/100/apply", json=body, headers=CSRF
    )
    assert (applied.json()["status"], applied.json()["source"]) == ("custom", "text")
    fonts = (await owner.get("/api/artwork/fonts")).json()
    assert "Anton" in next(g["fonts"] for g in fonts if g["name"] == "Sans serif")

    # Admins choose the fonts, from Google Fonts' catalogue: any capitals, and the group
    # comes from the catalogue.
    def group(fonts: list[dict[str, Any]], name: str) -> list[str]:
        return next(g["fonts"] for g in fonts if g["name"] == name)

    def family(
        name: str, category: str, popularity: int, weights: tuple[str, ...] = ("400",)
    ) -> dict[str, Any]:
        return {
            "family": name,
            "category": category,
            "popularity": popularity,
            "subsets": ["latin"],
            "fonts": {w: {} for w in weights},
        }

    catalogue_route = web.get("https://fonts.google.com/metadata/fonts").mock(
        return_value=httpx.Response(
            200,
            text=")]}'\n"
            + json.dumps(
                {
                    "familyMetadataList": [
                        family("Roboto", "Sans Serif", 1, ("400", "400i", "700")),
                        family("Bungee Shade", "Display", 300),
                        family("Buda", "Display", 900, ("300",)),
                        family("Anton", "Sans Serif", 40),
                        {**family("Noto Sans JP", "Sans Serif", 5), "subsets": ["japanese"]},
                    ]
                }
            ),
        )
    )
    catalogue_route.calls.clear()  # (the 503 above is the same route)
    resp = await owner.post("/api/admin/fonts", json={"name": "Not A Real Font"}, headers=CSRF)
    assert resp.status_code == 400
    assert "no font called" in resp.json()["detail"]
    resp = await owner.post("/api/admin/fonts", json={"name": " roboto "}, headers=CSRF)
    assert resp.status_code == 200, resp.text
    assert "Roboto" in group(resp.json(), "Sans serif")  # its exact name, in its group
    resp = await owner.post("/api/admin/fonts", json={"name": "bungee  SHADE"}, headers=CSRF)
    assert "Bungee Shade" in group(resp.json(), "Display")
    again = await owner.post("/api/admin/fonts", json={"name": "Bungee Shade"}, headers=CSRF)
    assert again.status_code == 409
    # Each offered font's own styles, for the text logo's bold and italic.
    offered = (await owner.get("/api/artwork/fonts")).json()
    styles = next(g for g in offered if g["name"] == "Sans serif")["styles"]
    assert styles["Roboto"] == {"bold": True, "italic": True, "bold_italic": False}
    assert styles["Anton"] == {"bold": False, "italic": False, "bold_italic": False}

    # Browsing: most used first, Latin fonts only, what's offered marked.
    page = (await owner.get("/api/admin/fonts/catalogue")).json()
    assert [(f["name"], f["offered"]) for f in page["items"]] == [
        ("Roboto", True),
        ("Anton", True),
        ("Bungee Shade", True),
        ("Buda", False),
    ]
    display = (
        await owner.get("/api/admin/fonts/catalogue", params={"group": "Display", "q": "bu"})
    ).json()
    assert [f["name"] for f in display["items"]] == ["Bungee Shade", "Buda"]
    assert catalogue_route.call_count == 1  # fetched once, then kept

    # Previews: a line in the font, for offered fonts and catalogue ones.
    preview = await owner.get(
        "/api/artwork/fonts/preview.png", params={"family": "Anton", "ink": "light"}
    )
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(preview.content)).mode == "RGBA"
    buda = await owner.get(
        "/api/artwork/fonts/preview.png", params={"family": "Buda", "text": "Radiohead"}
    )
    assert buda.status_code == 200
    # Buda has no regular weight: its 300 was asked for.
    assert any(call.request.url.params.get("family") == "Buda:wght@300" for call in web.calls)
    unknown = await owner.get("/api/artwork/fonts/preview.png", params={"family": "Comic Sans"})
    assert unknown.status_code == 404

    resp = await owner.delete("/api/admin/fonts/Anton", headers=CSRF)
    assert group(resp.json(), "Sans serif") == ["Raleway", "Roboto"]
    assert group((await owner.get("/api/artwork/fonts")).json(), "Display")[0] == "Allerta Stencil"
    refused = await owner.post(
        f"/api/libraries/{sid}/artwork/artists/100/preview", json=body, headers=CSRF
    )
    assert refused.status_code == 400  # Anton isn't offered any more
    resp = await owner.delete("/api/admin/fonts", headers=CSRF)
    assert "Anton" in group(resp.json(), "Sans serif")
    assert "Bungee Shade" not in group(resp.json(), "Display")


@pytest.mark.db
async def test_only_the_owner_edits_artwork(
    app: FastAPI, plex: FakePlex, web: respx.MockRouter
) -> None:
    owner, _ = await setup(app, plex)
    friend = await signed_in(app, "friend", admin=owner)
    fsid = await connection(friend)
    assert (await friend.get(f"/api/libraries/{fsid}/artwork/artists")).status_code == 403
    assert (await friend.get(f"/api/libraries/{fsid}/artwork/artists/100")).status_code == 403
    resp = await friend.post(
        f"/api/libraries/{fsid}/artwork/artists/100/apply",
        json={"source": {"kind": "current"}},
        headers=CSRF,
    )
    assert resp.status_code == 403
    bulk = await friend.post(
        f"/api/libraries/{fsid}/artwork/artists/bulk-status", json={"status": "done"}, headers=CSRF
    )
    assert bulk.status_code == 403
    assert (
        await friend.put("/api/admin/fanart", json={"api_key": FANART_KEY}, headers=CSRF)
    ).status_code == 403


@pytest.mark.db
async def test_bulk_fanart_job(app: FastAPI, plex: FakePlex, web: respx.MockRouter) -> None:
    from humpback.worker import artwork_job

    owner, sid = await setup(app, plex)
    base = f"/api/libraries/{sid}/artwork"
    await owner.put(f"{base}/artists/102/status", json={"status": "custom"}, headers=CSRF)

    started = await owner.post(f"{base}/jobs/fanart", json={}, headers=CSRF)
    assert started.status_code == 201, started.text
    job = started.json()
    assert (job["kind"], job["status"]) == ("fanart", "queued")
    busy = await owner.post(f"{base}/jobs/fanart", json={}, headers=CSRF)
    assert busy.status_code == 409

    await artwork_job.func(job_id=job["id"])  # what the worker runs
    [done] = (await owner.get(f"{base}/jobs")).json()
    assert done["status"] == "succeeded", done["error"]
    assert done["progress"] == {"done": 2, "total": 2}  # the two "to do" artists
    assert done["stats"] == {
        "applied": 2,
        "no_mbid": 0,
        "no_logo": 0,
        "failed": 0,
        "folder_errors": 0,
    }
    assert sorted(await chosen_pictures("artist")) == [100, 101]
    async with get_sessionmaker()() as db:
        row = await db.get(ArtistArtwork, (sid, 100))
        assert row is not None and (row.settings["fanart_id"], row.settings["by"]) == ("504", "job")
    statuses = {
        a["title"]: a["status"] for a in (await owner.get(f"{base}/artists")).json()["items"]
    }
    assert statuses == {"Portishead": "done", "Radiohead": "done", "Secret Band": "custom"}

    # Chosen artists only; Secret Band has no MusicBrainz match.
    picked = (
        await owner.post(f"{base}/jobs/fanart", json={"item_keys": [102]}, headers=CSRF)
    ).json()
    await artwork_job.func(job_id=picked["id"])
    latest = (await owner.get(f"{base}/jobs")).json()[0]
    assert latest["stats"]["no_mbid"] == 1


@pytest.mark.db
async def test_bulk_text_logos(
    app: FastAPI,
    plex: FakePlex,
    web: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    from humpback.config import get_settings
    from humpback.worker import artwork_job

    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    bundled = ImageFont.load_default(400)
    monkeypatch.setattr(text.ImageFont, "truetype", lambda *_a, **_k: bundled)
    families: list[str] = []

    def google_css(request: httpx.Request) -> httpx.Response:
        family = request.url.params["family"].split(":")[0]
        families.append(family)
        slug = family.replace(" ", "").lower()
        return httpx.Response(
            200, text=f"@font-face {{ src: url(https://fonts.gstatic.com/s/{slug}/v1/a.ttf); }}"
        )

    web.get("https://fonts.googleapis.com/css2").mock(side_effect=google_css)
    web.get("https://fonts.google.com/metadata/fonts").mock(return_value=httpx.Response(503))
    web.get(url__regex=r"https://fonts\.gstatic\.com/.*").mock(
        return_value=httpx.Response(200, content=b"ttf-bytes")
    )
    owner, sid = await setup(app, plex)
    base = f"/api/libraries/{sid}/artwork"
    offered = [f for g in (await owner.get("/api/artwork/fonts")).json() for f in g["fonts"]]
    one, two = offered[0], offered[1]

    # Not offered here: refused.
    refused = await owner.post(
        f"{base}/jobs/text", json={"fonts": ["Not Offered"], "colours": ["#ffffff"]}, headers=CSRF
    )
    assert refused.status_code == 400

    # The artists listed: any status, names containing "head".
    body = {"status": "all", "q": "head", "fonts": [one], "colours": ["#ff0000"], "case": "upper"}
    started = await owner.post(f"{base}/jobs/text", json=body, headers=CSRF)
    assert started.status_code == 201, started.text
    await artwork_job.func(job_id=started.json()["id"])
    [done] = (await owner.get(f"{base}/jobs")).json()
    assert done["status"] == "succeeded", done["error"]
    assert done["progress"] == {"done": 2, "total": 2}
    assert done["stats"] == {"applied": 2, "failed": 0, "folder_errors": 0}
    assert sorted(await chosen_pictures("artist")) == [100, 101]
    sources = {
        a["title"]: a["source"] for a in (await owner.get(f"{base}/artists")).json()["items"]
    }
    assert sources == {"Portishead": "text", "Radiohead": "text", "Secret Band": None}
    assert set(families) == {one}

    # Chosen artists, a random pick from two fonts and two colours each.
    families.clear()
    mixed = {"item_keys": [100, 101, 102], "fonts": [one, two], "colours": ["#ffffff", "#000000"]}
    picked = (await owner.post(f"{base}/jobs/text", json=mixed, headers=CSRF)).json()
    await artwork_job.func(job_id=picked["id"])
    latest = (await owner.get(f"{base}/jobs")).json()[0]
    assert (latest["kind"], latest["stats"]["applied"]) == ("text", 3)
    assert set(families) <= {one, two}


# --- artist folders ---------------------------------------------------------------------------


def test_artist_folder_from_track_paths() -> None:
    from pathlib import PurePosixPath

    from humpback.artwork.folders import artist_plex_folder, map_path

    two_albums = ["/music/Radiohead/OK Computer/01.flac", "/music/Radiohead/Kid A/01.flac"]
    assert artist_plex_folder(two_albums) == PurePosixPath("/music/Radiohead")
    one_album = ["/music/Portishead/Dummy/01.flac", "/music/Portishead/Dummy/02.flac"]
    assert artist_plex_folder(one_album) == PurePosixPath("/music/Portishead")
    assert artist_plex_folder([]) is None
    assert str(map_path("/music/Radiohead", "/music", "/srv/media")) == "/srv/media/Radiohead"
    assert map_path("/other/Radiohead", "/music", "/srv/media") is None


# --- logo packs -------------------------------------------------------------------------------


@pytest.mark.db
async def test_export_and_import_logo_packs(
    app: FastAPI, plex: FakePlex, web: respx.MockRouter
) -> None:
    import json
    import zipfile

    from humpback.worker import artwork_job

    owner, sid = await setup(app, plex)
    base = f"/api/libraries/{sid}/artwork"
    # Two artists with a picture chosen for them (one marked as made by hand).
    upload = await owner.post(
        f"{base}/uploads",
        content=sample_image("PNG"),
        headers={**CSRF, "content-type": "image/png"},
    )
    mine = {"source": {"kind": "upload", "upload_id": upload.json()["upload_id"]}}
    for key in (100, 101):
        applied = await owner.post(f"{base}/artists/{key}/apply", json=mine, headers=CSRF)
        assert applied.status_code == 200, applied.text
    await owner.put(f"{base}/artists/101/status", json={"status": "custom"}, headers=CSRF)

    job = (await owner.post(f"{base}/jobs/export", headers=CSRF)).json()
    await artwork_job.func(job_id=job["id"])
    [done] = (await owner.get(f"{base}/jobs")).json()[:1]
    assert done["status"] == "succeeded", done["error"]
    assert done["stats"] == {"exported": 2, "skipped": 0}
    download = await owner.get(done["download"])
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/zip"

    with zipfile.ZipFile(io.BytesIO(download.content)) as pack:
        manifest = json.loads(pack.read("manifest.json"))
        images_in_pack = {
            name: pack.read(name) for name in pack.namelist() if name != "manifest.json"
        }
    assert manifest["version"] == 1
    assert [(e["artist_name"], e["mbid"]) for e in manifest["entries"]] == [
        ("Portishead", None),
        ("Radiohead", RADIOHEAD),
    ]
    # The images are the artists' pictures as they are now.
    assert all(Image.open(io.BytesIO(data)).format == "JPEG" for data in images_in_pack.values())

    # A pack from elsewhere: matched by MBID or name, plus an artist this server lacks.
    manifest["entries"].append(
        {"mbid": None, "artist_name": "Unknown Band", "file": manifest["entries"][0]["file"]}
    )
    manifest["entries"][1]["artist_name"] = "Radiohead (renamed)"  # still matched by MBID
    shared = io.BytesIO()
    with zipfile.ZipFile(shared, "w") as pack:
        pack.writestr("manifest.json", json.dumps(manifest))
        for name, data in images_in_pack.items():
            pack.writestr(name, data)
    preview = await owner.post(
        f"{base}/imports",
        content=shared.getvalue(),
        headers={**CSRF, "content-type": "application/zip"},
    )
    assert preview.status_code == 200, preview.text
    result = preview.json()
    assert (result["matched"], result["total"]) == (2, 3)
    assert [
        (e["artist_name"], e["matched_by"], e["match"] and e["match"]["item_key"])
        for e in result["entries"]
    ] == [
        ("Portishead", "name", 101),
        ("Radiohead (renamed)", "mbid", 100),
        ("Unknown Band", None, None),
    ]
    thumb = await owner.get(result["entries"][0]["image"])
    assert thumb.status_code == 200

    before = await chosen_pictures("artist")
    items = [
        {"index": e["index"], "item_key": e["match"]["item_key"]}
        for e in result["entries"]
        if e["match"]
    ]
    started = await owner.post(
        f"{base}/imports/{result['import_id']}/apply", json={"items": items}, headers=CSRF
    )
    assert started.status_code == 201, started.text
    await artwork_job.func(job_id=started.json()["id"])
    latest = (await owner.get(f"{base}/jobs")).json()[0]
    assert (latest["kind"], latest["status"]) == ("import", "succeeded")
    assert latest["stats"]["applied"] == 2
    after = await chosen_pictures("artist")
    assert sorted(after) == [100, 101] and after != before  # (the pack's pictures now)
    statuses = {
        a["title"]: (a["status"], a["source"])
        for a in (await owner.get(f"{base}/artists")).json()["items"]
    }
    assert statuses["Portishead"] == ("done", "import")

    bad = await owner.post(f"{base}/imports", content=b"not a zip", headers=CSRF)
    assert bad.status_code == 422
    gone = await owner.post(f"{base}/imports/{'0' * 32}/apply", json={"items": items}, headers=CSRF)
    assert gone.status_code == 404


@pytest.mark.db
async def test_search_thumbnails_with_query_strings(
    app: FastAPI, plex: FakePlex, web: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Search thumbnails have "&" in their URLs; their links must survive that, and a
    thumbnail host that refuses falls back to the full image."""
    from humpback.config import get_settings

    monkeypatch.setattr(get_settings(), "searxng_url", "http://searxng:8080")
    results = [
        {
            "img_src": "https://logos.example.org/radiohead.png?w=800&h=400",
            "thumbnail_src": "https://tse1.mm.bing.net/th?id=OIP.abc&pid=Api",
            "url": "https://logos.example.org",
            "title": "Radiohead logo",
        },
        {
            "img_src": "https://logos.example.org/other.png",
            "thumbnail_src": "https://blocked.example.net/th?id=1&x=2",
            "url": "https://logos.example.org",
            "title": "Radiohead logo 2",
        },
    ]
    web.get("http://searxng:8080/search").mock(
        return_value=httpx.Response(200, json={"results": results})
    )
    png = httpx.Response(200, content=sample_image("PNG"), headers={"content-type": "image/png"})
    web.get("https://tse1.mm.bing.net/th?id=OIP.abc&pid=Api").mock(return_value=png)
    web.get("https://blocked.example.net/th?id=1&x=2").mock(return_value=httpx.Response(403))
    web.get("https://logos.example.org/other.png").mock(return_value=png)

    owner, sid = await setup(app, plex)
    found = (
        await owner.get(
            f"/api/libraries/{sid}/artwork/artists/100/candidates", params={"source": "search"}
        )
    ).json()
    assert len(found["candidates"]) == 2
    for candidate in found["candidates"]:
        thumb = await owner.get(candidate["thumb"])
        assert thumb.status_code == 200, (candidate["label"], thumb.text)
        assert thumb.headers["content-type"] == "image/png"


@pytest.mark.db
async def test_artists_by_name_or_newest_first(
    app: FastAPI, plex: FakePlex, web: respx.MockRouter
) -> None:
    owner, sid = await setup(app, plex)
    base = f"/api/libraries/{sid}/artwork/artists"
    by_name = [a["title"] for a in (await owner.get(base)).json()["items"]]
    assert by_name == sorted(by_name, key=str.lower)
    newest = (await owner.get(base, params={"sort": "added"})).json()["items"]
    # Added a second apart in the fake library, by key: the highest is the newest.
    keys = [a["item_key"] for a in newest]
    assert keys == sorted(keys, reverse=True) and newest[0]["added_at"] is not None


async def test_a_service_switched_off_keeps_its_key_and_is_not_used(
    app: FastAPI, plex: FakePlex, web: respx.MockRouter
) -> None:
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker
    from humpback.db.instance import get_fanart_api_key

    owner, _sid = await setup(app, plex)
    settings = get_settings()

    def fanart_now(found: list[dict[str, Any]]) -> dict[str, Any]:
        return next(s for s in found if s["id"] == "fanart")

    listed = (await owner.get("/api/admin/services")).json()
    assert fanart_now(listed) == {"id": "fanart", "configured": True, "enabled": True}
    assert {s["id"]: s["configured"] for s in listed}["spotify"] is False

    off = await owner.put("/api/admin/services/fanart", json={"enabled": False}, headers=CSRF)
    assert off.status_code == 200, off.text
    assert fanart_now(off.json()) == {"id": "fanart", "configured": True, "enabled": False}
    # Nothing that asks for the key finds one; the settings page still sees it's set.
    async with get_sessionmaker()() as db:
        assert await get_fanart_api_key(db, settings) == (None, None)
        assert (await get_fanart_api_key(db, settings, even_off=True))[1] == "settings"
    assert (await owner.get("/api/admin/fanart")).json() == {
        "configured": True,
        "source": "settings",
    }

    on = await owner.put("/api/admin/services/fanart", json={"enabled": True}, headers=CSRF)
    assert fanart_now(on.json())["enabled"] is True
    async with get_sessionmaker()() as db:
        assert (await get_fanart_api_key(db, settings))[0] == FANART_KEY

    missing = await owner.put("/api/admin/services/nope", json={"enabled": False}, headers=CSRF)
    assert missing.status_code == 404


def test_the_same_picture_isnt_written_again(tmp_path: Path) -> None:
    """The artist folder keeps its date when the picture is the one already there (a new date
    would have the quick look read the folder again)."""
    first = folders._write(tmp_path, b"one")
    os.utime(tmp_path, (1_000_000, 1_000_000))
    assert folders._write(tmp_path, b"one") == first
    assert tmp_path.stat().st_mtime == 1_000_000
    folders._write(tmp_path, b"two")
    assert first.read_bytes() == b"two"
    assert sorted(p.name for p in tmp_path.iterdir()) == [folders.FILE_NAME]
