# ruff: noqa: E501 (the services' answers, as they come)
"""Library → Artwork → Album covers: measuring Plex's covers, the albums most in need,
covers from open sources, and saving one to Plex."""

from __future__ import annotations

import base64
import io
import re
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image
from sqlalchemy import update

from humpback import tidal as tidal_api
from humpback.artwork import covers, sources
from humpback.artwork import fetch as fetch_mod
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Album
from tests.fakes import CSRF, SERVER_URI, FakePlex
from tests.own import chosen_pictures, owner_with_own_library, signed_in

pytestmark = pytest.mark.db


def jpeg(width: int, height: int, colour: str = "navy") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(out, "JPEG")
    return out.getvalue()


# The fake library's covers: OK Computer big, OKNOTOK small, Secret Album wide; Dummy has none.
# (A cover is kept at 1000 px at most.)
SIZES = {200: (1000, 1000), 201: (300, 300), 203: (1000, 800)}
DEEZER_COVER = "https://cdn-images.dzcdn.net/images/cover/abc/1000x1000-000000-80-0-0.jpg"
RG = "b1392450-e666-3926-a536-22c65f834433"


@pytest.fixture
def web(plex: FakePlex, monkeypatch: pytest.MonkeyPatch) -> dict[str, list[httpx.Request]]:
    """Plex's cover images, and the open cover sources, on public addresses."""

    async def resolve(host: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(fetch_mod, "resolver", resolve)
    monkeypatch.setattr(sources, "MB_INTERVAL", 0)
    tidal_api._tokens.clear()
    asked: dict[str, list[httpx.Request]] = {"deezer": [], "tidal": [], "musicbrainz": []}
    r = plex.router

    def thumb(request: httpx.Request) -> httpx.Response:
        key = int(request.url.path.split("/")[3])
        size = SIZES.get(key, (1000, 1000))
        return httpx.Response(200, content=jpeg(*size), headers={"content-type": "image/jpeg"})

    r.get(url__regex=rf"{re.escape(SERVER_URI)}/library/metadata/\d+/thumb/\d+").mock(
        side_effect=thumb
    )

    def deezer(request: httpx.Request) -> httpx.Response:
        asked["deezer"].append(request)
        return httpx.Response(200, json={"data": [
            {"title": "Pablo Honey", "artist": {"name": "Radiohead"}, "cover_xl": "https://cdn-images.dzcdn.net/images/cover/zzz/1000x1000-000000-80-0-0.jpg", "cover_big": None},
            {"title": "OK Computer OKNOTOK 1997 2017", "artist": {"name": "Radiohead"}, "cover_xl": DEEZER_COVER, "cover_big": DEEZER_COVER.replace("1000x1000", "500x500")},
        ]})  # fmt: skip

    r.get("https://api.deezer.com/search/album").mock(side_effect=deezer)
    r.get(url__regex=r"https://cdn-images\.dzcdn\.net/.*").mock(
        return_value=httpx.Response(
            200, content=jpeg(1000, 1000), headers={"content-type": "image/jpeg"}
        )
    )
    r.get("https://itunes.apple.com/search").mock(return_value=httpx.Response(200, json={"results": [
        {"collectionName": "OK Computer OKNOTOK 1997 2017", "artistName": "Radiohead", "releaseDate": "2017-06-23T07:00:00Z",
         "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/Music/x/cover.jpg/100x100bb.jpg"},
        {"collectionName": "OK Computer OKNOTOK (Remastered)", "artistName": "Radiohead", "releaseDate": "2017-06-23T07:00:00Z",
         "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/Music/exact/cover.jpg/100x100bb.jpg"},
    ]}))  # fmt: skip
    # Images: Apple sends its 1400 px original when asked for 3000; the archive's are big.
    r.get(url__regex=r"https://is1-ssl\.mzstatic\.com/.*").mock(
        return_value=httpx.Response(
            200, content=jpeg(1400, 1400), headers={"content-type": "image/jpeg"}
        )
    )
    r.get("https://coverartarchive.org/release/r1/1.jpg").mock(
        return_value=httpx.Response(
            200, content=jpeg(1200, 1200), headers={"content-type": "image/jpeg"}
        )
    )
    r.get("https://coverartarchive.org/release/r1/2.jpg").mock(
        return_value=httpx.Response(
            200, content=jpeg(800, 600), headers={"content-type": "image/jpeg"}
        )
    )

    def musicbrainz(request: httpx.Request) -> httpx.Response:
        asked["musicbrainz"].append(request)
        return httpx.Response(200, json={"release-groups": [
            {"id": RG, "score": 100, "title": "OK Computer OKNOTOK 1997 2017",
             "artist-credit": [{"name": "Radiohead", "joinphrase": ""}]},
        ]})  # fmt: skip

    r.get("https://musicbrainz.org/ws/2/release-group").mock(side_effect=musicbrainz)
    r.get(f"https://coverartarchive.org/release-group/{RG}").mock(return_value=httpx.Response(200, json={"images": [
        {"front": False, "types": ["Back"], "image": "https://coverartarchive.org/release/r1/2.jpg", "thumbnails": {"500": "https://coverartarchive.org/release/r1/2-500.jpg"}},
        {"front": True, "types": ["Front"], "image": "https://coverartarchive.org/release/r1/1.jpg", "thumbnails": {"500": "https://coverartarchive.org/release/r1/1-500.jpg"}},
    ]}))  # fmt: skip

    def tidal_token(request: httpx.Request) -> httpx.Response:
        expected = "Basic " + base64.b64encode(b"tidalclient1:tidal-secret").decode()
        if (
            request.headers.get("authorization") != expected
            or b"client_credentials" not in request.content
        ):
            return httpx.Response(401, json={"error": "invalid_client"})
        return httpx.Response(200, json={"access_token": "tt", "expires_in": 3600})

    r.post("https://auth.tidal.com/v1/oauth2/token").mock(side_effect=tidal_token)

    def tidal(request: httpx.Request) -> httpx.Response:
        asked["tidal"].append(request)
        assert request.headers["authorization"] == "Bearer tt"
        if request.url.path.endswith("/searchResults"):
            return httpx.Response(200, json={"data": [{"id": "q", "type": "searchResults", "relationships": {
                "albums": {"data": [{"id": "77", "type": "albums"}]}}}]})  # fmt: skip
        return httpx.Response(200, json={
            "data": [{"id": "77", "type": "albums", "attributes": {"title": "OK Computer OKNOTOK 1997 2017"},
                      "relationships": {"artists": {"data": [{"id": "9", "type": "artists"}]},
                                        "coverArt": {"data": [{"id": "art1", "type": "artworks"}]}}}],
            "included": [
                {"id": "9", "type": "artists", "attributes": {"name": "Radiohead"}},
                {"id": "art1", "type": "artworks", "attributes": {"mediaType": "IMAGE", "files": [
                    {"href": "https://resources.tidal.com/images/a/1280x1280.jpg", "meta": {"width": 1280, "height": 1280}},
                    {"href": "https://resources.tidal.com/images/a/320x320.jpg", "meta": {"width": 320, "height": 320}},
                ]}},
            ],
        })  # fmt: skip

    r.get(url__regex=r"https://openapi\.tidal\.com/v2/.*").mock(side_effect=tidal)
    return asked


async def library(app: FastAPI, *, dummy: bool = False) -> tuple[httpx.AsyncClient, int]:
    """The owner with the library, its albums' covers kept in the sizes above (Dummy with
    none, unless `dummy`)."""
    from humpback.library_client import _keep
    from tests.own import _sha1

    owner, sid = await owner_with_own_library(app)
    for album in (200, 201, 202, 203):
        _keep(get_settings().data_dir, jpeg(*SIZES.get(album, (1000, 1000))), _sha1(album))
    if not dummy:
        async with get_sessionmaker()() as db:
            await db.execute(update(Album).where(Album.item_key == 202).values(thumb=None))
            await db.commit()
    return owner, sid


async def measure() -> int:
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        return await covers.measure_covers(db, http, get_settings())


async def test_album_covers(
    app: FastAPI, plex: FakePlex, web: dict[str, list[httpx.Request]]
) -> None:
    owner, sid = await library(app)
    base = f"/api/libraries/{sid}/artwork/albums"

    # Before measuring: not checked yet (and a measuring run is queued).
    first = (await owner.get(base, params={"show": "all"})).json()
    assert first["counts"]["unchecked"] == 3 and first["counts"]["missing"] == 1
    assert await measure() == 3
    assert await measure() == 0  # each cover once (until it changes)

    # The ones that most need a better cover: none first, then the smallest.
    needs = (await owner.get(base)).json()
    assert [(a["title"], a["state"], a["width"]) for a in needs["items"]] == [
        ("Dummy", "missing", None),
        ("OK Computer OKNOTOK", "low", 300),
    ]
    assert needs["counts"] == {"missing": 1, "low": 1, "ok": 2, "unchecked": 0, "kept": 0}
    assert needs["items"][1]["artist"] == "Radiohead"
    wide = next(
        a
        for a in (await owner.get(base, params={"show": "all"})).json()["items"]
        if a["item_key"] == 203
    )
    assert (wide["width"], wide["height"], wide["state"]) == (1000, 800, "ok")  # 800 px is fine
    # One album, as the list has it (for the album's page).
    one = (await owner.get(f"{base}/201")).json()
    assert (one["title"], one["artist"], one["state"], one["width"]) == (
        "OK Computer OKNOTOK", "Radiohead", "low", 300,
    )  # fmt: skip
    assert (await owner.get(f"{base}/999")).status_code == 404

    # Low resolution can start higher: under 1000 px, the 1200 x 800 cover is low too.
    strict = (await owner.get(base, params={"low_px": 1000})).json()
    assert 203 in [a["item_key"] for a in strict["items"]]
    assert strict["counts"]["low"] > needs["counts"]["low"]
    assert (await owner.get(base, params={"low_px": 700})).status_code == 422
    # Fine: the covers that are big enough (to upgrade when a bigger one exists).
    fine = (await owner.get(base, params={"show": "ok"})).json()
    assert sorted(a["item_key"] for a in fine["items"]) == [200, 203]
    assert {a["state"] for a in fine["items"]} == {"ok"}
    # Newest in Plex first.
    added = (await owner.get(base, params={"show": "all", "sort": "added"})).json()["items"]
    assert [a["item_key"] for a in added] == [203, 202, 201, 200]
    assert added[0]["added_at"] is not None

    # Sources: Deezer (the matching album first, 1000 px), iTunes (up to 3000 px), the Cover
    # Art Archive (release group found on MusicBrainz by name; front first).
    album = f"{base}/201"
    deezer = (await owner.get(f"{album}/candidates", params={"source": "deezer"})).json()
    top = deezer["candidates"][0]
    assert (top["label"], top["width"]) == (
        "OK Computer OKNOTOK 1997 2017 · Radiohead", 1000,
    )  # fmt: skip
    assert parse_qs(urlsplit(str(web["deezer"][0].url)).query)["q"] == [
        'artist:"Radiohead" album:"OK Computer OKNOTOK"'
    ]
    itunes = (await owner.get(f"{album}/candidates", params={"source": "itunes"})).json()
    # Measured: Apple sent its 1400 px original (asked for 3000).
    assert [(c["width"], c["height"], c["up_to"]) for c in itunes["candidates"]] == [
        (1400, 1400, None),
        (1400, 1400, None),
    ]
    caa = (await owner.get(f"{album}/candidates", params={"source": "coverartarchive"})).json()
    # The archive doesn't say how big its images are: read from the start of each.
    assert [(c["label"], c["width"], c["height"]) for c in caa["candidates"]] == [
        ("Front", 1200, 1200),
        ("Back", 800, 600),
    ]
    await owner.get(f"{album}/candidates", params={"source": "coverartarchive"})
    assert len(web["musicbrainz"]) == 1  # the release group found is remembered

    # Tidal: needs an admin's client ID and secret (checked with Tidal).
    tidal = (await owner.get(f"{album}/candidates", params={"source": "tidal"})).json()
    assert tidal["candidates"] == [] and "Tidal isn't set up" in tidal["note"]
    # The sources offered: the open ones, and the ones set up (not Tidal yet, nor web search).
    offered = (await owner.get(f"{base}/sources")).json()["sources"]
    assert offered == ["deezer", "itunes", "coverartarchive"]
    wrong = await owner.put(
        "/api/admin/tidal",
        json={"client_id": "tidalclient1", "client_secret": "nope-nope"},
        headers=CSRF,
    )
    assert wrong.status_code == 400
    ok = await owner.put(
        "/api/admin/tidal",
        json={"client_id": "tidalclient1", "client_secret": "tidal-secret"},
        headers=CSRF,
    )
    assert ok.json() == {"configured": True, "client_id": "tidalclient1"}
    assert "tidal" in (await owner.get(f"{base}/sources")).json()["sources"]
    tidal = (await owner.get(f"{album}/candidates", params={"source": "tidal"})).json()
    assert [(c["label"], c["width"]) for c in tidal["candidates"]] == [
        ("OK Computer OKNOTOK 1997 2017 · Radiohead", 1280)
    ]
    assert parse_qs(urlsplit(str(web["tidal"][0].url)).query)["filter[query]"] == [
        "Radiohead OK Computer OKNOTOK"
    ]
    assert parse_qs(urlsplit(str(web["tidal"][1].url)).query)["filter[id]"] == ["77"]

    # Preview, then save the Deezer cover: measured straight away, out of the list.
    token = deezer["candidates"][0]["token"]
    shown = await owner.post(
        f"{album}/preview", json={"source": {"kind": "candidate", "token": token}}, headers=CSRF
    )
    assert shown.status_code == 200 and shown.headers["x-image-width"] == "1000"
    saved = await owner.post(
        f"{album}/apply", json={"source": {"kind": "candidate", "token": token}}, headers=CSRF
    )
    assert saved.status_code == 200, saved.text
    assert (saved.json()["width"], saved.json()["state"], saved.json()["source"]) == (
        1000,
        "ok",
        "deezer",
    )
    assert 201 in await chosen_pictures("album")
    assert [a["title"] for a in (await owner.get(base)).json()["items"]] == ["Dummy"]
    # Recently changed: the one just saved first, the rest by name.
    changed = (await owner.get(base, params={"show": "all", "sort": "changed"})).json()["items"]
    assert changed[0]["item_key"] == 201 and changed[0]["applied_at"] is not None
    assert all(a["applied_at"] is None for a in changed[1:])

    # A wide image cropped to a square.
    async def upload(data: bytes) -> str:
        resp = await owner.post(
            f"/api/libraries/{sid}/artwork/uploads", content=data,
            headers={**CSRF, "content-type": "application/octet-stream"},
        )  # fmt: skip
        return str(resp.json()["upload_id"])

    wide_upload = await upload(jpeg(1600, 900))
    square = await owner.post(
        f"{base}/202/preview",
        json={"source": {"kind": "upload", "upload_id": wide_upload}, "square": True},
        headers=CSRF,
    )
    assert (square.headers["x-image-width"], square.headers["x-image-height"]) == ("900", "900")
    huge = await upload(jpeg(4000, 4000))
    big = await owner.post(
        f"{base}/202/preview", json={"source": {"kind": "upload", "upload_id": huge}}, headers=CSRF
    )
    assert big.headers["x-image-width"] == "3000"  # at most 3000 px

    # "Keep it": out of the lists to improve.
    assert (
        await owner.put(f"{base}/202/keep", json={"kept": True}, headers=CSRF)
    ).status_code == 204
    after = (await owner.get(base)).json()
    assert after["items"] == [] and after["counts"]["kept"] == 1

    # Only the server's owner.
    friend = await signed_in(app, "friend", admin=owner)
    assert (await friend.get(base)).status_code in (403, 404)


async def test_covers_from_a_picture_plugin(
    app: FastAPI, plex: FakePlex, web: dict[str, list[httpx.Request]]
) -> None:
    """A cover plugin that's on is one more tab, asked for the album by its release group,
    its covers measured (only those on its own hosts). One chosen is saved as the plugin's,
    by its name, and stays when the plugin is removed."""
    from tests.test_plugins import PICTURES, _file

    owner, sid = await library(app)
    base = f"/api/libraries/{sid}/artwork/albums"
    plex.router.get(f"https://covers.example.net/album/{RG}").mock(
        return_value=httpx.Response(200, json={
            "best": {"image": "https://img.example.net/big.jpg"},
            "more": [{"image": "https://elsewhere.example.org/x.jpg"}],
        })
    )  # fmt: skip
    plex.router.get("https://img.example.net/big.jpg").mock(
        return_value=httpx.Response(
            200, content=jpeg(1400, 1400), headers={"content-type": "image/jpeg"}
        )
    )
    asked = f"{base}/201/plugins/example-covers"
    assert (await owner.get(asked)).status_code == 404  # (not added)
    await owner.post("/api/admin/plugins/file", json={"text": _file(PICTURES)}, headers=CSRF)
    assert (await owner.get(asked)).status_code == 404  # (not on)
    await owner.put("/api/admin/plugins/example-covers", json={"on": True}, headers=CSRF)
    on = (await owner.get("/api/about/plugins")).json()
    assert [(p["source"], p["pictures"]) for p in on] == [("plugin:example-covers", "cover")]

    found = (await owner.get(asked)).json()
    assert [(c["width"], c["height"]) for c in found["candidates"]] == [(1400, 1400)]
    token = found["candidates"][0]["token"]
    saved = await owner.post(
        f"{base}/201/apply", json={"source": {"kind": "candidate", "token": token}}, headers=CSRF
    )
    assert saved.status_code == 200, saved.text
    assert (saved.json()["source"], saved.json()["source_name"]) == (
        "plugin:example-covers",
        "Example Covers",
    )
    # Asked about an artist, a cover plugin says what it finds.
    wrong = await owner.get(f"/api/libraries/{sid}/artwork/artists/100/plugins/example-covers")
    assert wrong.status_code == 404 and "finds covers" in wrong.json()["detail"]

    assert (
        await owner.delete("/api/admin/plugins/example-covers", headers=CSRF)
    ).status_code == 204
    kept = (await owner.get(f"{base}/201")).json()
    assert (kept["source"], kept["state"]) == ("plugin:example-covers", "ok")


async def test_best_match(
    app: FastAPI,
    plex: FakePlex,
    web: dict[str, list[httpx.Request]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The best match: the biggest cover of this very album (same title, remaster notes
    aside, and artist) at least 1000 x 1000, from Deezer, iTunes, Tidal and the archive."""
    from humpback.worker import artwork_job

    monkeypatch.setattr(covers, "BEST_PACE", 0)
    owner, sid = await library(app)
    await measure()
    base = f"/api/libraries/{sid}/artwork/albums"

    # The sources to use, and the one albums open on, are the user's preferences.
    me = (await owner.get("/api/auth/me")).json()["preferences"]
    assert (me["cover_source"], me["best_cover_sources"]) == (
        "deezer", ["deezer", "itunes", "tidal", "coverartarchive", "servers"],
    )  # fmt: skip
    prefs = {**me, "cover_source": "itunes", "best_cover_sources": ["deezer", "coverartarchive"]}
    saved = await owner.put("/api/auth/me/preferences", json=prefs, headers=CSRF)
    assert saved.json()["preferences"]["cover_source"] == "itunes"
    none_chosen = {**prefs, "best_cover_sources": []}
    assert (
        await owner.put("/api/auth/me/preferences", json=none_chosen, headers=CSRF)
    ).status_code == 422
    # A picture plugin's tab is kept apart: the built-in sources' lists stay as apps know them.
    plugin_tab = {**prefs, "cover_source": "plugin:example-covers"}
    assert (
        await owner.put("/api/auth/me/preferences", json=plugin_tab, headers=CSRF)
    ).status_code == 422
    with_plugin = {
        **prefs,
        "cover_plugin_default": "plugin:example-covers",
        "cover_plugin_tabs": ["plugin:example-covers", "plugin:more-covers"],
    }
    kept = (await owner.put("/api/auth/me/preferences", json=with_plugin, headers=CSRF)).json()
    assert (kept["preferences"]["cover_source"], kept["preferences"]["cover_plugin_default"]) == (
        "itunes", "plugin:example-covers",
    )  # fmt: skip
    prefs = {**prefs, "cover_plugin_default": None, "cover_plugin_tabs": []}
    assert (await owner.put("/api/auth/me/preferences", json=prefs, headers=CSRF)).json()[
        "preferences"
    ]["cover_plugin_default"] is None
    # Without iTunes: the archive's 1200 px front cover.
    archive = (await owner.post(f"{base}/201/best", headers=CSRF)).json()
    assert (archive["outcome"], archive["source"], archive["width"]) == (
        "applied",
        "coverartarchive",
        1200,
    )
    await owner.put(
        "/api/auth/me/preferences",
        json={**prefs, "best_cover_sources": ["deezer", "itunes", "coverartarchive"]},
        headers=CSRF,
    )

    # OKNOTOK: Deezer has only the 1997-2017 edition (not this album); iTunes has it at
    # 1400 px, the archive at 1200: iTunes wins (bigger than the 1200 px one saved).
    best = (await owner.post(f"{base}/201/best", headers=CSRF)).json()
    assert (best["outcome"], best["source"], best["width"], best["height"]) == (
        "applied", "itunes", 1400, 1400,
    )  # fmt: skip
    assert (best["cover"]["width"], best["cover"]["state"], best["cover"]["source"]) == (
        1400, "ok", "itunes",
    )  # fmt: skip
    chosen = (await chosen_pictures("album"))[201]
    # Asked again: the one it has is as big already, so nothing is saved.
    again = (await owner.post(f"{base}/201/best", headers=CSRF)).json()
    assert again["outcome"] == "already" and (await chosen_pictures("album"))[201] == chosen

    # Dummy: nothing anywhere is this album.
    none = (await owner.post(f"{base}/202/best", headers=CSRF)).json()
    assert (none["outcome"], none["cover"], none["source"]) == ("not_found", None, None)

    # Every album the list shows, in the background.
    started = await owner.post(
        f"{base}/best", json={"show": "needs", "sources": ["deezer", "itunes"]}, headers=CSRF
    )
    assert started.status_code == 201, started.text
    job = started.json()
    assert job["kind"] == "covers"
    await artwork_job.func(job_id=job["id"])  # what the worker runs
    [done] = (await owner.get(f"/api/libraries/{sid}/artwork/jobs")).json()[:1]
    assert (done["status"], done["progress"]) == ("succeeded", {"done": 1, "total": 1})
    assert done["stats"] == {"applied": 0, "not_found": 1, "already": 0, "failed": 0}
    nothing = await owner.post(f"{base}/best", json={"show": "low"}, headers=CSRF)
    assert nothing.status_code == 422  # OKNOTOK isn't low any more

    # The ticked albums only, whatever the filter (a cover is only replaced by a bigger one).
    ticked = await owner.post(
        f"{base}/best",
        json={"show": "ok", "item_keys": [202], "sources": ["deezer", "itunes"]},
        headers=CSRF,
    )
    assert ticked.status_code == 201, ticked.text
    await artwork_job.func(job_id=ticked.json()["id"])
    [done] = (await owner.get(f"/api/libraries/{sid}/artwork/jobs")).json()[:1]
    assert (done["status"], done["progress"]) == ("succeeded", {"done": 1, "total": 1})

    # An admin can turn the open sources off: gone from the page and from best matches.
    sources = (await owner.get("/api/admin/cover-sources")).json()
    assert sources == dict.fromkeys(
        ("deezer", "itunes", "coverartarchive", "search", "upload"), True
    )
    assert (await owner.get(f"{base}/sources")).json()["upload"] is True
    off = sources | {"deezer": False, "itunes": False, "search": False, "upload": False}
    assert (await owner.put("/api/admin/cover-sources", json=off, headers=CSRF)).json() == off
    usable = (await owner.get(f"{base}/sources")).json()
    assert "deezer" not in usable["sources"]
    # (So can the web search and uploads be: neither is offered, for covers or artists.)
    assert (usable["upload"], usable["search"]) == (False, False)
    for url, args in (
        (f"{base}/201/candidates", {"source": "search"}),
        (f"/api/libraries/{sid}/artwork/artists/101/candidates", {"source": "search"}),
    ):
        assert (await owner.get(url, params=args)).status_code == 409, url
    no_upload = await owner.post(
        f"/api/libraries/{sid}/artwork/uploads", content=b"x", headers=CSRF
    )
    assert no_upload.status_code == 409
    refused = await owner.get(f"{base}/201/candidates", params={"source": "deezer"})
    assert refused.status_code == 409
    only_off = await owner.post(
        f"{base}/best", json={"show": "needs", "sources": ["deezer", "itunes"]}, headers=CSRF
    )
    assert only_off.status_code == 422 and "turned off" in only_off.text


async def test_a_cover_is_measured_as_it_is_not_as_kept(
    app: FastAPI, plex: FakePlex, web: dict[str, list[httpx.Request]]
) -> None:
    """A cover bigger than covers are kept at reads as its own size, not the kept copy's."""
    from sqlalchemy import select

    from humpback.db.models import AlbumCover
    from humpback.library_client import _keep
    from tests.own import _sha1

    await library(app)
    _keep(get_settings().data_dir, jpeg(3000, 2000), _sha1(200))
    await measure()
    async with get_sessionmaker()() as db:
        row = await db.scalar(select(AlbumCover).where(AlbumCover.item_key == 200))
    assert row is not None and (row.width, row.height) == (3000, 2000)
