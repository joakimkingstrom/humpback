"""The player: songs streamed through Humpback (with seeking), Plex's play queues, songs
put into them always in the order given, and the timelines Plex is told."""

from __future__ import annotations

import asyncio
import datetime as dt
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import take_in
from humpback.db import get_sessionmaker
from humpback.db.models import AlbumColour, Library, SongCover, Track
from humpback.player.queues import parse_ramp
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db

PLAYER = "test-player-0001"
HEAD = {**CSRF, "X-Humpback-Player": PLAYER}


def test_ramps() -> None:
    assert parse_ramp("-51.00 0.00;-9.76 0.40;3.05 8.50;") == [
        (-51.0, 0.0),
        (-9.76, 0.4),
        (3.05, 8.5),
    ]
    assert parse_ramp(None) == []
    assert parse_ramp("junk;1 2;x y") == [(1.0, 2.0)]


async def test_stream_with_ranges(app: FastAPI, plex: FakePlex) -> None:
    data = bytes(range(256)) * 40
    plex.library.part_files = {300: data}
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/player/tracks/300/stream"

    whole = await owner.get(url, params={"player": PLAYER})
    assert whole.status_code == 200, whole.text
    assert whole.content == data
    assert whole.headers["content-type"] == "audio/flac"
    assert whole.headers["accept-ranges"] == "bytes"
    assert "srv-owner" not in whole.text  # the token stays on the server

    part = await owner.get(url, params={"player": PLAYER}, headers={"Range": "bytes=1000-1099"})
    assert part.status_code == 206
    assert part.content == data[1000:1100]
    assert part.headers["content-range"] == f"bytes 1000-1099/{len(data)}"

    assert (await owner.get(url)).status_code == 422  # which player?
    assert (await owner.get(url, params={"player": "x"})).status_code == 422
    bad = await owner.get(url, params={"player": PLAYER}, headers={"Range": "lines=1-2"})
    assert bad.status_code == 416
    past = await owner.get(url, params={"player": PLAYER}, headers={"Range": "bytes=99999-"})
    assert past.status_code == 416
    missing = await owner.get(f"/api/libraries/{sid}/player/tracks/999/stream?player={PLAYER}")
    assert missing.status_code == 404


