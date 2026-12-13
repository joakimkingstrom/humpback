"""Importing listening history from Libre.fm, a Maloja server, and Spotify's and Apple
Music's data exports."""

from __future__ import annotations

import datetime as dt
import io
import json
import zipfile
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Listen, ListenImport
from humpback.history.lastfm import Scrobble
from humpback.history.lastfm_import import run_lastfm_import
from humpback.history.maloja_import import run_maloja_import, server_address
from humpback.history.store import insert_listens, scrobble_row
from humpback.security.crypto import token_cipher
from tests.fakes import CSRF, FakePlex, sign_in

pytestmark = pytest.mark.db

START = 1_700_000_000
LIBREFM = "https://libre.fm/2.0/"
MALOJA = "http://maloja.test:42010"
RAW = {**CSRF, "content-type": "application/octet-stream"}


async def no_sleep(_: float) -> None:
    return None


async def queued() -> list[int]:
    async with get_sessionmaker()() as db:
        return list(
            await db.scalars(select(ListenImport.id).where(ListenImport.status == "queued"))
        )


async def listens() -> list[Listen]:
    async with get_sessionmaker()() as db:
        return list(await db.scalars(select(Listen).order_by(Listen.listened_at)))


async def job(import_id: int) -> ListenImport:
    async with get_sessionmaker()() as db:
        found = await db.get(ListenImport, import_id)
    assert found is not None
    return found


