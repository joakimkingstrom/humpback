"""How popular tracks are, asked of Last.fm itself (humpback.popularity_lastfm)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback import own_library
from humpback import popularity_lastfm as lastfm
from humpback.api.routes import admin
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.instance import get_lastfm_numbers
from humpback.db.models import Album, ArtistCount, ServiceUse, Track
from humpback.federation import friends_words
from humpback.history.lastfm import LastFmClient, LastFmError
from tests.fakes import CSRF, FakePlex
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library

ONE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
RECORDING = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
KEY = "0123456789abcdef0123456789abcdef"
URL = "https://lastfm.example/2.0/"


def page(tracks: Any, pages: Any = 1) -> httpx.Response:
    return httpx.Response(
        200, json={"toptracks": {"track": tracks, "@attr": {"totalPages": pages}}}
    )


def song(name: Any, listeners: Any) -> dict[str, Any]:
    return {"name": name, "playcount": "999999", "listeners": listeners}


def refused() -> httpx.Response:
    return httpx.Response(403, json={"error": 10, "message": "Invalid API key"})


async def test_asks_page_by_page_for_what_is_wanted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lastfm, "INTERVAL", 0.0)
    seen: list[dict[str, str]] = []
    answers: list[httpx.Response] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(dict(request.url.params))
        return answers.pop(0)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        client = LastFmClient(http, KEY, URL)
        # The version most listen to counts, junk doesn't, and what isn't here isn't kept.
        answers = [
            page([song("Hit", "40"), song("Hit (2011 Remaster)", "90"), song("Other", "70")], "9"),
            page([song(None, "5"), song("Deep Cut", "x"), "junk", song("Deep Cut", "3")], "9"),
        ]
        assert await lastfm.ask(client, "Someone", {"hit", "deep cut"}) == (
            {"hit": 90, "deep cut": 3},
            2,
        )
        assert seen[0]["artist"] == "Someone" and [s["page"] for s in seen] == ["1", "2"]
        # Not listed: 0, after the last page, or as many as are asked for.
        answers = [page(song("Hit", "1"))]  # (one track isn't a list)
        assert await lastfm.ask(client, "Someone", {"hit", "b"}) == ({"hit": 1, "b": 0}, 1)
        answers = [page([], 99)] * lastfm.PAGES
        assert await lastfm.ask(client, "Someone", {"b"}) == ({"b": 0}, lastfm.PAGES)
        answers = [httpx.Response(200, json={"error": 6, "message": "not found"})]
        assert await lastfm.ask(client, "Nobody", {"b"}) == ({"b": 0}, 1)
        answers = [httpx.Response(200, json={"odd": 1})]
        with pytest.raises(LastFmError):
            await lastfm.ask(client, "Someone", {"b"})


@pytest.mark.db
async def test_numbers_of_its_own(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(lastfm, "INTERVAL", 0.0)
    owner, _, lib = await _library(app, plex, folder)
    async with get_sessionmaker()() as db:
        rows = (
            await db.execute(
                select(Track.item_key, Track.title_norm, Track.artist_item_key)
                .where(Track.library_id == lib)
                .order_by(Track.item_key)
            )
        ).all()
        artist = max({r[2] for r in rows}, key=lambda a: len({r[1] for r in rows if r[2] == a}))
        mine = {r[1]: r[0] for r in rows if r[2] == artist}
        (first, one), (second, two) = list(mine.items())[:2]
        for statement in (
            "UPDATE artists SET mbid = NULL WHERE library_id = :l",
            "UPDATE artists SET mbid = :m WHERE library_id = :l AND item_key = :a",
            "UPDATE tracks SET popularity = NULL, mbid = NULL WHERE library_id = :l",
            "UPDATE tracks t SET artist_key = a.name_key FROM artists a WHERE t.library_id = :l "
            "AND a.library_id = :l AND a.item_key = :a AND t.artist_item_key = :a",
            # (One has a number from Plex.)
            "UPDATE tracks SET popularity = 777, mbid = :r WHERE library_id = :l AND item_key = :t",
        ):
            values = {"l": lib, "m": ONE, "a": artist, "r": RECORDING, "t": two}
            await db.execute(
                text(statement), {k: v for k, v in values.items() if f":{k}" in statement}
            )
        await db.commit()

    said = {first: 100, second: 200}
    down = False
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params["artist"])
        return refused() if down else page([song(t, str(n)) for t, n in said.items()])

    async def run() -> int:
        async with (
            get_sessionmaker()() as db,
            httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http,
        ):
            return await lastfm.look_up(db, http, get_settings())

    async def numbers() -> dict[int, tuple[int | None, int | None]]:
        async with get_sessionmaker()() as db:
            got = await db.execute(
                select(Track.item_key, Track.popularity, Track.lastfm).where(
                    Track.library_id == lib, Track.item_key.in_([one, two])
                )
            )
            return {k: (p, n) for k, p, n in got.all()}

    async def ago(days: int) -> None:
        async with get_sessionmaker()() as db:
            await db.execute(
                text("UPDATE artist_counts SET checked_at = :at"),
                {"at": dt.datetime.now(dt.UTC) - dt.timedelta(days=days)},
            )
            await db.commit()

    # Off until it's switched on, which takes a key that Last.fm lets read.
    enqueued: list[bool] = []

    async def enqueue() -> None:
        enqueued.append(True)

    monkeypatch.setattr(admin, "enqueue_lastfm_popularity", enqueue)
    url = "/api/admin/lastfm/popularity"
    none = await owner.put(url, json={"enabled": True}, headers=CSRF)
    assert none.status_code == 400
    api = plex.router.get(url__startswith=get_settings().lastfm_api_url)
    api.mock(return_value=page([song("Creep", "5000000")]))
    await owner.put("/api/admin/lastfm", json={"api_key": KEY}, headers=CSRF)
    assert await run() == 0 and asked == [] and enqueued == []
    api.mock(return_value=refused())
    no = await owner.put(url, json={"enabled": True}, headers=CSRF)
    assert (no.status_code, "Pro" in no.json()["detail"]) == (400, True)
    api.mock(return_value=page([]))
    assert (await owner.put(url, json={"enabled": True}, headers=CSRF)).status_code == 502
    api.mock(return_value=page([song("Creep", "5000000")]))
    yes = await owner.put(url, json={"enabled": True}, headers=CSRF)
    assert yes.json()["popularity"] is True and enqueued == [True]

    # Its own word goes first where it's shown; Plex's stays where it was.
    assert await run() == 1
    assert await numbers() == {one: (None, 100), two: (777, 200)}
    seen = (await owner.get(f"/api/libraries/{lib}/library/artists/{artist}")).json()
    shown = {t["item_key"]: t["popularity"] for t in seen["top_tracks"]}
    assert (shown[one], shown[two], seen["popularity"]) == (100, 200, 300)

    # Other servers get Plex's number, and nothing of Last.fm's.
    async with get_sessionmaker()() as db:
        own = await own_library.find(db)
        assert own is not None
        ours = await friends_words.mine(db, own)
    told = {k: v for k, v in ours.items() if k.startswith("popularity/")}
    assert told == {f"popularity/{RECORDING}": 777}, json.dumps(told)

    # Not again for 30 days, unless there's a title it wasn't asked about.
    assert await run() == 0
    async with get_sessionmaker()() as db:
        await db.execute(
            text("UPDATE artist_counts SET titles = titles - CAST(:t AS text)"), {"t": first}
        )
        await db.commit()
    assert await run() == 1
    await ago(29)
    assert await run() == 0
    await ago(31)
    said[first] = 120
    assert await run() == 1
    assert (await numbers())[one] == (None, 120)

    # Nothing's asked past the month's share; what's too old goes all the same.
    async with get_sessionmaker()() as db:
        await db.merge(
            ServiceUse(
                day=dt.datetime.now(dt.UTC).date(),
                service="lastfm",
                requests=lastfm.MOST_A_MONTH,
                bytes=0,
                last_at=dt.datetime.now(dt.UTC),
            )
        )
        await db.commit()
    await ago(61)
    assert await run() == 0
    assert await numbers() == {one: (None, None), two: (777, None)}
    async with get_sessionmaker()() as db:
        await db.execute(text("DELETE FROM service_use"))
        await db.commit()
    assert await run() == 1

    # A key it no longer takes: they're deleted, along with what was worked out from them.
    down = True
    await ago(31)
    assert await run() == 0
    assert await numbers() == {one: (None, None), two: (777, None)}
    async with get_sessionmaker()() as db:
        assert (await db.scalars(select(ArtistCount.artist_mbid))).all() == []
        assert await db.scalar(select(Track.score).where(Track.item_key == one)) is None
        sums = select(Album.popularity).join(Track, Track.album_item_key == Album.item_key)
        assert await db.scalar(sums.where(Track.item_key == two)) == 777
        assert (await get_lastfm_numbers(db)).refused
    assert (await owner.get("/api/admin/lastfm")).json()["popularity_refused"] is True
    down = False
    assert await run() == 1
    assert (await owner.get("/api/admin/lastfm")).json()["popularity_refused"] is False

    # So they are when it's switched off.
    off = await owner.put(url, json={"enabled": False}, headers=CSRF)
    assert off.json()["popularity"] is False
    assert await run() == 0
    assert await numbers() == {one: (None, None), two: (777, None)}
