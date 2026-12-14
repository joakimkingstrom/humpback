"""Album covers between paired servers: covers chosen from a source, given by the album's
MusicBrainz ID; albums with no cover here given one (humpback.federation.friends_artwork)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import own_pictures
from humpback.artwork import covers
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Album, AlbumCover, FriendCover
from humpback.federation import friends_artwork
from tests.fakes import CSRF, FakePlex
from tests.test_album_covers import jpeg
from tests.test_friends_words import URL, Friend, _kind, _switch, _taken
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_shared_libraries import _get, _pair

pytestmark = pytest.mark.db

OK_COMPUTER = "22222222-2222-4222-8222-222222222222"
ELSEWHERE = "99999999-9999-4999-8999-999999999999"
PICTURE = "ab" * 20


async def _album(sid: int) -> Album:
    async with get_sessionmaker()() as db:
        album = await db.scalar(
            select(Album).where(Album.library_id == sid, Album.mbid == OK_COMPUTER)
        )
        assert album is not None
        return album


async def _cover(sid: int) -> tuple[str | None, str | None, int | None]:
    album = await _album(sid)
    async with get_sessionmaker()() as db:
        cover = await db.scalar(
            select(AlbumCover).where(
                AlbumCover.library_id == sid, AlbumCover.item_key == album.item_key
            )
        )
        return album.thumb, cover.source if cover else None, cover.width if cover else None


async def _held() -> set[tuple[str, str]]:
    async with get_sessionmaker()() as db:
        return {(r.mbid, r.picture) for r in await db.scalars(select(FriendCover))}


async def test_an_album_with_no_cover_is_given_a_paired_servers(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    assert (await _cover(sid))[0] is None
    away, peer = await _pair(owner, plex)
    Friend(
        away,
        plex,
        {
            f"covers/{OK_COMPUTER}": {
                "picture": PICTURE,
                "width": 1400,
                "height": 1400,
                "source": "deezer",
            },
            f"covers/{ELSEWHERE}": {
                "picture": "cd" * 20,
                "width": 900,
                "height": 900,
                "source": "itunes",
            },  # (not an album here)
        },
        kind=friends_artwork,
    )
    fetched: list[httpx.Request] = []

    def picture(request: httpx.Request) -> httpx.Response:
        fetched.append(request)
        return httpx.Response(200, content=jpeg(1400, 1400), headers={"content-type": "image/jpeg"})

    plex.router.get(f"{away.address}{friends_artwork.PICTURE_PATH}/{PICTURE}").mock(
        side_effect=picture
    )

    # Not taken until an admin says so.
    kind = _kind((await owner.get(URL)).json()["peers"][0], "artwork")
    assert (kind["take"], kind["give"], kind["held"]) == (False, True, 0)
    await _taken()
    assert await _held() == set()
    assert fetched == []

    # Taken: what it gives for albums here is kept, and the album with no cover gets it.
    await _switch(owner, peer, "artwork", take=True)
    await _taken()
    assert await _held() == {(OK_COMPUTER, PICTURE)}
    thumb, source, width = await _cover(sid)
    assert thumb is not None and thumb.startswith("/own/")
    assert (source, width) == (f"friend:{peer}", 1400)
    assert friends_artwork.peer_of(source) == peer
    assert len(fetched) == 1 and "signature" in fetched[0].headers
    kind = _kind((await owner.get(URL)).json()["peers"][0], "artwork")
    assert (kind["held"], kind["problem"]) == (1, None)

    # An album with a cover isn't given another.
    await _taken()
    assert len(fetched) == 1

    # Not taken any more: what it said goes, the cover it gave stays.
    kind = await _switch(owner, peer, "artwork", take=False)
    assert (kind["take"], kind["held"]) == (False, 0)
    assert await _held() == set()
    assert (await _cover(sid))[:2] == (thumb, f"friend:{peer}")


async def _measured(sid: int, width: int, *, kept: bool = False) -> str:
    """OK Computer with a cover of its own, measured: `width` square."""
    album = await _album(sid)
    async with get_sessionmaker()() as db:
        album = await db.merge(album)
        thumb = await own_pictures.choose(
            db, get_settings().data_dir, album, jpeg(width, width, "maroon")
        )
        await covers._save_size(
            db, sid, album.item_key, thumb, (width, width), dt.datetime.now(dt.UTC),
            source="upload", kept=kept,
        )  # fmt: skip
        await db.commit()
    return thumb


async def test_a_low_resolution_cover_is_filled_too(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    says = {
        f"covers/{OK_COMPUTER}": {
            "picture": PICTURE, "width": 1400, "height": 1400, "source": "deezer",
        },
    }  # fmt: skip
    Friend(away, plex, says, kind=friends_artwork)
    fetched: list[httpx.Request] = []

    def picture(request: httpx.Request) -> httpx.Response:
        fetched.append(request)
        return httpx.Response(200, content=jpeg(1400, 1400), headers={"content-type": "image/jpeg"})

    plex.router.get(f"{away.address}{friends_artwork.PICTURE_PATH}/{PICTURE}").mock(
        side_effect=picture
    )
    await _switch(owner, peer, "artwork", take=True)

    # 800 pixels is fine under the 600 limit: kept.
    mine = await _measured(sid, 800)
    await _taken()
    assert (await _cover(sid))[:2] == (mine, "upload")
    assert fetched == []

    # Marked as fine as it is: kept, whatever its size.
    mine = await _measured(sid, 300, kept=True)
    await _taken()
    assert (await _cover(sid))[:2] == (mine, "upload")
    assert fetched == []

    # Under the owner's limit (1000), and the paired server's is bigger: replaced.
    mine = await _measured(sid, 800)
    put = await owner.put("/api/auth/me/preferences", json={"cover_low_px": 1000}, headers=CSRF)
    assert put.status_code == 200, put.text
    await _taken()
    thumb, source, width = await _cover(sid)
    assert thumb != mine and (source, width) == (f"friend:{peer}", 1400)
    assert len(fetched) == 1

    # Not when the paired server's is no bigger.
    put = await owner.put("/api/auth/me/preferences", json={"cover_low_px": 1500}, headers=CSRF)
    assert put.status_code == 200, put.text
    await _taken()
    assert len(fetched) == 1


async def test_a_paired_servers_cover_is_offered_on_album_covers(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    name = (await owner.get(URL)).json()["peers"][0]["name"]
    says = {
        f"covers/{OK_COMPUTER}": {
            "picture": PICTURE, "width": 1400, "height": 1400, "source": "deezer",
        },
    }  # fmt: skip
    Friend(away, plex, says, kind=friends_artwork)
    fetched: list[httpx.Request] = []

    def picture(request: httpx.Request) -> httpx.Response:
        fetched.append(request)
        return httpx.Response(200, content=jpeg(1400, 1400), headers={"content-type": "image/jpeg"})

    plex.router.get(f"{away.address}{friends_artwork.PICTURE_PATH}/{PICTURE}").mock(
        side_effect=picture
    )
    base = f"/api/libraries/{mine}/artwork/albums"
    album = await _album(sid)
    candidates = f"{base}/{album.item_key}/candidates"
    # A good cover of its own: not replaced, only offered.
    await _measured(sid, 1200)
    assert "servers" not in (await owner.get(f"{base}/sources")).json()["sources"]
    await _switch(owner, peer, "artwork", take=True)
    await _taken()
    assert fetched == []
    assert "servers" in (await owner.get(f"{base}/sources")).json()["sources"]

    got = await owner.get(candidates, params={"source": "servers"})
    assert got.status_code == 200, got.text
    (one,) = got.json()["candidates"]
    assert (one["label"], one["width"], one["height"]) == (name, 1400, 1400)
    assert (await owner.get(one["thumb"])).status_code == 200
    assert len(fetched) == 1

    # One more source for the best match.
    async with get_sessionmaker()() as db:
        row = await covers.cover_row(db, album)
        ref = covers.AlbumRef(album.title, "Radiohead", album.mbid)
        async with httpx.AsyncClient() as http:
            match, problems = await covers.best_match(
                db, http, get_settings(), None, row, ref, ("servers",)
            )
    assert match is not None and problems == []
    assert (match.source, match.size, match.candidate.label) == ("servers", (1400, 1400), name)

    # Saved: from that server, by its name.
    applied = await owner.post(
        f"{base}/{album.item_key}/apply",
        json={"source": {"kind": "candidate", "token": one["token"]}},
        headers=CSRF,
    )
    assert applied.status_code == 200, applied.text
    assert (applied.json()["source"], applied.json()["source_name"]) == (f"friend:{peer}", name)
    assert len(fetched) == 2
    listed = await owner.get(base, params={"show": "all"})
    assert {(a["source"], a["source_name"]) for a in listed.json()["items"]} >= {
        (f"friend:{peer}", name)
    }

    # Not taken any more: not offered, and what was offered can't be fetched.
    await _switch(owner, peer, "artwork", take=False)
    assert "servers" not in (await owner.get(f"{base}/sources")).json()["sources"]
    assert (await owner.get(candidates, params={"source": "servers"})).json()["candidates"] == []
    again = await owner.post(
        f"{base}/{album.item_key}/apply",
        json={"source": {"kind": "candidate", "token": one["token"]}},
        headers=CSRF,
    )
    assert again.status_code == 422
    assert len(fetched) == 2


async def test_only_covers_chosen_from_a_source_are_given(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    key = f"covers/{OK_COMPUTER}"

    async def chosen(source: str) -> str:
        album = await _album(sid)
        async with get_sessionmaker()() as db:
            album = await db.merge(album)
            thumb = await own_pictures.choose(
                db,
                get_settings().data_dir,
                album,
                jpeg(1200, 1100, "teal" if source == "deezer" else "navy"),
            )
            await covers._save_size(
                db, sid, album.item_key, thumb, (1200, 1100), dt.datetime.now(dt.UTC),
                source=source,
            )  # fmt: skip
            await db.commit()
        return thumb.removeprefix("/own/")

    async def pack() -> list[list[object]]:
        got = await away.ask("POST", friends_artwork.PACK_PATH, {"keys": [key]})
        assert got.status_code == 200, got.text
        return json.loads(got.json()["pack"])["items"]  # type: ignore[no-any-return]

    # An upload isn't given.
    upload = await chosen("upload")
    assert await pack() == []
    assert (await away.ask("GET", f"{friends_artwork.PICTURE_PATH}/{upload}")).status_code == 404

    # One chosen from Deezer is: its id, size and source, and the picture.
    digest = await chosen("deezer")
    assert await pack() == [
        [key, {"picture": digest, "width": 1200, "height": 1100, "source": "deezer"}]
    ]
    summary = await _get(away, friends_artwork.SUMMARY_PATH)
    assert summary.status_code == 200 and summary.json()["count"] == 1
    got = await away.ask("GET", f"{friends_artwork.PICTURE_PATH}/{digest}")
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg"
    assert got.content == friends_artwork.cover_file(get_settings().data_dir, digest).read_bytes()

    # So many a day, and none too big.
    monkeypatch.setattr(friends_artwork, "A_DAY", 2)
    assert (await away.ask("GET", f"{friends_artwork.PICTURE_PATH}/{digest}")).status_code == 200
    assert (await away.ask("GET", f"{friends_artwork.PICTURE_PATH}/{digest}")).status_code == 404
    monkeypatch.setattr(friends_artwork, "A_DAY", 500)
    monkeypatch.setattr(friends_artwork, "MOST_BYTES", 10)
    assert (await away.ask("GET", f"{friends_artwork.PICTURE_PATH}/{digest}")).status_code == 404
    monkeypatch.setattr(friends_artwork, "MOST_BYTES", 5 * 1024 * 1024)

    # Not given once an admin turns it off.
    await _switch(owner, peer, "artwork", give=False)
    got = await away.ask("POST", friends_artwork.PACK_PATH, {"keys": [key]})
    assert got.status_code == 403
    assert (await away.ask("GET", f"{friends_artwork.PICTURE_PATH}/{digest}")).status_code == 404
    assert (await _get(away, friends_artwork.SUMMARY_PATH)).json().get("count", 0) == 0


def test_a_cover_is_read_strictly() -> None:
    read = friends_artwork.read
    good = {"picture": PICTURE, "width": 1000, "height": 900, "source": "coverartarchive"}
    assert read(good) == good
    assert read(good | {"source": "upload"}) is None
    assert read(good | {"source": "friend:3"}) is None
    assert read(good | {"picture": "../x"}) is None
    assert read(good | {"width": True}) is None
    assert read(good | {"height": 0}) is None
    assert read(good | {"width": "1000"}) is None
    assert read("covers") is None
