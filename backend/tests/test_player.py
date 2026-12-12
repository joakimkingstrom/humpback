"""The player: songs streamed through Humpback (with seeking), Plex's play queues, songs
put into them always in the order given, and the timelines Plex is told."""

from __future__ import annotations

import asyncio
import datetime as dt
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import take_in
from humpback.db import get_sessionmaker
from humpback.db.models import AlbumColour, PlexServer, SongCover, Track
from humpback.player.queues import _in_order, parse_ramp
from tests.fakes import CSRF, FakePlex, sign_in
from tests.own import owner_with_own_library
from tests.test_sync import connect, owner_with_library, run_queued_syncs

pytestmark = pytest.mark.db

PLAYER = "test-player-0001"
HEAD = {**CSRF, "X-Humpback-Player": PLAYER}


def test_ramps_and_order_checks() -> None:
    assert parse_ramp("-51.00 0.00;-9.76 0.40;3.05 8.50;") == [
        (-51.0, 0.0),
        (-9.76, 0.4),
        (3.05, 8.5),
    ]
    assert parse_ramp(None) == []
    assert parse_ramp("junk;1 2;x y") == [(1.0, 2.0)]
    assert _in_order([1, 2, 5, 7, 9], [2, 5, 7])
    assert not _in_order([1, 7, 2, 5, 9], [2, 5, 7])
    assert not _in_order([1, 2, 5, 9, 7], [2, 5, 7])
    assert not _in_order([1, 2], [3])


async def test_stream_with_ranges(app: FastAPI, plex: FakePlex) -> None:
    data = bytes(range(256)) * 40
    plex.library.part_files = {300: data}
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/player/tracks/300/stream"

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
    missing = await owner.get(f"/api/servers/{sid}/player/tracks/999/stream?player={PLAYER}")
    assert missing.status_code == 404


async def test_stream_only_what_the_user_can_see(app: FastAPI, plex: FakePlex) -> None:
    plex.library.part_files = {305: b"secret", 304: b"shared"}
    await owner_with_library(app, plex)
    friend, _ = await sign_in(app, plex, "friend-token")
    sid = await connect(friend)
    await run_queued_syncs()
    base = f"/api/servers/{sid}/player/tracks"
    assert (await friend.get(f"{base}/304/stream", params={"player": PLAYER})).status_code == 200
    # Hidden from this user in Plex: not streamed to them either.
    assert (await friend.get(f"{base}/305/stream", params={"player": PLAYER})).status_code == 404


