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
from humpback.db import get_engine, get_sessionmaker
from humpback.db.instance import set_fanart_api_key
from humpback.db.models import Artist, ArtistPictureCount
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library
from tests.test_discover import FANART, picture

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
    held: list[int] = []

    def image(request: httpx.Request) -> httpx.Response:
        fetched.append(request.url.path.rsplit("/", 1)[-1])
        held.append(get_engine().pool.checkedout())  # type: ignore[attr-defined]
        if request.url.path.endswith(".png"):
            return httpx.Response(200, content=picture("PNG", (800, 310)))
        return httpx.Response(200, content=picture("JPEG", (1920, 1080)))

    plex.router.get(url__startswith=FANART).mock(side_effect=image)

    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        key = await db.scalar(select(Artist.item_key).where(Artist.title == "Radiohead"))
        await db.execute(update(Artist).where(Artist.title == "Radiohead").values(mbid=RADIOHEAD))
        await db.commit()
    url = f"/api/libraries/{sid}/library/artists/{key}/fanart"

    # No fanart.tv key: nothing (and the artist's page knows it, for Play's header).
    assert (await owner.get(f"{url}/background")).status_code == 404
    assert not asked.called
    page = f"/api/libraries/{sid}/library/artists/{key}"
    assert (await owner.get(page)).json()["fanart"] == {
        "background": False,
        "logo": False,
        "background_chosen": False,
        "logo_chosen": False,
        "version": 0,
        "spot": None,
    }

    async with get_sessionmaker()() as db:
        await set_fanart_api_key(db, get_settings(), "f" * 32)
        await db.commit()
    assert (await owner.get(page)).json()["fanart"] is None  # (not asked yet)
    idle = get_engine().pool.checkedout()  # type: ignore[attr-defined]
    background = await owner.get(f"{url}/background")
    assert background.status_code == 200, background.text
    assert background.headers["content-type"] == "image/jpeg"
    # The most liked background, and the HD logo before the standard one.
    assert sorted(fetched) == ["bg-2.jpg", "hd.png"]
    # No database connection is kept while fanart.tv answers (it can take ten seconds, and
    # a page of artists stepped through would use them all up).
    assert held == [idle, idle]
    logo = await owner.get(f"{url}/logo")
    assert logo.headers["content-type"] == "image/png"
    # Kept: fanart.tv isn't asked again (for a month), and the page knows what's there.
    assert asked.call_count == 1
    seen = (await owner.get(page)).json()["fanart"]
    # (A number for the pictures' addresses, which changes when a picture does.)
    assert seen.pop("version") > 0
    assert seen == {
        "background": True, "logo": True, "background_chosen": False, "logo_chosen": False,
        "spot": None,
    }  # fmt: skip
    assert (await owner.get(f"{url}/poster")).status_code == 422
    assert (
        await owner.get(f"/api/libraries/{sid}/library/artists/999999/fanart/logo")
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
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        key = await db.scalar(select(Artist.item_key).where(Artist.title == "Radiohead"))
        await db.execute(update(Artist).where(Artist.title == "Radiohead").values(mbid=RADIOHEAD))
        await set_fanart_api_key(db, get_settings(), "f" * 32)
        await db.commit()
    url = f"/api/libraries/{sid}/library/artists/{key}/fanart"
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
        "choices": [{"id": "11", "likes": 9, "servers": 0}, {"id": "12", "likes": 2, "servers": 0}],
        "chosen": None,
        "pick": "popular",
        "note": None,
        "spot": None,
        "search": False,
        "zoom": 1.0,
        "across": 0.5,
        "shown": "11",
        "adjust": None,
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
    page = f"/api/libraries/{sid}/library/artists/{key}"
    assert (await owner.get(page)).json()["fanart"]["background_chosen"] is False
    seen_before = (await owner.get(page)).json()["fanart"]["version"]
    assert (await owner.get(f"{url}/background/choices")).json() == {
        "choices": [{"id": "21", "likes": 3, "servers": 0}],
        "chosen": None,
        "pick": "popular",
        "note": None,
        "spot": None,
        "search": False,
        "zoom": 1.0,
        "across": 0.5,
        "shown": "21",
        "adjust": None,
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

    # A picture taller than a header's may be is kept whole, and the one shown is cut from
    # it at 16:9: nearer the top than the middle, until a part is chosen.
    def tall() -> bytes:
        img = Image.new("RGB", (600, 900), (0, 0, 0))
        img.paste((255, 255, 255), (0, 800, 600, 900))  # (white along the bottom)
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()

    def size(body: bytes) -> tuple[int, int]:
        return Image.open(io.BytesIO(body)).size

    def bottom(body: bytes) -> int:
        img = Image.open(io.BytesIO(body)).convert("L")
        return int(img.getpixel((300, img.height - 5)))  # type: ignore[arg-type]

    assert (await owner.post(f"{url}/background", content=tall(), headers=CSRF)).status_code == 204
    shown = (await owner.get(f"{url}/background")).content
    assert size(shown) == (600, 338) and bottom(shown) < 50
    assert size((await owner.get(f"{url}/background/whole")).content) == (600, 900)
    assert (await owner.get(f"{url}/background/choices")).json()["spot"] is None
    assert (await owner.get(page)).json()["fanart"]["spot"] is None
    # Which part shows: the bottom. The one shown is cut again round it, as far as the edge
    # allows, and the page is told where the spot is on that.
    put = await owner.put(f"{url}/background/spot", json={"spot": 0.95}, headers=CSRF)
    assert put.status_code == 204
    shown = (await owner.get(f"{url}/background")).content
    assert size(shown) == (600, 338) and bottom(shown) > 200
    assert (await owner.get(f"{url}/background/choices")).json()["spot"] == 0.95
    on_shown = (await owner.get(page)).json()["fanart"]["spot"]
    assert on_shown == pytest.approx((0.95 * 900 - (900 - 338)) / 338, abs=0.01)
    assert (
        await owner.put(f"{url}/background/spot", json={"spot": 1.5}, headers=CSRF)
    ).status_code == 422
    # One that isn't too tall is kept as it is: the spot is where it shows, nothing is cut.
    assert (
        await owner.post(f"{url}/background", content=_logo(False, 70), headers=CSRF)
    ).status_code == 204
    assert (await owner.get(page)).json()["fanart"]["spot"] is None  # (another picture)
    await owner.put(f"{url}/background/spot", json={"spot": 0.2}, headers=CSRF)
    assert (await owner.get(page)).json()["fanart"]["spot"] == 0.2
    assert size((await owner.get(f"{url}/background")).content) == (800, 310)

    # Zoomed in and moved sideways: the one shown is cut from the whole picture, as long
    # as what's left is wide enough for a header.
    def wide() -> bytes:
        img = Image.new("RGB", (3000, 1500), (0, 0, 0))
        img.paste((255, 255, 255), (2000, 0, 3000, 1500))  # (white down the right)
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()

    def right(body: bytes) -> int:
        img = Image.open(io.BytesIO(body)).convert("L")
        return int(img.getpixel((img.width - 5, 5)))  # type: ignore[arg-type]

    assert (await owner.post(f"{url}/background", content=wide(), headers=CSRF)).status_code == 204
    shown = (await owner.get(f"{url}/background")).content
    assert size(shown) == (1920, 960) and right(shown) > 200
    view = {"spot": 0.5, "zoom": 2, "across": 0.0}
    assert (await owner.put(f"{url}/background/spot", json=view, headers=CSRF)).status_code == 204
    shown = (await owner.get(f"{url}/background")).content
    assert size(shown) == (1500, 844) and right(shown) < 50  # (the left half, at 16:9)
    now = (await owner.get(f"{url}/background/choices")).json()
    assert (now["spot"], now["zoom"], now["across"]) == (0.5, 2.0, 0.0)
    too_far = await owner.put(f"{url}/background/spot", json={"spot": 0.5, "zoom": 4}, headers=CSRF)
    assert too_far.status_code == 422 and "big enough" in too_far.json()["detail"]

    # A header picture can be looked for with the image search: wide, big ones first.
    assert (await owner.get(f"{url}/background/choices")).json()["search"] is False
    monkeypatch.setattr(get_settings(), "searxng_url", "http://searxng:8080")
    plex.router.get("http://searxng:8080/search").mock(
        return_value=httpx.Response(200, json={"results": [
            {"img_src": "https://pics.example.org/portrait.jpg", "url": "https://pics.example.org",
             "title": "Radiohead", "resolution": "800x1200"},
            {"img_src": "https://pics.example.org/wide.jpg", "url": "https://pics.example.org",
             "title": "Radiohead live", "resolution": "1920x1080"},
        ]})
    )  # fmt: skip
    plex.router.get("https://pics.example.org/wide.jpg").mock(
        return_value=httpx.Response(200, content=tall())
    )
    assert (await owner.get(f"{url}/background/choices")).json()["search"] is True
    assert (await owner.get(f"{url}/logo/choices")).json()["search"] is True
    found = (await owner.get(f"{url}/background/search")).json()["candidates"]
    assert [c["width"] for c in found] == [1920]  # (only ones wide enough for a header)
    # Other words can be searched for (the same answer here), and a found picture can be
    # looked at whole before it's chosen: nothing is kept by that.
    asked = await owner.get(f"{url}/background/search", params={"q": "radiohead live 1997"})
    assert [c["width"] for c in asked.json()["candidates"]] == [1920]
    before = (await owner.get(f"{url}/background/choices")).json()["chosen"]
    looked_at = await owner.get(f"{url}/background/draft", params={"token": found[0]["token"]})
    assert looked_at.status_code == 200 and size(looked_at.content) == (600, 900)
    assert (await owner.get(f"{url}/background/draft")).status_code == 422
    assert (await owner.get(f"{url}/background/choices")).json()["chosen"] == before
    assert (
        await owner.put(f"{url}/background", json={"token": found[0]["token"]}, headers=CSRF)
    ).status_code == 204
    assert (await owner.get(f"{url}/background/choices")).json()["chosen"] == "search"
    assert size((await owner.get(f"{url}/background")).content) == (600, 338)
    assert (
        await owner.put(f"{url}/logo", json={"token": found[0]["token"]}, headers=CSRF)
    ).status_code == 422
    assert (await owner.put(f"{url}/background", json={}, headers=CSRF)).status_code == 422
    # Back to the most liked: the whole one and the spot go too.
    assert (await owner.delete(f"{url}/background", headers=CSRF)).status_code == 204
    again = (await owner.get(f"{url}/background/choices")).json()
    assert (again["chosen"], again["spot"]) == (None, None)

    # And back to the most liked.
    assert (await owner.delete(f"{url}/logo", headers=CSRF)).status_code == 204
    assert (await owner.get(f"{url}/logo")).content == first.content
    assert (await owner.get(f"{url}/logo/choices")).json()["chosen"] is None


async def test_an_artist_without_a_musicbrainz_id_keeps_uploads(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No fanart.tv key and no MusicBrainz ID: an uploaded header picture and logo are kept
    under an ID of the library's own, shown, and come along when the artist gets an ID."""
    from humpback.artwork import sources

    async def nobody(*_: object, **__: object) -> None:
        return None

    monkeypatch.setattr(sources, "musicbrainz_artist_id", nobody)
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        key = await db.scalar(select(Artist.item_key).where(Artist.title == "Radiohead"))
        await db.execute(update(Artist).where(Artist.item_key == key).values(mbid=None))
        await db.commit()
    url = f"/api/libraries/{sid}/library/artists/{key}/fanart"
    raw = {**CSRF, "content-type": "application/octet-stream"}

    assert (await owner.get(f"{url}/background")).status_code == 404
    page = (await owner.get(f"/api/libraries/{sid}/library/artists/{key}")).json()
    assert page["fanart"] == {
        "background": False,
        "logo": False,
        "background_chosen": False,
        "logo_chosen": False,
        "version": 0,
        "spot": None,
    }

    done = await owner.post(f"{url}/background", content=picture("JPEG", (1920, 1080)), headers=raw)
    assert done.status_code == 204, done.text
    done = await owner.post(f"{url}/logo", content=_logo(clear=True), headers=raw)
    assert done.status_code == 204, done.text
    assert (await owner.get(f"{url}/background")).status_code == 200
    assert (await owner.get(f"{url}/logo")).status_code == 200
    chosen = (await owner.get(f"{url}/background/choices")).json()
    assert chosen["chosen"] == "upload" and chosen["note"] is None
    page = (await owner.get(f"/api/libraries/{sid}/library/artists/{key}")).json()
    assert page["fanart"]["background"] and page["fanart"]["logo"]
    assert page["fanart"]["background_chosen"] and page["fanart"]["version"] > 0

    # It gets a MusicBrainz ID: what was chosen is kept under that from then on.
    async with get_sessionmaker()() as db:
        await db.execute(update(Artist).where(Artist.item_key == key).values(mbid=RADIOHEAD))
        await db.commit()
    assert (await owner.get(f"{url}/background")).status_code == 200
    assert artist_art.chosen(get_settings(), RADIOHEAD, "background")
    assert artist_art.chosen(get_settings(), RADIOHEAD, "logo")


async def test_every_choice_is_kept_as_a_version(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing chosen is lost: each picture and logo chosen is a version, unlocking keeps
    them, and any can be used again, locked, with the part of it that showed."""
    from humpback.artwork import fetch as fetch_mod

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    plex.router.get(f"https://webservice.fanart.tv/v3/music/{RADIOHEAD}").mock(
        return_value=httpx.Response(200, json={
            "hdmusiclogo": [{"id": "11", "url": f"{FANART}/liked.png", "likes": "9"},
                            {"id": "12", "url": f"{FANART}/other.png", "likes": "2"}],
            "artistbackground": [{"id": "21", "url": f"{FANART}/back.jpg", "likes": "3"}],
        })
    )  # fmt: skip

    def image(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name.endswith(".jpg"):
            return httpx.Response(200, content=picture("JPEG", (3000, 2000)))
        return httpx.Response(200, content=_logo(True, 40 if "other" in name else 0))

    plex.router.get(url__startswith=FANART).mock(side_effect=image)
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        key = await db.scalar(select(Artist.item_key).where(Artist.title == "Radiohead"))
        await db.execute(update(Artist).where(Artist.title == "Radiohead").values(mbid=RADIOHEAD))
        await set_fanart_api_key(db, get_settings(), "f" * 32)
        await db.commit()
    url = f"/api/libraries/{sid}/library/artists/{key}/fanart"
    page = f"/api/libraries/{sid}/library/artists/{key}"
    for left in artist_art.folder(get_settings()).glob(f"{RADIOHEAD}*"):
        left.unlink()

    async def versions(kind: str) -> dict:  # type: ignore[type-arg]
        got = await owner.get(f"{url}/{kind}/versions")
        assert got.status_code == 200, got.text
        return dict(got.json())

    assert await versions("logo") == {"versions": [], "current": None}

    # Two logos chosen, then one uploaded: three versions, newest first, the upload's now.
    for one in ("11", "12"):
        assert (await owner.put(f"{url}/logo", json={"id": one}, headers=CSRF)).status_code == 204
    assert (
        await owner.post(f"{url}/logo", content=_logo(True, 90), headers=CSRF)
    ).status_code == 204
    found = await versions("logo")
    assert [(v["source"], v["ref"]) for v in found["versions"]] == [
        ("upload", None), ("fanart", "12"), ("fanart", "11")
    ]  # fmt: skip
    assert found["current"] == found["versions"][0]["id"]
    assert all(v["kept"] and v["by"] for v in found["versions"])
    assert (await owner.get(page)).json()["fanart"]["logo_chosen"] is True
    small = await owner.get(f"{url}/logo/versions/{found['versions'][1]['id']}?small=true")
    assert small.status_code == 200 and small.headers["content-type"] == "image/png"

    # Unlocked: picked by itself again, and nothing is lost.
    assert (await owner.delete(f"{url}/logo", headers=CSRF)).status_code == 204
    after = await versions("logo")
    assert after["current"] is None and after["versions"] == found["versions"]
    # (fanart.tv is asked again: not known yet, and nothing chosen.)
    assert not ((await owner.get(page)).json()["fanart"] or {}).get("logo_chosen")

    # One used again: locked, and the newest version.
    twelve = found["versions"][1]["id"]
    used = await owner.post(f"{url}/logo/versions/{twelve}/use", headers=CSRF)
    assert used.status_code == 204, used.text
    assert (await owner.get(f"{url}/logo/choices")).json()["chosen"] == "12"
    again = await versions("logo")
    assert len(again["versions"]) == 4 and again["current"] == again["versions"][0]["id"]
    assert (await owner.post(f"{url}/logo/versions/999999/use", headers=CSRF)).status_code == 422
    assert (await owner.get(f"{url}/background/versions/{twelve}")).status_code == 404

    # A header picture and then the part that shows, saved together: one version, with it.
    assert (
        await owner.put(f"{url}/background", json={"id": "21"}, headers=CSRF)
    ).status_code == 204
    view = {"spot": 0.6, "zoom": 2.0, "across": 0.25}
    put = await owner.put(f"{url}/background/spot", json=view, headers=CSRF)
    assert put.status_code == 204, put.text
    (picked,) = (await versions("background"))["versions"]
    assert picked["view"] == view and picked["source"] == "fanart"
    assert (await owner.delete(f"{url}/background", headers=CSRF)).status_code == 204
    assert (await owner.get(f"{url}/background/choices")).json()["zoom"] == 1.0
    used = await owner.post(f"{url}/background/versions/{picked['id']}/use", headers=CSRF)
    assert used.status_code == 204, used.text
    back = (await owner.get(f"{url}/background/choices")).json()
    assert (back["chosen"], back["spot"], back["zoom"], back["across"]) == ("21", 0.6, 2.0, 0.25)


async def test_picked_by_itself_as_the_library_says(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where nobody here chose: the most popular (the most chosen on other servers, then
    fanart.tv's most liked), with the part they showed; one of the five most popular at
    random, kept until it's picked again; or any of them, as often as shuffle says."""
    from humpback.artwork import fetch as fetch_mod

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    plex.router.get(f"https://webservice.fanart.tv/v3/music/{RADIOHEAD}").mock(
        return_value=httpx.Response(200, json={
            "hdmusiclogo": [{"id": str(n), "url": f"{FANART}/logo-{n}.png", "likes": str(20 - n)}
                            for n in range(1, 9)],
        })
    )  # fmt: skip

    def image(request: httpx.Request) -> httpx.Response:
        n = int(request.url.path.rsplit("-", 1)[-1].split(".")[0])
        img = Image.new("RGBA", (800, 310), (0, 0, 0, 0))
        img.paste((255, 255, 255, 255), (50, 100, 100 + n * 60, 210))  # (each its own width)
        out = io.BytesIO()
        img.save(out, "PNG")
        return httpx.Response(200, content=out.getvalue())

    plex.router.get(url__startswith=FANART).mock(side_effect=image)
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        key = await db.scalar(select(Artist.item_key).where(Artist.title == "Radiohead"))
        await db.execute(update(Artist).where(Artist.title == "Radiohead").values(mbid=RADIOHEAD))
        await set_fanart_api_key(db, get_settings(), "f" * 32)
        # Two servers chose the 6th, one the 3rd.
        db.add_all([
            ArtistPictureCount(mbid=RADIOHEAD, kind="logo", picture_id="6", servers=2),
            ArtistPictureCount(mbid=RADIOHEAD, kind="logo", picture_id="3", servers=1),
        ])  # fmt: skip
        await db.commit()
    url = f"/api/libraries/{sid}/library/artists/{key}/fanart"
    for left in artist_art.folder(get_settings()).glob(f"{RADIOHEAD}*"):
        left.unlink()

    # The editor lists the most popular first.
    found = (await owner.get(f"{url}/logo/choices")).json()
    assert [(c["id"], c["servers"]) for c in found["choices"]][:4] == [
        ("6", 2), ("3", 1), ("1", 0), ("2", 0)
    ]  # fmt: skip
    # The most popular, by itself.
    popular = (await owner.get(f"{url}/logo")).content

    def small(body: bytes) -> bytes:
        return artist_art.images.thumbnail(body, artist_art.PREVIEW)[0]

    previews = {
        n: (await owner.get(f"{url}/logo/choices/{n}")).content for n in ("6", "3", "1", "2", "4")
    }
    assert small(popular) == previews["6"]

    async def shown() -> bytes:
        return small((await owner.get(f"{url}/logo")).content)

    # Random popular: one of the five most popular, kept until it's picked again.
    put = await owner.put("/api/own-library/picture-pick", json={"pick": "random"}, headers=CSRF)
    assert put.status_code == 200 and put.json()["picture_pick"] == "random"
    assert (await owner.get(f"{url}/logo/choices")).json()["pick"] == "random"
    first = await shown()
    assert first in previews.values() and {await shown() for _ in range(10)} == {first}
    seen = {first}
    for _ in range(30):  # (picked again for this artist)
        again = await owner.post(f"{url}/pick-again", headers=CSRF)
        assert again.status_code == 204
        seen.add(await shown())
        assert await shown() == await shown()
    assert len(seen) > 1 and seen <= set(previews.values())
    seen = set()
    for _ in range(30):  # (and for the whole library)
        put = await owner.put("/api/own-library/picture-pick", json={"again": True}, headers=CSRF)
        assert put.status_code == 200 and put.json()["picture_pick"] == "random"
        seen.add(await shown())
    assert len(seen) > 1

    # Shuffle: any of them, picked again as often as it says: every time the page opens ...
    put = await owner.put(
        "/api/own-library/picture-pick", json={"pick": "shuffle", "every": "visit"}, headers=CSRF
    )
    assert put.json()["shuffle_every"] == "visit"
    shuffled = {await shown() for _ in range(40)}
    assert len(shuffled - set(previews.values())) > 0
    # ... or once a day.
    await owner.put("/api/own-library/picture-pick", json={"every": "day"}, headers=CSRF)
    assert len({await shown() for _ in range(10)}) == 1

    # A logo chosen here stays, whatever the setting.
    assert (await owner.put(f"{url}/logo", json={"id": "8"}, headers=CSRF)).status_code == 204
    assert {(await owner.get(f"{url}/logo")).content for _ in range(5)} == {
        (await owner.get(f"{url}/logo")).content
    }


async def test_a_moved_part_goes_between_servers(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A part moved on the header picture nobody here chose is a choice of that picture, given
    to paired servers; one taken from them shows there where they had it: only moved, on the
    whole picture; zoomed into, cut round it (and a part moved on that isn't given on)."""
    from humpback.artwork import fetch as fetch_mod

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    plex.router.get(f"https://webservice.fanart.tv/v3/music/{RADIOHEAD}").mock(
        return_value=httpx.Response(200, json={
            "artistbackground": [{"id": "1", "url": f"{FANART}/bg-1.jpg", "likes": "5"},
                                 {"id": "2", "url": f"{FANART}/bg-2.jpg", "likes": "1"}],
        })
    )  # fmt: skip
    plex.router.get(url__startswith=FANART).mock(
        return_value=httpx.Response(200, content=picture("JPEG", (1600, 1600)))
    )
    owner, sid = await owner_with_own_library(app)
    settings = get_settings()
    async with get_sessionmaker()() as db:
        key = await db.scalar(select(Artist.item_key).where(Artist.title == "Radiohead"))
        await db.execute(update(Artist).where(Artist.title == "Radiohead").values(mbid=RADIOHEAD))
        await set_fanart_api_key(db, settings, "f" * 32)
        await db.commit()
    for left in artist_art.folder(settings).glob(f"{RADIOHEAD}*"):
        left.unlink()
    url = f"/api/libraries/{sid}/library/artists/{key}/fanart"
    page = f"/api/libraries/{sid}/library/artists/{key}"

    async def header() -> tuple[tuple[int, int], float | None]:
        body = (await owner.get(f"{url}/background")).content
        return Image.open(io.BytesIO(body)).size, (await owner.get(page)).json()["fanart"]["spot"]

    # By itself: the most liked, whole, and nothing to give.
    assert await header() == ((1600, 1600), None)
    assert RADIOHEAD not in artist_art.own_choices(settings)
    # Moved here: given, as a choice of the picture shown.
    moved = await owner.put(f"{url}/background/spot", json={"spot": 0.7}, headers=CSRF)
    assert moved.status_code == 204, moved.text
    assert artist_art.own_choices(settings)[RADIOHEAD] == {
        "background": {"id": "1", "view": {"spot": 0.7, "zoom": 1.0, "across": 0.5}}
    }
    assert await header() == ((1600, 1600), 0.7)

    async def taken(view: dict[str, object]) -> None:
        for left in artist_art.folder(settings).glob(f"{RADIOHEAD}*"):
            left.unlink()
        async with get_sessionmaker()() as db:
            await db.execute(ArtistPictureCount.__table__.delete())
            db.add(ArtistPictureCount(
                mbid=RADIOHEAD, kind="background", picture_id="2", servers=2, view=view
            ))  # fmt: skip
            await db.commit()

    # Taken from paired servers, only moved: the whole picture, shown where they had it, and
    # not given on (nobody here chose).
    await taken({"spot": 0.2, "zoom": 1.0, "across": 0.5})
    assert await header() == ((1600, 1600), 0.2)
    assert RADIOHEAD not in artist_art.own_choices(settings)
    # Zoomed into: cut round their part, which shows where it is on the picture cut.
    await taken({"spot": 0.2, "zoom": 2.0, "across": 0.5})
    # (As far in as the picture allows; their part in the middle of it.)
    assert await header() == ((1000, 562), 0.5)
    # A part moved here on that is on the picture cut, not the whole one: not given.
    moved = await owner.put(f"{url}/background/spot", json={"spot": 0.6}, headers=CSRF)
    assert moved.status_code == 204, moved.text
    assert RADIOHEAD not in artist_art.own_choices(settings)
    assert (await header())[1] == 0.6


def test_a_written_logo_is_as_big_as_fanarts() -> None:
    from PIL import Image

    # One line, far wider than fanart.tv's shape: as wide as theirs, in the middle of it.
    wide = artist_art.fit_logo(Image.new("RGBA", (3000, 400), (255, 255, 255, 255)))
    assert wide.size == artist_art.LOGO_BOX
    assert wide.getpixel((400, 0))[3] == 0 and wide.getpixel((400, 155))[3] == 255  # type: ignore[index]
    # Two lines, narrower: as tall as theirs, and no wider than it is.
    tall = artist_art.fit_logo(Image.new("RGBA", (1200, 900), (255, 255, 255, 255)))
    assert tall.size == (413, 310)


async def _radiohead(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> tuple[httpx.AsyncClient, str]:
    """The owner, and the address of Radiohead's header pictures (with its MusicBrainz ID;
    every host public)."""
    from humpback.artwork import fetch as fetch_mod

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        key = await db.scalar(select(Artist.item_key).where(Artist.title == "Radiohead"))
        await db.execute(update(Artist).where(Artist.item_key == key).values(mbid=RADIOHEAD))
        await db.commit()
    for left in artist_art.folder(get_settings()).glob(f"{RADIOHEAD}*"):  # (other tests')
        left.unlink()
    return owner, f"/api/libraries/{sid}/library/artists/{key}/fanart"


async def test_logos_from_the_image_search_have_a_see_through_background(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, url = await _radiohead(app, monkeypatch)
    monkeypatch.setattr(get_settings(), "searxng_url", "http://searxng:8080")

    def results(request: httpx.Request) -> httpx.Response:
        names = (
            ["solid"]
            if request.url.params["q"] == "radiohead bear"
            else ["clear", "solid", "gone", "text"]
        )
        return httpx.Response(200, json={"results": [
            {"img_src": f"https://logos.example.org/{name}.png", "url": "https://logos.example.org",
             "title": f"Radiohead logo {name}", "thumbnail_src": f"https://thumbs.example.org/{name}.jpg"}
            for name in names
        ]})  # fmt: skip

    searched = plex.router.get("http://searxng:8080/search").mock(side_effect=results)
    clear = plex.router.get("https://logos.example.org/clear.png").mock(
        return_value=httpx.Response(200, content=_logo(clear=True))
    )
    plex.router.get("https://logos.example.org/solid.png").mock(
        return_value=httpx.Response(200, content=_logo(clear=False))
    )
    plex.router.get("https://logos.example.org/gone.png").mock(return_value=httpx.Response(404))
    plex.router.get("https://logos.example.org/text.png").mock(
        return_value=httpx.Response(200, content=b"not a picture")
    )

    # Only the one with a see-through background (each looked at); its thumbnail is made
    # from it, not the search engine's (which loses the see-through part).
    found = (await owner.get(f"{url}/logo/search")).json()
    assert [c["label"] for c in found["candidates"]] == ["logos.example.org"]
    assert "f=" not in found["candidates"][0]["thumb"]
    # Asked again: the answer kept, nothing looked at again. (Its tokens are signed afresh
    # with the time, so they're left out: a second may have gone by.)
    again = (await owner.get(f"{url}/logo/search")).json()

    def unsigned(answer: dict) -> list[dict]:
        return [
            {k: v for k, v in c.items() if k not in ("token", "thumb")}
            for c in answer["candidates"]
        ]

    assert unsigned(again) == unsigned(found) and again["note"] == found["note"]
    assert clear.call_count == 1 and searched.call_count == 1
    # Other words; none see-through: said so.
    none = (await owner.get(f"{url}/logo/search", params={"q": "radiohead bear"})).json()
    assert none["candidates"] == [] and "see-through" in none["note"]

    # Looked at in the header before it's chosen (nothing kept), then chosen.
    token = found["candidates"][0]["token"]
    looked_at = await owner.get(f"{url}/logo/draft", params={"token": token})
    assert looked_at.status_code == 200 and looked_at.headers["content-type"] == "image/png"
    assert (await owner.get(f"{url}/logo/choices")).json()["chosen"] is None
    chose = await owner.put(f"{url}/logo", json={"token": token}, headers=CSRF)
    assert chose.status_code == 204, chose.text
    assert (await owner.get(f"{url}/logo/choices")).json()["chosen"] == "search"
    assert artist_art.see_through((await owner.get(f"{url}/logo")).content)


async def test_a_chosen_logo_is_adjusted_from_how_it_was_chosen(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, url = await _radiohead(app, monkeypatch)
    raw = {**CSRF, "content-type": "application/octet-stream"}

    def middle(body: bytes) -> tuple[int, ...]:
        return tuple(Image.open(io.BytesIO(body)).convert("RGBA").getpixel((400, 155)))  # type: ignore[arg-type]

    def corner(body: bytes) -> int:
        return int(Image.open(io.BytesIO(body)).convert("RGBA").getpixel((5, 5))[3])  # type: ignore[index]

    # Nothing chosen: nothing to adjust.
    nothing = await owner.put(f"{url}/logo/adjust", json={"invert": True}, headers=CSRF)
    assert nothing.status_code == 422 and "Choose a logo" in nothing.json()["detail"]

    assert (
        await owner.post(f"{url}/logo", content=_logo(clear=True), headers=raw)
    ).status_code == 204
    versions = len((await owner.get(f"{url}/logo/versions")).json()["versions"])
    assert middle((await owner.get(f"{url}/logo")).content) == (255, 255, 255, 255)

    # Inverted: the white logo turns black, its background stays see-through.
    assert (
        await owner.put(f"{url}/logo/adjust", json={"invert": True}, headers=CSRF)
    ).status_code == 204
    shown = (await owner.get(f"{url}/logo")).content
    assert middle(shown) == (0, 0, 0, 255) and corner(shown) == 0
    assert (await owner.get(f"{url}/logo/choices")).json()["adjust"]["invert"] is True
    # The logo before adjusting is kept, for the editor to draw adjustments over.
    assert middle((await owner.get(f"{url}/logo/plain")).content) == (255, 255, 255, 255)
    assert len((await owner.get(f"{url}/logo/versions")).json()["versions"]) == versions + 1

    # Adjusted again: from the logo as chosen, not the inverted one.
    tint = {"tint": "#ff0000"}
    assert (await owner.put(f"{url}/logo/adjust", json=tint, headers=CSRF)).status_code == 204
    assert middle((await owner.get(f"{url}/logo")).content) == (255, 102, 102, 255)

    # Nothing changed: the logo as it was chosen.
    assert (await owner.put(f"{url}/logo/adjust", json={}, headers=CSRF)).status_code == 204
    assert middle((await owner.get(f"{url}/logo")).content) == (255, 255, 255, 255)
    assert (await owner.get(f"{url}/logo/choices")).json()["adjust"] is None

    # Another logo chosen: it isn't adjusted (the last one's adjusting says nothing about it).
    assert (
        await owner.put(f"{url}/logo/adjust", json={"white": True}, headers=CSRF)
    ).status_code == 204
    assert (
        await owner.post(f"{url}/logo", content=_logo(clear=True, shade=40), headers=raw)
    ).status_code == 204
    assert (await owner.get(f"{url}/logo/choices")).json()["adjust"] is None


def test_a_logos_adjustments() -> None:
    from humpback.artwork.images import LogoAdjust, adjust_logo

    img = Image.new("RGBA", (4, 1), (0, 0, 0, 0))
    img.putpixel((0, 0), (200, 100, 50, 255))
    img.putpixel((1, 0), (100, 100, 100, 128))
    img.putpixel((2, 0), (250, 250, 250, 0))  # (see-through: left out of the contrast)
    out = io.BytesIO()
    img.save(out, "PNG")
    data = out.getvalue()

    def pixels(**how: object) -> list[tuple[int, ...]]:
        made = Image.open(io.BytesIO(adjust_logo(data, LogoAdjust.model_validate(how))))
        return [tuple(made.getpixel((x, 0))) for x in range(3)]  # type: ignore[arg-type]

    assert LogoAdjust().plain() and not LogoAdjust(contrast=1.2).plain()
    assert pixels(white=True)[:2] == [(255, 255, 255, 255), (255, 255, 255, 128)]
    assert pixels(greyscale=True)[0] == (124, 124, 124, 255)  # (0.299 R + 0.587 G + 0.114 B)
    assert pixels(invert=True)[0] == (55, 155, 205, 255)
    # Contrast round the visible part's mean grey (124.2 and 100: 112.1).
    assert pixels(contrast=2.0)[:2] == [(255, 88, 0, 255), (88, 88, 88, 128)]
    assert pixels(tint="#0000ff")[0] == (80, 40, 50, 255)
    assert pixels(white=True, invert=True)[2][3] == 0  # (see-through stays so)


async def test_header_pictures_from_a_picture_plugin(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plugin of header pictures is asked by the artist's MusicBrainz ID, and one of its
    pictures is chosen as a found one is."""
    from tests.test_plugins import PICTURES, _file

    owner, url = await _radiohead(app, monkeypatch)
    sid, key = url.split("/")[3], url.split("/")[6]
    headers = {
        **PICTURES,
        "id": "example-headers",
        "name": "Example Headers",
        "ask": {"url": "https://covers.example.net/artist/{artist.mbid}", "by": "artist"},
        "answer": {"pictures": "header", "items": "$.pictures[*]", "fields": {"url": "$"}},
    }
    plex.router.get(f"https://covers.example.net/artist/{RADIOHEAD}").mock(
        return_value=httpx.Response(200, json={"pictures": ["https://img.example.net/wide.jpg"]})
    )
    out = io.BytesIO()
    Image.new("RGB", (1920, 1080), (20, 40, 60)).save(out, "JPEG")
    plex.router.get("https://img.example.net/wide.jpg").mock(
        return_value=httpx.Response(200, content=out.getvalue())
    )
    await owner.post("/api/admin/plugins/file", json={"text": _file(headers)}, headers=CSRF)
    await owner.put("/api/admin/plugins/example-headers", json={"on": True}, headers=CSRF)

    asked = f"/api/libraries/{sid}/artwork/artists/{key}/plugins/example-headers"
    found = (await owner.get(asked)).json()["candidates"]
    assert [(c["width"], c["height"]) for c in found] == [(1920, 1080)]
    chose = await owner.put(f"{url}/background", json={"token": found[0]["token"]}, headers=CSRF)
    assert chose.status_code == 204
    assert (await owner.get(f"{url}/background/choices")).json()["chosen"] == "search"
