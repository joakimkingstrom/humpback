"""Playing a library of Humpback's own: the files from the media service, passed on by the
web app, and play queues kept here instead of by Plex."""

from __future__ import annotations

import datetime as dt
import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from humpback import media
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Library, OwnQueue, Track, TrackAnalysis, UserItemState
from tests.fakes import CSRF, FakePlex
from tests.own import signed_in
from tests.test_own_library import URL, _rows, _scanned, folder  # noqa: F401 - a fixture

PLAYER = "player-0001"
HEAD = {**CSRF, "X-Humpback-Player": PLAYER}


def _service(root: Path) -> httpx.AsyncClient:
    """The media service with `root` as its music folder."""
    app = media.create_app(get_settings().model_copy(update={"media_root": root}))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://media:8081")


async def test_the_media_service_gives_only_what_was_signed(tmp_path: Path) -> None:
    root = tmp_path / "music"
    root.mkdir()
    (root / "a.flac").write_bytes(b"0123456789")
    (tmp_path / "secret.txt").write_text("not music")
    settings = get_settings()
    async with _service(root) as service:
        url = media.signed_url(settings, str(root / "a.flac"))
        whole = await service.get(url)
        assert (whole.status_code, whole.content) == (200, b"0123456789")
        part = await service.get(url, headers={"Range": "bytes=2-5"})
        assert (part.status_code, part.content) == (206, b"2345")
        assert part.headers["content-range"] == "bytes 2-5/10"

        # Another file with this one's signature, no signature, and one that has run out.
        other = url.replace("a.flac", "b.flac")
        assert (await service.get(other)).status_code == 403
        assert (
            await service.get("/file", params={"path": str(root / "a.flac")})
        ).status_code == 403
        late = int(time.time()) - 5
        old = {
            "path": str(root / "a.flac"),
            "expires": late,
            "sig": media._signature(settings, str(root / "a.flac"), late),
        }
        assert (await service.get("/file", params=old)).status_code == 403

        # Signed, but not in the music folder (or a way out of it), or not there at all.
        for path in (
            str(tmp_path / "secret.txt"),
            f"{root}/../secret.txt",
            str(root),
            str(root / "gone.flac"),
        ):
            assert (await service.get(media.signed_url(settings, path))).status_code == 404
        assert (await service.get("/health")).status_code == 200

    # A library with several music folders: files from the others too, and from nowhere else.
    more = tmp_path / "more"
    more.mkdir()
    (more / "b.flac").write_bytes(b"second")
    several = settings.model_copy(update={"media_root": root, "media_roots": f"{more}:/nowhere"})
    transport = httpx.ASGITransport(app=media.create_app(several))
    async with httpx.AsyncClient(transport=transport, base_url="http://media:8081") as service:
        there = await service.get(media.signed_url(settings, str(more / "b.flac")))
        assert (there.status_code, there.content) == (200, b"second")
        outside = await service.get(media.signed_url(settings, str(tmp_path / "secret.txt")))
        assert outside.status_code == 404


async def _library(app: FastAPI, plex: FakePlex, root: Path) -> tuple[httpx.AsyncClient, int, int]:
    """An own library read from `root`, and the media service answering for its files: the
    owner, their connection to it (what the routes go by) and the library itself."""
    owner = await signed_in(app)
    put = await owner.put(URL, json={"folder": str(root)}, headers=CSRF)
    assert put.status_code == 200, put.text
    assert (await _scanned(owner))["scan_status"] == "succeeded"
    mine = next(s["id"] for s in (await owner.get("/api/libraries")).json() if s["kind"] == "own")
    async with get_sessionmaker()() as db:
        sid = await db.scalar(select(Library.id).where(Library.kind == "own"))
    assert sid is not None

    async def forward(request: httpx.Request) -> httpx.Response:
        async with _service(root) as service:
            got = await service.get(str(request.url), headers=dict(request.headers))
        return httpx.Response(got.status_code, headers=dict(got.headers), content=got.content)

    plex.router.get(url__startswith="http://media:8081/file").mock(side_effect=forward)
    return owner, mine, sid


async def _keys(sid: int) -> dict[str, int]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(select(Track.title, Track.item_key).where(Track.library_id == sid))
        return {title: key for title, key in rows}