async def test_queues(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/queues"

    resp = await owner.post(base, json={"kind": "album", "key": 200}, headers=HEAD)
    assert resp.status_code == 200, resp.text
    q = resp.json()
    assert [i["rating_key"] for i in q["items"]] == [300, 301]
    assert q["selected_item_id"] == q["items"][0]["item_id"]
    first = q["items"][0]
    assert first["title"] == "Paranoid Android"
    assert first["codec"] == "flac" and first["loudness"] == -9.5 and first["gain"] == -3.1
    assert (first["album_gain"], first["album_peak"]) == (-4.2, 0.99)
    assert first["start_ramp"][:2] == [[-51.0, 0.0], [-9.76, 0.4]]
    assert first["end_ramp"][-1] == [6.35, 10.55]
    # Plex was asked as this browser's own player.
    assert any(p.endswith(f"-{PLAYER}") for p in plex.queues.players)

    songs = await owner.post(
        base,
        json={"kind": "songs", "rating_keys": [304, 300, 303], "start_rating_key": 300},
        headers=HEAD,
    )
    s = songs.json()
    assert [i["rating_key"] for i in s["items"]] == [304, 300, 303]
    assert s["selected_item_id"] == s["items"][1]["item_id"]

    station = await owner.post(
        base,
        json={"kind": "station", "station": "/library/sections/3/stations/1", "max_degrees": 2},
        headers=HEAD,
    )
    assert station.status_code == 200 and station.json()["total"] == 6
    assert "maxDegreesOfSeparation=2" in plex.queues.queues[station.json()["queue_id"]]["uri"]

    bad = await owner.post(base, json={"kind": "station", "station": "/etc/passwd"}, headers=HEAD)
    assert bad.status_code == 422
    no_player = await owner.post(base, json={"kind": "album", "key": 200}, headers=CSRF)
    assert no_player.status_code == 422

    window = await owner.get(
        f"{base}/{q['queue_id']}", params={"center": first["item_id"], "window": 5}, headers=HEAD
    )
    assert [i["rating_key"] for i in window.json()["items"]] == [300, 301]
    assert (await owner.get(f"{base}/1", headers=HEAD)).status_code == 404


async def _album_queue(owner: httpx.AsyncClient, base: str) -> dict[str, Any]:
    resp = await owner.post(base, json={"kind": "album", "key": 201}, headers=HEAD)
    assert resp.status_code == 200, resp.text
    out: dict[str, Any] = resp.json()  # songs 302, 303
    return out


async def test_songs_go_in_in_order(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/queues"
    q = await _album_queue(owner, base)
    qid, first = q["queue_id"], q["items"][0]["item_id"]

    # A DJ's bridge from 302 to 303: 304, 300, 301 between them, in that order.
    resp = await owner.post(
        f"{base}/{qid}/items",
        json={"rating_keys": [304, 300, 301], "after_item_id": first},
        headers=HEAD,
    )
    assert resp.status_code == 200, resp.text
    assert plex.queues.order(qid) == [302, 304, 300, 301, 303]
    assert "move" not in plex.queues.calls  # (nothing to put right)
    assert [i["rating_key"] for i in resp.json()["items"]][:4] == [302, 304, 300, 301]

    # At the end, also in order: at the very end, not after what was added before (as
    # Plex's own "at the end" would put them, before 303).
    await owner.post(f"{base}/{qid}/items", json={"rating_keys": [301, 300]}, headers=HEAD)
    assert plex.queues.order(qid) == [302, 304, 300, 301, 303, 301, 300]


async def test_plex_naming_an_older_item(app: FastAPI, plex: FakePlex) -> None:
    """Plex sometimes names an older item as the one it added: the songs played before stay
    where they are (not moved up as if they were the new one), and the new one is found."""
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/queues"
    q = await _album_queue(owner, base)
    qid, first = q["queue_id"], q["items"][0]["item_id"]
    plex.queues.stale_last_added = True
    # Play next.
    resp = await owner.post(
        f"{base}/{qid}/items", json={"rating_keys": [304], "after_item_id": first}, headers=HEAD
    )
    assert resp.status_code == 200, resp.text
    assert plex.queues.order(qid) == [302, 304, 303]
    # At the end.
    resp = await owner.post(f"{base}/{qid}/items", json={"rating_keys": [300]}, headers=HEAD)
    assert resp.status_code == 200, resp.text
    assert plex.queues.order(qid) == [302, 304, 303, 300]
    assert "move" not in plex.queues.calls


async def test_the_end_of_a_long_queue(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The end is found in steps when the queue's longer than a window."""
    from humpback.player import queues

    monkeypatch.setattr(queues, "END_STEP", 1)
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/queues"
    q = await _album_queue(owner, base)
    qid, first = q["queue_id"], q["items"][0]["item_id"]
    await owner.post(
        f"{base}/{qid}/items",
        json={"rating_keys": [304, 300], "after_item_id": first},
        headers=HEAD,
    )
    resp = await owner.post(f"{base}/{qid}/items", json={"rating_keys": [301]}, headers=HEAD)
    assert resp.status_code == 200, resp.text
    assert plex.queues.order(qid) == [302, 304, 300, 303, 301]


async def test_songs_go_into_a_stations_queue(app: FastAPI, plex: FakePlex) -> None:
    """A station's queue (Library Radio's): Plex adds the song but doesn't say which item
    it is. It's found in the queue, so a DJ's tracks go in there too."""
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/queues"
    q = await _album_queue(owner, base)
    qid, first = q["queue_id"], q["items"][0]["item_id"]
    plex.queues.queues[qid]["station"] = True

    resp = await owner.post(
        f"{base}/{qid}/items",
        json={"rating_keys": [304, 300], "after_item_id": first},
        headers=HEAD,
    )
    assert resp.status_code == 200, resp.text
    assert plex.queues.order(qid) == [302, 304, 300, 303]
    # The same song again (it's in the queue already): the new one is the one placed.
    again = await owner.post(
        f"{base}/{qid}/items", json={"rating_keys": [304], "after_item_id": first}, headers=HEAD
    )
    assert again.status_code == 200, again.text
    assert plex.queues.order(qid) == [302, 304, 304, 300, 303]


async def test_misplaced_songs_are_put_right(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/queues"
    q = await _album_queue(owner, base)
    qid, first = q["queue_id"], q["items"][0]["item_id"]

    # Plex puts two of the three in the wrong place (as Plexamp's DJ inserts sometimes end up):
    # they're moved back where they belong before anything else happens to the queue.
    plex.queues.misplace = 2
    resp = await owner.post(
        f"{base}/{qid}/items",
        json={"rating_keys": [304, 300, 301], "after_item_id": first},
        headers=HEAD,
    )
    assert resp.status_code == 200, resp.text
    assert plex.queues.order(qid) == [302, 304, 300, 301, 303]
    assert "move" in plex.queues.calls


async def test_adds_at_once_dont_mix(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/queues"
    q = await _album_queue(owner, base)
    qid, first = q["queue_id"], q["items"][0]["item_id"]

    # Two sets of songs after the same song at the same time: one waits for the other, so
    # each lands as one run, in its own order.
    a, b = await asyncio.gather(
        owner.post(
            f"{base}/{qid}/items",
            json={"rating_keys": [304, 300], "after_item_id": first},
            headers=HEAD,
        ),
        owner.post(
            f"{base}/{qid}/items",
            json={"rating_keys": [301, 305], "after_item_id": first},
            headers=HEAD,
        ),
    )
    assert a.status_code == b.status_code == 200
    order = plex.queues.order(qid)
    assert order[0] == 302 and order[-1] == 303
    middle = order[1:-1]
    assert middle in ([304, 300, 301, 305], [301, 305, 304, 300])


async def test_move_remove_and_timeline(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player"
    q = await _album_queue(owner, f"{base}/queues")
    qid = q["queue_id"]
    one, two = (i["item_id"] for i in q["items"])

    moved = await owner.post(
        f"{base}/queues/{qid}/items/{two}/move", json={"after_item_id": None}, headers=HEAD
    )
    assert moved.status_code == 200
    assert plex.queues.order(qid) == [303, 302]
    gone = await owner.delete(f"{base}/queues/{qid}/items/{one}", headers=HEAD)
    assert gone.status_code == 204
    assert plex.queues.order(qid) == [303]

    sent = await owner.post(
        f"{base}/timeline",
        json={
            "queue_id": qid,
            "item_id": two,
            "rating_key": 303,
            "queue_version": 3,
            "state": "playing",
            "time_ms": 15_000,
            "duration_ms": 240_000,
        },
        headers=HEAD,
    )
    assert sent.status_code == 204, sent.text
    assert plex.queues.timelines[-1] == {
        "state": "playing",
        "time": "15000",
        "duration": "240000",
        "ratingKey": "303",
        "key": "/library/metadata/303",
        "playQueueID": str(qid),
        "playQueueItemID": str(two),
        "playQueueVersion": "3",
        "containerKey": f"/playQueues/{qid}",
        "hasMDE": "1",
    }

    # History off (trying a staging build, or listening privately): Plex isn't told, so
    # nothing played is recorded.
    told = len(plex.queues.timelines)
    off = await owner.put(
        "/api/auth/me/preferences", json={"player": {"history": False}}, headers=CSRF
    )
    assert off.status_code == 200, off.text
    quiet = await owner.post(
        f"{base}/timeline",
        json={
            "queue_id": qid,
            "item_id": two,
            "rating_key": 303,
            "queue_version": 3,
            "state": "stopped",
            "time_ms": 239_000,
            "duration_ms": 240_000,
        },
        headers=HEAD,
    )
    assert quiet.status_code == 204
    assert len(plex.queues.timelines) == told


async def test_shuffle_whats_next(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/queues"
    q = (
        await owner.post(
            base, json={"kind": "songs", "rating_keys": [300, 301, 302, 303]}, headers=HEAD
        )
    ).json()
    qid = q["queue_id"]
    on = await owner.post(f"{base}/{qid}/shuffle", json={"shuffle": True}, headers=HEAD)
    assert on.status_code == 200 and on.json()["shuffled"] is True
    assert plex.queues.order(qid) == [300, 303, 302, 301]  # the playing song stays first
    off = await owner.post(f"{base}/{qid}/shuffle", json={"shuffle": False}, headers=HEAD)
    assert off.json()["shuffled"] is False
    assert plex.queues.order(qid) == [300, 301, 302, 303]


async def test_stations(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    resp = await owner.get(f"/api/servers/{sid}/player/stations")
    assert resp.status_code == 200, resp.text
    # Not Genre Radio (a choice inside it comes later), nor keys from elsewhere.
    assert [s["title"] for s in resp.json()] == [
        "Library Radio",
        "Deep Cuts Radio",
        "Random Album Radio",
    ]
    assert resp.json()[0]["station"] == "/library/sections/3/stations/1"


async def test_stream_tries_a_fresh_connection(app: FastAPI, plex: FakePlex) -> None:
    """A kept connection Plex has closed fails at once: the stream is opened again."""
    data = b"abc" * 1000
    plex.library.part_files = {300: data}
    owner, sid = await owner_with_library(app, plex)
    real = plex.library.part_request
    fails = {"left": 1}

    def flaky(request: httpx.Request) -> httpx.Response:
        if fails["left"]:
            fails["left"] -= 1
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return real(request)

    for r in plex.router.routes:
        if r.pattern and "library/parts" in str(r.pattern):
            r.side_effect = flaky
    resp = await owner.get(
        f"/api/servers/{sid}/player/tracks/300/stream", params={"player": PLAYER}
    )
    assert resp.status_code == 200 and resp.content == data
    # Twice in a row: it gives up and says so.
    fails["left"] = 2
    again = await owner.get(
        f"/api/servers/{sid}/player/tracks/300/stream", params={"player": PLAYER}
    )
    assert again.status_code == 502


async def test_an_items_own_radio(app: FastAPI, plex: FakePlex) -> None:
    """Radios as Plexamp starts them: an artist's is the station Plex keeps for it; an album's
    or a song's is the library's station 3, from it."""
    owner, sid = await owner_with_library(app, plex)
    resp = await owner.get(f"/api/servers/{sid}/player/radio/100")
    assert resp.status_code == 200, resp.text
    station = resp.json()["station"]
    assert station == "/library/metadata/100/station/9f1c2d3e-0000-4a5b-8c7d-000000000100"
    q = await owner.post(
        f"/api/servers/{sid}/player/queues",
        json={"kind": "station", "station": station, "max_degrees": 2},
        headers=HEAD,
    )
    assert q.status_code == 200, q.text
    assert plex.queues.queues[q.json()["queue_id"]]["uri"].endswith(
        "?type=10&maxDegreesOfSeparation=2"
    )

    # An album, or a song: the library's station 3, from it, with a new id each time.
    song = (await owner.get(f"/api/servers/{sid}/player/radio/300")).json()["station"]
    assert re.fullmatch(r"/library/sections/3/stations/3/300/[0-9a-f-]{36}", song)
    album = (await owner.get(f"/api/servers/{sid}/player/radio/200")).json()["station"]
    assert re.fullmatch(r"/library/sections/3/stations/3/200/[0-9a-f-]{36}", album)
    assert (await owner.get(f"/api/servers/{sid}/player/radio/200")).json()["station"] != album
    q = await owner.post(
        f"/api/servers/{sid}/player/queues",
        json={"kind": "station", "station": album, "max_degrees": 2},
        headers=HEAD,
    )
    assert q.status_code == 200, q.text
    assert plex.queues.queues[q.json()["queue_id"]]["uri"].endswith(
        f"{album}?maxDegreesOfSeparation=2"
    )

    # An artist Plex keeps no station for.
    assert (await owner.get(f"/api/servers/{sid}/player/radio/102")).status_code == 404


async def test_queue_songs_carry_their_cover_colour(app: FastAPI, plex: FakePlex) -> None:
    """For the app's colours from what's playing: each song's album colour, when worked out;
    and its album's year, shown after the album's title."""
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        server_id = (await db.scalars(select(PlexServer.id))).one()
        db.add(
            AlbumColour(
                server_id=server_id,
                rating_key=200,
                thumb="/library/metadata/200/thumb/1",
                hex="#3e63dd",
                checked_at=dt.datetime.now(dt.UTC),
            )
        )
        await db.commit()
    q = await owner.post(
        f"/api/servers/{sid}/player/queues",
        json={"kind": "songs", "rating_keys": [300, 302]},
        headers=HEAD,
    )
    assert [(i["rating_key"], i["colour"], i["year"]) for i in q.json()["items"]] == [
        (300, "#3e63dd", 1997),
        (302, None, 2017),
    ]


async def test_levels(app: FastAPI, plex: FakePlex) -> None:
    """A song's loudness along it, from Plex's analysis of its audio stream (asked once);
    none when it hasn't been analysed."""
    owner, sid = await owner_with_library(app, plex)
    track = plex.library.items[300]
    part = track["Media"][0]["Part"][0]
    plex.library.details[300] = {
        "Media": [{"Part": [{**part, "Stream": [{"streamType": 2, "id": 7300, "codec": "flac"}]}]}]
    }
    asked: list[str] = []

    def levels(request: httpx.Request) -> httpx.Response:
        asked.append(f"{request.url.path}?{request.url.query.decode()}")
        if not request.url.path.startswith("/library/streams/7300/"):
            return httpx.Response(404)
        values = [{"v": -40.5}, {"v": "-12.25"}, {"v": -6}]
        return httpx.Response(200, json={"MediaContainer": {"size": 3, "Level": values}})

    plex.router.get(url__regex=r".*/library/streams/\d+/levels").mock(side_effect=levels)
    url = f"/api/servers/{sid}/player/tracks/300/levels"
    resp = await owner.get(url)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"levels": [-40.5, -12.25, -6.0]}
    assert asked == ["/library/streams/7300/levels?subsample=128"]
    await owner.get(url)
    assert len(asked) == 1  # (kept)
    # No audio stream with an id (or nothing analysed): none.
    none = await owner.get(f"/api/servers/{sid}/player/tracks/301/levels")
    assert none.json() == {"levels": []}
    assert (await owner.get(f"/api/servers/{sid}/player/tracks/999/levels")).status_code == 404


async def test_lyrics(app: FastAPI, plex: FakePlex) -> None:
    """A song's lyrics, from its lyrics stream on Plex; none when it has none."""
    owner, sid = await owner_with_library(app, plex)
    track = plex.library.items[300]
    plex.library.details[300] = {
        "Media": [
            {
                "Part": [
                    {
                        **track["Media"][0]["Part"][0],
                        "Stream": [
                            {"streamType": 4, "codec": "txt", "key": "/library/streams/8300"},
                            {"streamType": 4, "codec": "lrc", "key": "/library/streams/9300"},
                        ],
                    }
                ]
            }
        ]
    }
    files = {"9300": "[00:01.00]Rain down\n[00:04.00]On me", "8300": "Rain down\nOn me"}
    plex.router.get(url__regex=r".*/library/streams/\d+$").mock(
        side_effect=lambda r: httpx.Response(200, text=files[r.url.path.rsplit("/", 1)[1]])
    )
    resp = await owner.get(f"/api/servers/{sid}/player/tracks/300/lyrics")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "kind": "synced",
        "lines": [
            {"time_ms": 1000, "text": "Rain down", "words": []},
            {"time_ms": 4000, "text": "On me", "words": []},
        ],
    }
    none = await owner.get(f"/api/servers/{sid}/player/tracks/301/lyrics")
    assert none.json() == {"kind": "none", "lines": []}


async def test_lyrics_from_the_files(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """With the music folder mapped, a song's own lyrics first (a word-synced Lyricsfile, which
    Plex doesn't read); Plex's only when the files have nothing timed."""
    from sqlalchemy import update

    from humpback.db.models import MediaFile

    owner, sid = await owner_with_library(app, plex)
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "01 Rain.lyricsfile.yaml").write_text(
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
    (tmp_path / "a" / "02 Plain.txt").write_text("Just words\n")
    async with get_sessionmaker()() as db:
        server = await db.scalar(select(PlexServer))
        assert server is not None
        await db.execute(update(PlexServer).values(local_path_prefix=str(tmp_path)))
        for key, name in ((300, "a/01 Rain.flac"), (301, "a/02 Plain.flac")):
            db.add(
                MediaFile(
                    server_id=server.id, path=name, size=1, mtime=1.0, tags={}, rating_key=key
                )
            )
        await db.commit()
    asked = plex.router.get(url__regex=r".*/library/streams/\d+$").mock(
        return_value=httpx.Response(200, text="[00:02.00]From Plex")
    )
    plex.library.details[301] = {
        "Media": [
            {
                "Part": [
                    {
                        **plex.library.items[301]["Media"][0]["Part"][0],
                        "Stream": [
                            {"streamType": 4, "codec": "lrc", "key": "/library/streams/9301"}
                        ],
                    }
                ]
            }
        ]
    }

    resp = await owner.get(f"/api/servers/{sid}/player/tracks/300/lyrics")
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
    }
    assert not asked.called
    # Only plain words in the files: Plex's timed ones are better.
    resp = await owner.get(f"/api/servers/{sid}/player/tracks/301/lyrics")
    assert resp.json()["kind"] == "synced"
    assert asked.called


async def test_home_hubs(app: FastAPI, plex: FakePlex) -> None:
    """Plex's home hubs (recently played…): their albums, artists and songs, by hub."""
    owner, sid = await owner_with_library(app, plex)
    resp = await owner.get(f"/api/servers/{sid}/player/hubs")
    assert resp.status_code == 200, resp.text
    hubs = {h["id"]: h for h in resp.json()}
    assert "music.recent.added" not in hubs  # (empty)
    played = hubs["music.recent.played"]
    assert played["title"] == "Recently Played"
    assert [(i["kind"], i["rating_key"], i["subtitle"]) for i in played["items"]] == [
        ("album", 201, "Radiohead"),
        ("album", 200, "Radiohead"),
    ]


async def test_a_cover_says_whose_song_it_is(app: FastAPI, plex: FakePlex) -> None:
    """A song Cover songs found to be a cover says whose song it is, in the queue (for now
    playing's note); one still waiting to hear whose, or not a cover, says nothing."""
    owner, sid = await owner_with_own_library(app)
    async with get_sessionmaker()() as db:
        songs = {t.rating_key: t for t in await db.scalars(select(Track))}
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
    queue = await _album_queue(owner, f"/api/servers/{sid}/player/queues")
    found = {i["rating_key"]: i["cover_of"] for i in queue["items"]}
    assert found[302]["artist"] == "Portishead" and found[302]["title"] == "Glory Box"
    assert found[303] is None
    # Where the original is in the library (Now playing's note links there).
    assert (found[302]["artist_rating_key"], found[302]["original_album_rating_key"]) == (101, 202)


async def test_recently_played_albums(app: FastAPI, plex: FakePlex) -> None:
    """Play home's Recently played: the albums of the latest listens, each once, latest first."""
    import datetime as dt

    from sqlalchemy import select

    from humpback.db import get_sessionmaker
    from humpback.db.models import Listen, PlexServer, User

    owner, sid = await owner_with_own_library(app)
    now = dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(select(User.id).where(User.username == "owner"))
        server_id = await db.scalar(select(PlexServer.id))
        assert user_id is not None and server_id is not None
        for key, hours in ((300, 30), (303, 2), (301, 5), (304, 24 * 200)):  # (304: too long ago)
            db.add(
                Listen(
                    user_id=user_id, listened_at=now - dt.timedelta(hours=hours), source="plex",
                    artist_name="x", track_name="y", artist_key="x", track_key="y",
                    server_id=server_id, rating_key=key,
                )
            )  # fmt: skip
        await db.commit()
    got = (await owner.get(f"/api/servers/{sid}/player/recent")).json()
    # OKNOTOK (303, 2 hours ago), then OK Computer (301 five hours ago, 300 before that: once).
    assert [(a["rating_key"], a["title"]) for a in got] == [
        (201, "OK Computer OKNOTOK"),
        (200, "OK Computer"),
    ]
    assert got[0]["subtitle"] == "Radiohead"