async def test_librefm_reads_like_lastfm_without_a_key(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    asked: list[dict[str, str]] = []

    def libre(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        asked.append(params)
        if params["user"] != "joakim":
            return httpx.Response(200, json={"error": 6, "message": "No user with that name"})
        if params["method"] == "user.getInfo":
            return httpx.Response(200, json={"user": {"name": "joakim", "playcount": "2"}})
        tracks = [
            {
                "artist": {"#text": "Portishead"},
                "name": "Roads",
                "album": {"#text": "Dummy"},
                "date": {"uts": str(START + i * 600)},
            }
            for i in range(2)
        ]
        attr = {"page": "1", "totalPages": "1", "total": "2"}
        return httpx.Response(200, json={"recenttracks": {"track": tracks, "@attr": attr}})

    plex.router.get(url__startswith=LIBREFM).mock(side_effect=libre)
    nobody = await owner.post("/api/listens/imports/librefm", json={"username": "x"}, headers=CSRF)
    assert nobody.status_code == 400
    assert "Libre.fm has no user called" in nobody.json()["detail"]
    started = await owner.post(
        "/api/listens/imports/librefm", json={"username": "joakim"}, headers=CSRF
    )
    assert started.status_code == 201, started.text
    [import_id] = await queued()
    async with httpx.AsyncClient() as http, get_sessionmaker()() as db:
        await run_lastfm_import(db, http, get_settings(), import_id, sleep=no_sleep)
    assert (await job(import_id)).status == "succeeded"
    assert [(x.source, x.track_name) for x in await listens()] == [("librefm", "Roads")] * 2
    assert all(a["api_key"] == "humpback" for a in asked)
    status = (await owner.get("/api/listens/imports/librefm")).json()
    assert (status["username"], status["last"]["status"]) == ("joakim", "succeeded")


def test_maloja_addresses() -> None:
    assert server_address("maloja.local:42010/") == "http://maloja.local:42010"
    assert server_address(" https://me.example/maloja ") == "https://me.example/maloja"
    with pytest.raises(Exception, match="isn't a Maloja server"):
        server_address("ftp://x")


async def test_maloja_with_its_key_kept_for_the_run(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    scrobbles: list[dict[str, Any]] = [
        {
            "time": START + 1000 - i * 300,
            "duration": 200,
            "track": {
                "artists": ["Massive Attack", "Tracey Thorn"],
                "title": f"Protection {i}",
                "album": {"albumtitle": "Protection"},
            },
        }
        for i in range(3)
    ] + [{"time": START, "track": {"artists": [], "title": "No one"}}]

    def maloja(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        if params.get("key") != "secret-key":
            return httpx.Response(403, json={"status": "failure"})
        page, per = int(params["page"]), int(params["perpage"])
        part = scrobbles[page * per : (page + 1) * per]
        more = (page + 1) * per < len(scrobbles)
        pagination = {"page": page, "next_page": "/next" if more else None}
        return httpx.Response(200, json={"status": "ok", "list": part, "pagination": pagination})

    plex.router.get(f"{MALOJA}/apis/mlj_1/scrobbles").mock(side_effect=maloja)
    keyless = await owner.post(
        "/api/listens/imports/maloja", json={"address": "maloja.test:42010"}, headers=CSRF
    )
    assert keyless.status_code == 400
    assert "wants an API key" in keyless.json()["detail"]
    started = await owner.post(
        "/api/listens/imports/maloja",
        json={"address": "maloja.test:42010", "key": "secret-key"},
        headers=CSRF,
    )
    assert started.status_code == 201, started.text
    assert started.json()["username"] == MALOJA
    [import_id] = await queued()
    stored = await job(import_id)
    assert stored.secret_enc and "secret-key" not in stored.secret_enc
    async with httpx.AsyncClient() as http, get_sessionmaker()() as db:
        await run_maloja_import(db, http, token_cipher(get_settings()), import_id, sleep=no_sleep)
    done = await job(import_id)
    assert (done.status, done.stats, done.secret_enc) == (
        "succeeded",
        {"added": 3, "existing": 0},
        None,
    )
    got = await listens()
    assert {(x.artist_name, x.album_name, x.duration_ms) for x in got} == {
        ("Massive Attack", "Protection", 200_000)
    }


def zipped(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return out.getvalue()


async def test_spotify_history_zip(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    end = dt.datetime.fromtimestamp(START, dt.UTC)
    extended = [
        {
            "ts": end.isoformat().replace("+00:00", "Z"),
            "ms_played": 200_000,
            "master_metadata_track_name": "Teardrop",
            "master_metadata_album_artist_name": "Massive Attack",
            "master_metadata_album_album_name": "Mezzanine",
        },
        {  # skipped after a few seconds: not a play
            "ts": end.isoformat(),
            "ms_played": 4_000,
            "master_metadata_track_name": "Angel",
            "master_metadata_album_artist_name": "Massive Attack",
            "master_metadata_album_album_name": "Mezzanine",
        },
        {"ts": end.isoformat(), "ms_played": 900_000, "episode_name": "A podcast"},
    ]
    account = [
        {"endTime": "2023-01-01 10:00", "artistName": "Björk", "trackName": "Joga", "msPlayed": 1},
        {
            "endTime": "2023-01-02 10:00",
            "artistName": "Björk",
            "trackName": "Hunter",
            "msPlayed": 60_000,
        },
    ]
    # The same Teardrop, scrobbled to Last.fm as it started: counted once.
    async with get_sessionmaker()() as db:
        user_id = (await owner.get("/api/auth/me")).json()["id"]
        started_at = end - dt.timedelta(milliseconds=200_000)
        lastfm = Scrobble(started_at, "Massive Attack", "Mezzanine", "Teardrop", None, None, None)
        await insert_listens(db, [scrobble_row(user_id, None, "lastfm", lastfm)])
        await db.commit()

    body = zipped(
        {
            "Spotify Extended Streaming History/Streaming_History_Audio_2023_0.json": json.dumps(
                extended
            ).encode(),
            "Spotify Extended Streaming History/Streaming_History_Video_2023.json": b"[]",
            "MyData/StreamingHistory_music_0.json": json.dumps(account).encode(),
        }
    )
    sent = await owner.post(
        "/api/listens/imports/spotify/file?name=my_spotify_data.zip", content=body, headers=RAW
    )
    assert sent.status_code == 201, sent.text
    assert (sent.json()["status"], sent.json()["stats"]) == (
        "succeeded",
        {"added": 2, "existing": 0, "no_artist": 0},
    )
    got = {x.track_name: x for x in await listens() if x.source == "spotify"}
    assert set(got) == {"Teardrop", "Hunter"}
    assert got["Teardrop"].listened_at == started_at
    assert got["Teardrop"].duplicate_of is not None

    wrong = await owner.post("/api/listens/imports/spotify/file", content=b"{}", headers=RAW)
    assert wrong.status_code == 400
    assert "No streaming history found" in wrong.json()["detail"]


async def test_apple_music_play_activity_in_its_zip_in_a_zip(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    csv = (
        "Album Name,Song Name,Artist Name,Event Start Timestamp,Event Type,Media Type,"
        "Play Duration Milliseconds\n"
        "Homogenic,Joga,Björk,2023-03-01T10:00:00.000Z,PLAY_END,AUDIO,240000\n"
        "Homogenic,Bachelorette,,2023-03-01T10:05:00.000Z,PLAY_END,AUDIO,240000\n"
        "Homogenic,Hunter,Björk,2023-03-01T10:10:00.000Z,PLAY_END,AUDIO,3000\n"
        "Homogenic,Hunter,Björk,2023-03-01T10:11:00.000Z,PLAY_START,AUDIO,0\n"
    ).encode()
    inner = zipped({"Apple_Media_Services/Apple Music Activity/Apple Music Play Activity.csv": csv})
    body = zipped({"Apple Media Services information/Apple_Media_Services.zip": inner})
    sent = await owner.post(
        "/api/listens/imports/applemusic/file?name=export.zip", content=body, headers=RAW
    )
    assert sent.status_code == 201, sent.text
    assert sent.json()["stats"] == {"added": 1, "existing": 0, "no_artist": 1}
    [joga] = await listens()
    assert (joga.source, joga.artist_name, joga.track_name, joga.album_name) == (
        "applemusic",
        "Björk",
        "Joga",
        "Homogenic",
    )
    # Again: nothing new.
    again = await owner.post("/api/listens/imports/applemusic/file", content=body, headers=RAW)
    assert again.json()["stats"]["existing"] == 1
