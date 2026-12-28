"""How popular tracks are, asked of ListenBrainz (humpback.popularity_sources)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback import popularity_sources as sources
from humpback.api.routes import admin
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import NetworkFilled, Track
from humpback.federation import popularity
from humpback.sync.parse import normalise_title
from tests.fakes import CSRF, FakePlex
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library

ONE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
TOKEN = "12345678-abcd-4abc-8abc-1234567890ab"
OTHER = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


def rec(name: Any, listeners: Any) -> dict[str, Any]:
    return {"recording_name": name, "total_user_count": listeners, "total_listen_count": 1}


def test_listeners_by_title() -> None:
    found = sources.by_title(
        [
            rec("Deep Cut", 3),
            rec("Hit", 40),
            rec("Hit (2011 Remaster)", 90),  # the version most listen to counts
            rec("Hit (Live)", 7),  # a live one is another
            rec("Nobody's", 0),
            rec("Unknown", None),
            rec(None, 5),
            "junk",
        ]
    )
    assert found == {"hit": 90, normalise_title("Hit (Live)"): 7, "deep cut": 3}
    assert next(iter(found)) == "hit"
    with pytest.raises(sources.SourceError):
        sources.by_title({"error": "busy"})


async def test_asks_again_when_the_answer_cannot_be_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sources, "INTERVAL", 0.0)
    answers = [httpx.Response(200, text=""), httpx.Response(200, json=[rec("Hit", 9)])]
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answers.pop(0)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        assert await sources.ask(http, "https://lb.example/", TOKEN, ONE) == {"hit": 9}
        assert seen[0].headers["authorization"] == f"Token {TOKEN}"
        assert seen[0].url.path == f"/1/popularity/top-recordings-for-artist/{ONE}"
        answers = [httpx.Response(400, json={"code": 400})]
        assert await sources.ask(http, "https://lb.example", TOKEN, ONE) == {}
        answers = [httpx.Response(500), httpx.Response(500)]
        with pytest.raises(sources.SourceError):
            await sources.ask(http, "https://lb.example", TOKEN, ONE)
        # (Refused: said at once, not asked again.)
        answers = [httpx.Response(401, json={"code": 401})]
        with pytest.raises(sources.TokenRefused):
            await sources.ask(http, "https://lb.example", TOKEN, ONE)


@pytest.mark.db
async def test_fills_what_has_no_number(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sources, "INTERVAL", 0.0)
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
        assert len(mine) >= 2, rows
        (first, one), (second, two) = list(mine.items())[:2]
        await db.execute(text("UPDATE artists SET mbid = NULL WHERE library_id = :l"), {"l": lib})
        await db.execute(
            text("UPDATE artists SET mbid = :m WHERE library_id = :l AND item_key = :a"),
            {"m": ONE, "l": lib, "a": artist},
        )
        # (Everyone on the album is its artist here; one track has a number from Plex.)
        await db.execute(
            text(
                "UPDATE tracks t SET popularity = NULL, artist_key = a.name_key FROM artists a "
                "WHERE t.library_id = :l AND a.library_id = :l AND a.item_key = :a "
                "AND t.artist_item_key = :a"
            ),
            {"l": lib, "a": artist},
        )
        await db.execute(
            text("UPDATE tracks SET popularity = 777 WHERE library_id = :l AND item_key = :k"),
            {"l": lib, "k": two},
        )
        await db.commit()

    said = {first: 100, second: 200}
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, json=[rec(t, n) for t, n in said.items()])

    async def run() -> tuple[int, int]:
        async with (
            get_sessionmaker()() as db,
            httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http,
        ):
            return await sources.look_up(db, http, get_settings())

    async def numbers() -> dict[int, int | None]:
        async with get_sessionmaker()() as db:
            got = await db.execute(
                select(Track.item_key, Track.popularity).where(
                    Track.library_id == lib, Track.item_key.in_([one, two])
                )
            )
            return {k: p for k, p in got.all()}

    async def ago(days: int) -> None:
        async with get_sessionmaker()() as db:
            await db.execute(
                text("UPDATE artist_counts SET checked_at = :at"),
                {"at": dt.datetime.now(dt.UTC) - dt.timedelta(days=days)},
            )
            await db.commit()

    # Without a token nothing's asked. One is checked before it's kept, and put to use at once.
    assert await run() == (0, 0)
    lb = "https://api.listenbrainz.org/1/validate-token"
    plex.router.get(lb).mock(return_value=httpx.Response(200, json={"valid": False}))
    url = "/api/admin/listenbrainz"
    refused = await owner.put(url, json={"api_key": TOKEN}, headers=CSRF)
    assert (refused.status_code, "accept" in refused.json()["detail"]) == (400, True)
    assert (await owner.put(url, json={"api_key": "nonsense"}, headers=CSRF)).status_code == 422
    assert (await owner.get(url)).json() == {"configured": False, "source": None}
    plex.router.get(lb).mock(
        return_value=httpx.Response(200, json={"valid": True, "user_name": "someone"})
    )
    enqueued: list[bool] = []

    async def enqueue() -> None:
        enqueued.append(True)

    monkeypatch.setattr(admin, "enqueue_popularity_lookup", enqueue)
    kept = await owner.put(url, json={"api_key": TOKEN}, headers=CSRF)
    assert kept.json() == {"configured": True, "source": "settings"}
    assert enqueued == [True] and TOKEN not in kept.text

    # Off: nothing's asked.
    await owner.put("/api/admin/services/listenbrainz", json={"enabled": False}, headers=CSRF)
    assert await run() == (0, 0)
    await owner.put("/api/admin/services/listenbrainz", json={"enabled": True}, headers=CSRF)
    assert asked == []

    # The one without gets a number, on Last.fm's scale; the one with keeps its own.
    done, changed = await run()
    assert (done, asked) == (1, [ONE]) and changed >= 1
    assert await numbers() == {one: 500, two: 777}
    async with get_sessionmaker()() as db:
        marks = (await db.execute(select(NetworkFilled.item_key, NetworkFilled.given_by))).all()
        assert (one, "listenbrainz") in [tuple(m) for m in marks]
        assert two not in [m[0] for m in marks]
        assert await popularity.filled(db) == 0  # (not the network's)
        top = await db.scalar(
            text("SELECT popularity FROM artists WHERE library_id = :l AND item_key = :a"),
            {"l": lib, "a": artist},
        )
        assert top is not None and top >= 1277

    # Not again so soon; after 60 days it is, and the number follows. A week does when there's
    # something new out.
    said[first] = 120
    assert (await run())[0] == 0
    await ago(8)
    assert (await run())[0] == 0
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "INSERT INTO release_groups (artist_mbid, mbid, title, title_norm, kind, "
                "secondary_types, released) VALUES (:m, :o, 'New', 'new', 'album', '[]', :d)"
            ),
            {"m": ONE, "o": OTHER, "d": dt.datetime.now(dt.UTC).date() - dt.timedelta(days=30)},
        )
        await db.commit()
    assert (await run())[0] == 1
    assert await numbers() == {one: 600, two: 777}

    # Music that comes in later is filled in from what's kept, without asking.
    async with get_sessionmaker()() as db:
        await db.execute(
            text("UPDATE tracks SET popularity = NULL WHERE library_id = :l AND item_key = :k"),
            {"l": lib, "k": two},
        )
        await db.commit()
    assert await run() == (0, 1)
    assert await numbers() == {one: 600, two: 1000}

    # What somebody else said stays theirs.
    async with get_sessionmaker()() as db:
        await db.execute(
            text("UPDATE network_filled SET given_by = NULL WHERE item_key = :k"), {"k": one}
        )
        await db.execute(
            text("UPDATE tracks SET popularity = 42 WHERE library_id = :l AND item_key = :k"),
            {"l": lib, "k": one},
        )
        await db.commit()
    await ago(61)
    assert (await run())[0] == 1
    assert await numbers() == {one: 42, two: 1000}