async def test_queues(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/player/queues"

    resp = await owner.post(base, json={"kind": "album", "key": 200}, headers=HEAD)
    assert resp.status_code == 200, resp.text
    q = resp.json()
    assert [i["item_key"] for i in q["items"]] == [300, 301]
    assert q["selected_item_id"] == q["items"][0]["item_id"]
    first = q["items"][0]
    assert first["title"] == "Paranoid Android"
    assert first["codec"] == "flac"

    songs = await owner.post(
        base,
        json={"kind": "songs", "item_keys": [304, 300, 303], "start_item_key": 300},
        headers=HEAD,
    )
    s = songs.json()
    assert [i["item_key"] for i in s["items"]] == [304, 300, 303]
    assert s["selected_item_id"] == s["items"][1]["item_id"]

    # (Plex's own radios and mixes are no kind of queue.)
    for gone in ({"kind": "station", "station": "/library/sections/3/stations/1"}, {"kind": "mix"}):
        assert (await owner.post(base, json=gone, headers=HEAD)).status_code == 422
    no_player = await owner.post(base, json={"kind": "album", "key": 200}, headers=CSRF)
    assert no_player.status_code == 422

    window = await owner.get(
        f"{base}/{q['queue_id']}", params={"center": first["item_id"], "window": 5}, headers=HEAD
    )
    assert [i["item_key"] for i in window.json()["items"]] == [300, 301]
    assert (await owner.get(f"{base}/999999", headers=HEAD)).status_code == 404


async def test_a_plex_library_isnt_played(app: FastAPI, plex: FakePlex) -> None:
    """A Plex library is only there to be brought over: nothing of it plays."""
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/libraries/{sid}/player"
    queue = await owner.post(f"{base}/queues", json={"kind": "album", "key": 200}, headers=HEAD)
    assert queue.status_code == 409, queue.text
    assert "import it into" in queue.json()["detail"]
    stream = await owner.get(f"{base}/tracks/300/stream", params={"player": PLAYER})
    assert stream.status_code == 409
    assert (await owner.get(f"{base}/tracks/300/lyrics")).status_code == 409
    assert (await owner.get(f"{base}/tracks/300/levels")).status_code == 409
    assert plex.library.part_requests == 0


async def _album_queue(owner: httpx.AsyncClient, base: str) -> dict[str, Any]:
    resp = await owner.post(base, json={"kind": "album", "key": 201}, headers=HEAD)
    assert resp.status_code == 200, resp.text
    out: dict[str, Any] = resp.json()  # tracks 302, 303
    return out


async def _order(owner: httpx.AsyncClient, base: str, qid: int) -> list[int]:
    got = await owner.get(f"{base}/{qid}", params={"window": 50}, headers=HEAD)
    assert got.status_code == 200, got.text
    return [i["item_key"] for i in got.json()["items"]]


async def test_songs_go_in_in_order(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/player/queues"
    q = await _album_queue(owner, base)
    qid, first = q["queue_id"], q["items"][0]["item_id"]

    # A DJ's bridge from 302 to 303: 304, 300, 301 between them, in that order.
    resp = await owner.post(
        f"{base}/{qid}/items",
        json={"item_keys": [304, 300, 301], "after_item_id": first},
        headers=HEAD,
    )
    assert resp.status_code == 200, resp.text
    assert await _order(owner, base, qid) == [302, 304, 300, 301, 303]
    assert [i["item_key"] for i in resp.json()["items"]][:4] == [302, 304, 300, 301]

    # At the end, also in order: at the very end.
    await owner.post(f"{base}/{qid}/items", json={"item_keys": [301, 300]}, headers=HEAD)
    assert await _order(owner, base, qid) == [302, 304, 300, 301, 303, 301, 300]


async def test_adds_at_once_dont_mix(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/player/queues"
    q = await _album_queue(owner, base)
    qid, first = q["queue_id"], q["items"][0]["item_id"]

    # Two sets of songs after the same song at the same time: one waits for the other, so
    # each lands as one run, in its own order.
    a, b = await asyncio.gather(
        owner.post(
            f"{base}/{qid}/items",
            json={"item_keys": [304, 300], "after_item_id": first},
            headers=HEAD,
        ),
        owner.post(
            f"{base}/{qid}/items",
            json={"item_keys": [301, 305], "after_item_id": first},
            headers=HEAD,
        ),
    )
    assert a.status_code == b.status_code == 200
    order = await _order(owner, base, qid)
    assert order[0] == 302 and order[-1] == 303
    middle = order[1:-1]
    assert middle in ([304, 300, 301, 305], [301, 305, 304, 300])


async def test_stream_tries_a_fresh_connection(app: FastAPI, plex: FakePlex) -> None:
    """A kept connection that has been closed fails at once: the stream is opened again."""
    data = b"abc" * 1000
    plex.library.part_files = {300: data}
    owner, sid = await owner_with_own_library(app)
    real = plex.library.media_request
    fails = {"left": 1}

    def flaky(request: httpx.Request) -> httpx.Response:
        if fails["left"]:
            fails["left"] -= 1
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return real(request)

    for r in plex.router.routes:
        if r.pattern and "media:8081/file" in str(r.pattern):
            r.side_effect = flaky
    resp = await owner.get(
        f"/api/libraries/{sid}/player/tracks/300/stream", params={"player": PLAYER}
    )
    assert resp.status_code == 200 and resp.content == data
    # Twice in a row: it gives up and says so.
    fails["left"] = 2
    again = await owner.get(
        f"/api/libraries/{sid}/player/tracks/300/stream", params={"player": PLAYER}
    )
    assert again.status_code == 502


async def test_queue_songs_carry_their_cover_colour(app: FastAPI, plex: FakePlex) -> None:
    """For the app's colours from what's playing: each song's album cover's accent (not its
    main colour), when worked out; and its album's year, shown after the album's title."""
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        library_id = (await db.scalars(select(Library.id))).one()
        db.add(
            AlbumColour(
                library_id=library_id,
                item_key=200,
                thumb="/library/metadata/200/thumb/1",
                hex="#efe6d0",
                accent="#3e63dd",
                checked_at=dt.datetime.now(dt.UTC),
            )
        )
        await db.commit()
    q = await owner.post(
        f"/api/libraries/{sid}/player/queues",
        json={"kind": "songs", "item_keys": [300, 302]},
        headers=HEAD,
    )
    assert [(i["item_key"], i["colour"], i["year"]) for i in q.json()["items"]] == [
        (300, "#3e63dd", 1997),
        (302, None, 2017),
    ]


async def test_lyrics_from_the_files(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """A track's lyrics are its own files': a word-synced Lyricsfile first, plain words when
    that's all there is, and none when there's nothing beside it."""
    from humpback import own_library

    owner, sid = await owner_with_own_library(app)
    (tmp_path / "300.lyricsfile.yaml").write_text(
        "version: '1.0'\n"
        "lines:\n"
        "  - start_ms: 1000\n"
        "    text: Rain down\n"
        "    words:\n"
        "      - {start_ms: 1000, text: 'Rain '}\n"
        "      - {start_ms: 1500, text: down}\n"
        "  - start_ms: 4000\n"
        "    text: On me\n"
    )
    (tmp_path / "301.txt").write_text("Just words\n")
    async with get_sessionmaker()() as db:
        await own_library.ensure(db, str(tmp_path))  # (the folder its files are in)
        await db.commit()

    resp = await owner.get(f"/api/libraries/{sid}/player/tracks/300/lyrics")
    assert resp.json() == {
        "kind": "word",
        "lines": [
            {
                "time_ms": 1000,
                "text": "Rain down",
                "words": [
                    {"time_ms": 1000, "text": "Rain", "end_ms": None},
                    {"time_ms": 1500, "text": "down", "end_ms": None},
                ],
            },
            {"time_ms": 4000, "text": "On me", "words": []},
        ],
        "instrumental": False,
        "look_up": False,
        "credit": None,
    }
    plain = await owner.get(f"/api/libraries/{sid}/player/tracks/301/lyrics")
    assert plain.json()["kind"] == "plain"
    assert [line["text"] for line in plain.json()["lines"]] == ["Just words"]
    none = await owner.get(f"/api/libraries/{sid}/player/tracks/302/lyrics")
    assert none.json() == {
        "kind": "none",
        "lines": [],
        "instrumental": False,
        "look_up": True,
        "credit": None,
    }
    assert (await owner.get(f"/api/libraries/{sid}/player/tracks/999/lyrics")).status_code == 404


async def test_a_cover_says_whose_song_it_is(app: FastAPI, plex: FakePlex) -> None:
    """A song Cover songs found to be a cover says whose song it is, in the queue (for now
    playing's note); one still waiting to hear whose, or not a cover, says nothing."""
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        songs = {t.item_key: t for t in await db.scalars(select(Track))}
        now = dt.datetime.now(dt.UTC)
        db.add_all([
            # (Say it were a cover of Portishead's Glory Box: the original's in the library.)
            SongCover(artist_key=songs[302].artist_key, title_norm=songs[302].title_norm,
                      status="cover", original_artist="Portishead", original_title="Glory Box",
                      original_url="https://secondhandsongs.com/work/1", checked_at=now),
            SongCover(artist_key=songs[303].artist_key, title_norm=songs[303].title_norm,
                      status="cover", original_artist=None, checked_at=now),
        ])  # fmt: skip
        await db.commit()
        await take_in.covers_everywhere(db)
    queue = await _album_queue(owner, f"/api/libraries/{sid}/player/queues")
    found = {i["item_key"]: i["cover_of"] for i in queue["items"]}
    assert found[302]["artist"] == "Portishead" and found[302]["title"] == "Glory Box"
    assert found[303] is None
    # Where the original is in the library (Now playing's note links there).
    assert (found[302]["artist_item_key"], found[302]["original_album_item_key"]) == (101, 202)


async def test_recently_played_albums(app: FastAPI, plex: FakePlex) -> None:
    """Play home's Recently played: the albums of the latest listens, each once, latest first."""
    import datetime as dt

    from sqlalchemy import select

    from humpback.db import get_sessionmaker
    from humpback.db.models import Library, Listen, User

    owner, sid = await owner_with_own_library(app)
    now = dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(select(User.id).where(User.username == "owner"))
        library_id = await db.scalar(select(Library.id))
        assert user_id is not None and library_id is not None
        for key, hours in ((300, 30), (303, 2), (301, 5), (304, 24 * 200)):  # (304: too long ago)
            db.add(
                Listen(
                    user_id=user_id, listened_at=now - dt.timedelta(hours=hours), source="plex",
                    artist_name="x", track_name="y", artist_key="x", track_key="y",
                    library_id=library_id, item_key=key,
                )
            )  # fmt: skip
        await db.commit()
    got = (await owner.get(f"/api/libraries/{sid}/player/recent")).json()
    # OKNOTOK (303, 2 hours ago), then OK Computer (301 five hours ago, 300 before that: once).
    assert [(a["item_key"], a["title"]) for a in got] == [
        (201, "OK Computer OKNOTOK"),
        (200, "OK Computer"),
    ]
    assert got[0]["subtitle"] == "Radiohead"