@pytest.mark.db
async def test_a_track_plays_from_the_media_service(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    file = folder / "Radiohead" / "OK Computer" / "06 Karma Police.flac"
    stream = f"/api/libraries/{mine}/player/tracks/{keys['Karma Police']}/stream"

    whole = await owner.get(stream, params={"player": PLAYER})
    assert whole.status_code == 200, whole.text
    assert whole.content == file.read_bytes()
    assert whole.headers["content-type"] == "audio/flac"
    part = await owner.get(stream, params={"player": PLAYER}, headers={"Range": "bytes=0-99"})
    assert (part.status_code, part.content) == (206, file.read_bytes()[:100])
    assert part.headers["content-range"] == f"bytes 0-99/{file.stat().st_size}"

    # Converted for a lower quality: ffmpeg reads it from the media service too.
    lower = await owner.get(stream, params={"player": PLAYER, "t": "aac128"})
    assert lower.status_code == 200, lower.text
    assert lower.headers["content-type"] == "audio/mp4" and lower.content[4:8] == b"ftyp"

    # How loud it is along the way, read from the file itself and kept.
    levels = f"/api/libraries/{mine}/player/tracks/{keys['Karma Police']}/levels"
    readings = get_settings().data_dir / "levels"
    before = set(readings.glob("*/*.json"))  # (other tests' in the same folder)
    measured = (await owner.get(levels)).json()
    loud = measured["levels"]
    assert len(loud) == 128 and all(-90 <= v <= 0 for v in loud)
    # And, from the same reading, how its intro and its ending go (for smooth fades).
    assert measured["start_ramp"] and measured["end_ramp"]
    assert measured["start_ramp"][0][1] == 0.25 and measured["end_ramp"][0][1] == 0.25
    kept = [p for p in readings.glob("*/*.json") if p not in before]
    assert len(kept) == 1 and not list(kept[0].parent.glob("*.pcm"))
    # Dev mode only: read from the file again, whatever's kept (here, a reading changed by hand).
    again = f"{levels}/again"
    assert (await owner.post(again, headers=HEAD)).status_code == 404
    kept[0].write_text(json.dumps({**json.loads(kept[0].read_text()), "levels": [-1.0] * 128}))
    monkeypatch.setattr(get_settings(), "mode", "dev")
    assert (await owner.post(again, headers=HEAD)).json()["levels"] == loud
    assert json.loads(kept[0].read_text())["levels"] == loud
    other = f"/api/libraries/{mine}/player/tracks/{keys['Paranoid Android']}/levels"

    # A file that's gone since the scan: no curve, and nothing to fail over.
    file.unlink()
    assert (await owner.get(stream, params={"player": PLAYER})).status_code == 502
    (folder / "Radiohead" / "OK Computer" / "02 Paranoid Android.flac").unlink()
    gone = await owner.get(other)
    assert (gone.status_code, gone.json()) == (
        200,
        {"levels": [], "start_ramp": [], "end_ramp": []},
    )
    assert (await owner.get(levels)).json()["levels"] == loud  # (kept)


def _titles(queue: dict[str, Any]) -> list[str]:
    return [i["title"] for i in queue["items"]]


@pytest.mark.db
async def test_play_queues_are_kept_here(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    base = f"/api/libraries/{mine}/player"
    async with get_sessionmaker()() as db:
        album = await db.scalar(
            select(Track.album_item_key).where(Track.item_key == keys["Karma Police"])
        )
        for title, lufs in (("Paranoid Android", -8.0), ("Karma Police", -12.0)):
            db.add(
                TrackAnalysis(
                    library_id=sid,
                    item_key=keys[title],
                    audio_id=title,
                    measures={"loudness_lufs": lufs},
                )
            )
        await db.commit()

    # An album, from its second track: in the album's order, each track described.
    made = await owner.post(
        f"{base}/queues",
        json={"kind": "album", "key": album, "start_item_key": keys["Karma Police"]},
        headers=HEAD,
    )
    assert made.status_code == 200, made.text
    queue = made.json()
    assert _titles(queue) == ["Paranoid Android", "Karma Police"]
    assert queue["total"] == 2 and queue["shuffled"] is False
    first, second = queue["items"]
    assert queue["selected_item_id"] == second["item_id"]
    assert (first["artist"], first["album"], first["year"]) == ("Radiohead", "OK Computer", 1997)
    assert (first["codec"], first["container"], first["sampling_rate"]) == ("flac", "flac", 44100)
    assert first["bit_depth"] == 16 and first["bitrate"] > 0
    # Levels from the analysis: each track to -18 LUFS, and the album's for both.
    assert (first["loudness"], first["gain"], second["gain"]) == (-8.0, -10.0, -6.0)
    assert first["album_gain"] == second["album_gain"] and -10.0 < first["album_gain"] < -6.0
    qid = queue["queue_id"]

    # Tracks put in after one, in the order given; and one at the end.
    added = await owner.post(
        f"{base}/queues/{qid}/items",
        json={
            "item_keys": [keys["Glory Box"], keys["Mysterons"]],
            "after_item_id": first["item_id"],
        },
        headers=HEAD,
    )
    assert added.status_code == 200, added.text
    last = await owner.post(
        f"{base}/queues/{qid}/items", json={"item_keys": [keys["A demo"]]}, headers=HEAD
    )
    assert last.status_code == 200, last.text
    read = (await owner.get(f"{base}/queues/{qid}", headers=HEAD)).json()
    assert _titles(read) == ["Paranoid Android", "Glory Box", "Mysterons", "Karma Police", "A demo"]
    assert read["total"] == 5 and read["version"] > queue["version"]
    ids = {i["title"]: i["item_id"] for i in read["items"]}

    # Moved to the start, and taken out.
    moved = await owner.post(
        f"{base}/queues/{qid}/items/{ids['A demo']}/move",
        json={"after_item_id": None},
        headers=HEAD,
    )
    assert _titles(moved.json())[0] == "A demo"
    gone = await owner.delete(f"{base}/queues/{qid}/items/{ids['Mysterons']}", headers=HEAD)
    assert gone.status_code == 204
    order = ["A demo", "Paranoid Android", "Glory Box", "Karma Police"]
    assert _titles((await owner.get(f"{base}/queues/{qid}", headers=HEAD)).json()) == order

    # The player says where it is: a shuffle leaves that track and those before it alone, and
    # turning it off puts the queue back as it was.
    told = await owner.post(
        f"{base}/timeline",
        json={
            "queue_id": qid,
            "item_id": ids["Paranoid Android"],
            "item_key": keys["Paranoid Android"],
            "state": "playing",
            "time_ms": 1000,
            "duration_ms": 60000,
        },
        headers=HEAD,
    )
    assert told.status_code == 200, told.text
    shuffled = (
        await owner.post(f"{base}/queues/{qid}/shuffle", json={"shuffle": True}, headers=HEAD)
    ).json()
    assert shuffled["shuffled"] is True
    assert shuffled["selected_item_id"] == ids["Paranoid Android"]
    assert _titles(shuffled)[:2] == order[:2] and sorted(_titles(shuffled)) == sorted(order)
    back = (
        await owner.post(f"{base}/queues/{qid}/shuffle", json={"shuffle": False}, headers=HEAD)
    ).json()
    assert (_titles(back), back["shuffled"]) == (order, False)

    # A queue shuffled from the start plays the track asked for first.
    mixed = await owner.post(
        f"{base}/queues",
        json={
            "kind": "songs",
            "item_keys": list(keys.values()),
            "shuffle": True,
            "start_item_key": keys["Glory Box"],
        },
        headers=HEAD,
    )
    assert _titles(mixed.json())[0] == "Glory Box" and mixed.json()["total"] == len(keys)

    # A queue is its owner's: someone else's player doesn't get it.
    friend = await signed_in(app, "friend", admin=owner)
    theirs = next(
        s["id"] for s in (await friend.get("/api/libraries")).json() if s["kind"] == "own"
    )
    other = await friend.get(f"/api/libraries/{theirs}/player/queues/{qid}", headers=HEAD)
    assert other.status_code == 404


@pytest.mark.db
async def test_talk_at_a_tracks_edges_is_given_to_skip(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    """Where the music starts after a spoken intro, and where talk at the end begins: from the
    analysis, three seconds or more, and none for a skit."""
    from sqlalchemy import update

    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    talks = {
        "Paranoid Android": {"talk_start_s": 12.5, "talk_end_s": 8.0, "talk_share": 0.1},
        "Karma Police": {"talk_start_s": 1.4, "talk_end_s": 0.0, "talk_share": 0.02},  # a hook
        "Glory Box": {"talk_start_s": 50.0, "talk_end_s": 60.0, "talk_share": 0.9},  # a skit
    }
    async with get_sessionmaker()() as db:
        await db.execute(update(Track).where(Track.library_id == sid).values(duration_ms=240_000))
        for title, measures in talks.items():
            db.add(
                TrackAnalysis(
                    library_id=sid, item_key=keys[title], audio_id=title, measures=measures
                )
            )
        await db.commit()
    made = await owner.post(
        f"/api/libraries/{mine}/player/queues",
        json={"kind": "songs", "item_keys": [keys[t] for t in (*talks, "Mysterons")]},
        headers=HEAD,
    )
    assert made.status_code == 200, made.text
    edges = {i["title"]: (i["music_from"], i["music_until"]) for i in made.json()["items"]}
    assert edges == {
        "Paranoid Android": (12.5, 232.0),
        "Karma Police": (None, None),
        "Glory Box": (None, None),
        "Mysterons": (None, None),  # (not analysed)
    }


@pytest.mark.db
async def test_tracks_are_described_for_keeping(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    """What the app keeps on the phone: each track as a queue has it, with no queue made."""
    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    url = f"/api/libraries/{mine}/player/tracks/described"
    async with get_sessionmaker()() as db:
        album = await db.scalar(
            select(Track.album_item_key).where(Track.item_key == keys["Karma Police"])
        )
        before = await db.scalar(select(func.count()).select_from(OwnQueue))

    # An album, in its order, each track described as in a queue.
    got = await owner.post(url, json={"kind": "album", "key": album}, headers=CSRF)
    assert got.status_code == 200, got.text
    items = got.json()["items"]
    assert _titles(got.json()) == ["Paranoid Android", "Karma Police"]
    assert [i["item_id"] for i in items] == [1, 2]
    first = items[0]
    assert (first["artist"], first["album"], first["year"]) == ("Radiohead", "OK Computer", 1997)
    assert (first["codec"], first["sampling_rate"], first["bit_depth"]) == ("flac", 44100, 16)
    assert first["bitrate"] > 0 and first["album_item_key"] == album

    # Given tracks, as given; one that isn't there is left out.
    given = [keys["Glory Box"], keys["Mysterons"], 999999]
    got = await owner.post(url, json={"kind": "songs", "item_keys": given}, headers=CSRF)
    assert _titles(got.json()) == ["Glory Box", "Mysterons"]

    # Nothing asked for, and nothing to say which.
    nothing = await owner.post(url, json={"kind": "songs", "item_keys": []}, headers=CSRF)
    assert nothing.status_code == 422
    which = await owner.post(url, json={"kind": "album"}, headers=CSRF)
    assert which.status_code == 422

    # No queue was made for any of it.
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(func.count()).select_from(OwnQueue)) == before


def _at(qid: int, item: dict[str, Any], time_ms: int, duration_ms: int = 60000) -> dict[str, Any]:
    return {
        "queue_id": qid,
        "item_id": item["item_id"],
        "item_key": item["item_key"],
        "state": "playing",
        "time_ms": time_ms,
        "duration_ms": duration_ms,
    }


@pytest.mark.db
async def test_plays_and_ratings_are_kept_here(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    base = f"/api/libraries/{mine}/player"
    made = await owner.post(
        f"{base}/queues",
        json={"kind": "songs", "item_keys": [keys["Glory Box"], keys["Mysterons"]]},
        headers=HEAD,
    )
    qid = made.json()["queue_id"]
    first, second = made.json()["items"]

    async def state(title: str) -> tuple[Any, ...]:
        async with get_sessionmaker()() as db:
            row = await db.execute(
                select(
                    UserItemState.user_rating, UserItemState.view_count, UserItemState.skip_count
                ).where(UserItemState.library_id == sid, UserItemState.item_key == keys[title])
            )
            return tuple(row.one())

    firefox = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:140.0) Gecko/20100101 Firefox/140.0"

    async def tell(item: dict[str, Any], time_ms: int) -> None:
        told = await owner.post(
            f"{base}/timeline",
            json=_at(qid, item, time_ms),
            headers={**HEAD, "User-Agent": firefox},
        )
        assert told.status_code == 200, told.text

    # Not a play until it's half heard; then one play, however often the player reports.
    await tell(first, 1000)
    await tell(first, 16000)
    assert await _rows("SELECT 1 FROM listens") == []
    await tell(first, 31000)
    await tell(first, 46000)
    listens = await _rows(
        "SELECT source, track_name, artist_name, album_name, item_key FROM listens"
    )
    assert [tuple(row) for row in listens] == [
        ("own", "Glory Box", "Portishead", "Dummy", keys["Glory Box"])
    ]
    assert await state("Glory Box") == (None, 1, 0)
    # ...with where it was heard, as a Plex play has: the player, and the home network.
    heard = await _rows("SELECT client, address, network, location FROM listens")
    assert [tuple(row) for row in heard] == [
        ("Firefox · macOS", "127.0.0.1", "lan", "Local network")
    ]

    # Left after a few seconds: a skip, not a play. Then the first again, from the start: a
    # second play of it.
    await tell(second, 5000)
    await tell(first, 0)
    assert await state("Mysterons") == (None, 0, 1)
    await tell(first, 40000)
    assert len(await _rows("SELECT 1 FROM listens")) == 2
    assert await state("Glory Box") == (None, 2, 0)
    history = (await owner.get("/api/listens")).json()
    assert {(i["source"], i["track_name"]) for i in history["items"]} == {("own", "Glory Box")}

    # Each track is noted as it plays: left with less than most of it heard, and another
    # starting straight after, is a skip in the statistics. (What's playing now isn't in yet.)
    skipped = (await owner.get("/api/stats/skips", params={"library_id": mine})).json()
    assert (skipped["threshold"], skipped["watching"]) == (80, True)
    assert {(i["name"], i["artist"], i["skips"], i["plays"]) for i in skipped["items"]} == {
        ("Glory Box", "Portishead", 1, 1),  # (46 s of the minute, then on to the next)
        ("Mysterons", "Portishead feat. A Guest", 1, 1),
    }
    rate = (await owner.get("/api/stats/skip-rate", params={"library_id": mine})).json()
    assert (rate["skips"], rate["plays"]) == (2, 2)
    await owner.put("/api/auth/me/preferences", json={"skip_threshold": 50}, headers=CSRF)
    lenient = (await owner.get("/api/stats/skips", params={"library_id": mine})).json()
    assert [(i["name"], i["skips"]) for i in lenient["items"]] == [("Mysterons", 1)]
    seen = await _rows(
        "SELECT client, network, max_offset_ms, duration_ms, ended_at IS NULL AS open"
        " FROM play_sessions ORDER BY id"
    )
    assert [tuple(row) for row in seen] == [
        ("Firefox · macOS", "lan", 46000, 60000, False),
        ("Firefox · macOS", "lan", 5000, 60000, False),
        ("Firefox · macOS", "lan", 40000, 60000, True),
    ]

    # A rating is Humpback's own to keep, and to undo.
    ratings = f"/api/libraries/{mine}/ratings"
    rated = await owner.post(
        ratings, json={"item_key": keys["Glory Box"], "rating": 8}, headers=CSRF
    )
    assert rated.status_code == 200, rated.text
    assert await state("Glory Box") == (8.0, 2, 0)
    assert (await owner.post(f"{ratings}/undo", headers=CSRF)).status_code == 200
    assert await state("Glory Box") == (None, 2, 0)
    await owner.post(ratings, json={"item_key": keys["Glory Box"], "rating": 10}, headers=CSRF)

    # The file goes and comes back: its rating and plays are still its own.
    file = folder / "Portishead" / "Dummy" / "11 Glory Box.flac"
    copy = folder / "Portishead" / "Dummy" / "11 Glory Box (copy).flac"
    away = folder.parent / "away.flac"
    file.rename(away)
    copy.unlink()
    assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 200
    assert (await _scanned(owner))["tracks"] == 4
    assert await state("Glory Box") == (10.0, 2, 0)
    assert (await _keys(sid)).get("Glory Box") is None
    away.rename(file)
    assert (await owner.post(f"{URL}/scan", headers=CSRF)).status_code == 200
    assert (await _scanned(owner))["tracks"] == 5
    assert (await _keys(sid))["Glory Box"] == keys["Glory Box"]
    assert await state("Glory Box") == (10.0, 2, 0)


@pytest.mark.db
async def test_plays_with_no_connection_are_told_later(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    base = f"/api/libraries/{mine}/player"
    phone = {**HEAD, "User-Agent": "HumpbackiOS/0.5 (iPhone; iOS 27.3)"}
    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    flight = now - dt.timedelta(hours=5)

    async def tell(*plays: tuple[int, dt.datetime]) -> None:
        told = await owner.post(
            f"{base}/plays",
            json={"plays": [{"item_key": k, "started_at": at.isoformat()} for k, at in plays]},
            headers=phone,
        )
        assert told.status_code == 204, told.text

    async def listens() -> list[tuple[Any, ...]]:
        rows = await _rows("SELECT track_name, listened_at, client FROM listens ORDER BY id")
        return [tuple(row) for row in rows]

    # In the history from when they started, by the player that told them. A track that isn't
    # in the library is passed over, and a clock that's ahead gives now at the latest.
    glory, mysterons = keys["Glory Box"], keys["Mysterons"]
    plays = [
        (mysterons, flight + dt.timedelta(minutes=1)),
        (glory, flight),
        (999_999_999, flight),
    ]
    await tell(*plays)
    app_name = "Humpback iOS v. 0.5"
    heard = [
        ("Glory Box", flight, app_name),
        ("Mysterons", flight + dt.timedelta(minutes=1), app_name),
    ]
    assert await listens() == heard

    # Told again (the answer was lost), a moment off or not: there already.
    await tell(*plays)
    await tell((glory, flight + dt.timedelta(seconds=9)))
    assert await listens() == heard

    # They were last played then, not when it was told; and a play since then stays the last.
    async def last(key: int) -> tuple[Any, ...]:
        async with get_sessionmaker()() as db:
            row = await db.execute(
                select(UserItemState.view_count, UserItemState.last_viewed_at).where(
                    UserItemState.library_id == sid, UserItemState.item_key == key
                )
            )
            return tuple(row.one())

    assert await last(glory) == (1, flight)
    before = flight - dt.timedelta(days=1)
    await tell((glory, before))
    assert await last(glory) == (2, flight)
    await tell((glory, now + dt.timedelta(days=2)))
    assert (await listens())[-1][1] < now + dt.timedelta(minutes=5)

    # With history off, nothing's kept.
    counted = len(await listens())
    await owner.put("/api/auth/me/preferences", json={"player": {"history": False}}, headers=CSRF)
    await tell((mysterons, before))
    assert len(await listens()) == counted


@pytest.mark.db
async def test_playlists_are_kept_here(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    from tests.test_playlists import run_queued_builds

    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    base = f"/api/libraries/{mine}/playlists"

    # One of Humpback's playlists (these tracks, as listed), built: it's a playlist here,
    # with a key no track has, and an image of its own.
    wanted = [keys["Mysterons"], keys["Glory Box"], keys["Karma Police"]]
    made = await owner.post(
        base,
        json={
            "name": "Trip",
            "description": "Slow ones",
            "definition": {"tracks": wanted, "order": "listed", "limit": None},
        },
        headers=CSRF,
    )
    assert made.status_code == 201, made.text
    built = await run_queued_builds()
    assert [(p.status, p.error) for p in built] == [("ok", None)]
    key = built[0].playlist_key
    assert key is not None and key not in keys.values()
    kept = await _rows("SELECT title, summary, track_keys, pictured_at FROM own_playlists")
    assert [tuple(row)[:3] for row in kept] == [("Trip", "Slow ones", wanted)]
    assert kept[0][3] is not None
    picture = await owner.get(
        f"/api/libraries/{mine}/image",
        params={"path": f"/playlists/{key}/composite/1", "size": 256},
    )
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/jpeg"

    # It plays, in its order.
    queue = await owner.post(
        f"/api/libraries/{mine}/player/queues", json={"kind": "playlist", "key": key}, headers=HEAD
    )
    assert queue.status_code == 200, queue.text
    assert _titles(queue.json()) == ["Mysterons", "Glory Box", "Karma Police"]
    described = await owner.post(
        f"/api/libraries/{mine}/player/tracks/described",
        json={"kind": "playlist", "key": key},
        headers=CSRF,
    )
    assert _titles(described.json()) == ["Mysterons", "Glory Box", "Karma Police"]

    # One made from a list of tracks (an import) is listed as one not yet Humpback's.
    plain = await owner.post(
        f"{base}/import",
        json={"name": "From a file", "item_keys": [keys["A demo"], keys["Glory Box"]]},
        headers=CSRF,
    )
    assert plain.status_code == 201, plain.text
    others = (await owner.get(f"{base}/other")).json()
    assert [(p["title"], p["tracks"], p["smart"]) for p in others] == [("From a file", 2, False)]

    # Each person's playlists are their own.
    friend = await signed_in(app, "friend", admin=owner)
    theirs = next(
        s["id"] for s in (await friend.get("/api/libraries")).json() if s["kind"] == "own"
    )
    assert (await friend.get(f"/api/libraries/{theirs}/playlists/other")).json() == []
    stolen = await friend.post(
        f"/api/libraries/{theirs}/player/queues",
        json={"kind": "playlist", "key": key},
        headers=HEAD,
    )
    assert stolen.status_code == 404

    # Deleted: gone here too.
    gone = await owner.delete(f"{base}/{made.json()['id']}", headers=CSRF)
    assert gone.status_code == 204, gone.text
    assert [row[0] for row in await _rows("SELECT title FROM own_playlists")] == ["From a file"]
