"""Remote control between a person's players (humpback.player.commands and
humpback.api.routes.player_remote): only an open player can be told anything, each command
counts for as long as its kind, quick presses make one, the one that asked hears the answer,
a tab nobody clicked says so, each player's line shows the others as they change, and a line
stays open (and seen) however often the others wake it."""

from __future__ import annotations

import asyncio
import datetime as dt
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.api.routes.player_remote import player_line
from humpback.db import get_sessionmaker
from humpback.db.models import NowPlaying, User
from humpback.db.models.base import utcnow
from humpback.own_plays import kind_of
from humpback.player import commands
from humpback.server_stats import playing as now_playing
from tests.fakes import FakePlex
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import HEAD, PLAYER
from tests.test_player_commands import PHONE, PHONE_HEAD, PHONE_NAME, _queue, _timeline


def test_each_kind_of_player_has_its_icon() -> None:
    assert kind_of("HumpbackiOS/0.5 CFNetwork/3826") == "phone"
    assert kind_of("Mozilla/5.0 (Macintosh) Chrome/130.0 HumpbackDesktop/0.9.0") == "desktop"
    assert kind_of("Mozilla/5.0 (Macintosh) Firefox/133.0") == "browser"
    assert kind_of(None) == "browser"


async def _me() -> int:
    async with get_sessionmaker()() as db:
        me = await db.scalar(select(User.id))
        assert me is not None
        return me


async def _row(player: str) -> NowPlaying:
    async with get_sessionmaker()() as db:
        me = await _me()
        row = await db.get(NowPlaying, (me, player))
        assert row is not None
        return row


async def _open(player: str, library_id: int) -> None:
    async with get_sessionmaker()() as db:
        await now_playing.line_open(db, await _me(), player, library_id, PHONE_NAME, "phone")
        await db.commit()


@pytest.mark.db
async def test_only_an_open_player_can_be_told(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, base, queue = await _queue(app, plex, folder)
    nobody = await owner.post(
        f"{base}/players/nobody-0001/commands", json={"command": "pause"}, headers=PHONE_HEAD
    )
    assert nobody.status_code == 404

    # The browser has played, but its line isn't open: it can't be told.
    await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
    closed = await owner.post(
        f"{base}/players/{PLAYER}/commands", json={"command": "pause"}, headers=PHONE_HEAD
    )
    assert closed.status_code == 409

    await _open(PLAYER, (await _row(PLAYER)).library_id or 0)
    sent = await owner.post(
        f"{base}/players/{PLAYER}/commands",
        json={"command": "volume", "level": 0.4},
        headers=PHONE_HEAD,
    )
    assert sent.status_code == 200, sent.text
    assert (
        sent.json()["command"],
        sent.json()["level"],
        sent.json()["by"],
        sent.json()["by_player"],
    ) == ("volume", 0.4, PHONE_NAME, PHONE)
    # (A seek needs its place; a player can't tell itself.)
    unsaid = await owner.post(
        f"{base}/players/{PLAYER}/commands", json={"command": "seek"}, headers=PHONE_HEAD
    )
    assert unsaid.status_code == 422
    itself = await owner.post(
        f"{base}/players/{PLAYER}/commands", json={"command": "pause"}, headers=HEAD
    )
    assert itself.status_code == 400

    # Without its line, the browser hears in its timeline's answer.
    [told] = (await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)).json()[
        "commands"
    ]
    assert (told["command"], told["level"]) == ("volume", 0.4)

    # Something new to play there: the one that sent it plays on (`moved` false).
    started = await owner.post(
        f"{base}/players/{PLAYER}/commands",
        json={"command": "carry_on", "queue_id": 7, "item_id": 70, "moved": False},
        headers=PHONE_HEAD,
    )
    assert started.status_code == 200, started.text
    assert (started.json()["moved"], started.json()["by_player"]) == (False, PHONE)


@pytest.mark.db
async def test_a_tab_nobody_clicked_says_so(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, base, queue = await _queue(app, plex, folder)
    await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
    library_id = (await _row(PLAYER)).library_id or 0

    async def can_start() -> bool:
        [browser] = (await owner.get(f"{base}/players", headers=PHONE_HEAD)).json()
        assert browser["player"] == PLAYER
        return bool(browser["can_start"])

    async def line(said: bool | None) -> None:
        async with get_sessionmaker()() as db:
            me = await _me()
            await now_playing.line_open(db, me, PLAYER, library_id, None, "browser", said)
            await db.commit()

    # (Unsaid, a player can: it's told, and answers if it couldn't.)
    assert await can_start()
    await line(False)
    assert not await can_start()
    # Each keep-alive leaves it as the line said; someone clicks, and the tab opens another.
    await line(None)
    assert not await can_start()
    await line(True)
    assert await can_start()
    # Its timelines say so too.
    await owner.post(
        f"{base}/timeline", json={**_timeline(queue), "can_start": False}, headers=HEAD
    )
    assert not await can_start()


@pytest.mark.db
async def test_commands_count_for_as_long_as_their_kind(app: FastAPI) -> None:
    from tests.own import signed_in

    await signed_in(app)
    me = await _me()
    async with get_sessionmaker()() as db:
        for kind in ("play", "queue", "stop"):
            await commands.send(db, me, PLAYER, kind)  # type: ignore[arg-type]
        await db.commit()
        now = utcnow()

        def kinds(rows: list[Any]) -> list[str]:
            return [r.command for r in rows]

        assert kinds(await commands.waiting(db, me, PLAYER, now)) == ["play", "queue", "stop"]
        later = now + dt.timedelta(seconds=11)
        assert kinds(await commands.waiting(db, me, PLAYER, later)) == ["queue", "stop"]
        later = now + dt.timedelta(seconds=31)
        assert kinds(await commands.waiting(db, me, PLAYER, later)) == ["stop"]
        later = now + dt.timedelta(seconds=121)
        assert await commands.waiting(db, me, PLAYER, later) == []


@pytest.mark.db
async def test_quick_presses_make_one_command(app: FastAPI) -> None:
    from tests.own import signed_in

    await signed_in(app)
    me = await _me()
    async with get_sessionmaker()() as db:
        await commands.send(db, me, PLAYER, "volume", args={"level": 0.2})
        await commands.send(db, me, PLAYER, "volume", args={"level": 0.5})
        await commands.send(db, me, PLAYER, "pause")
        await commands.send(db, me, PLAYER, "play")
        await commands.send(db, me, PLAYER, "next")
        await commands.send(db, me, PLAYER, "next")
        await db.commit()
        told = await commands.waiting(db, me, PLAYER)
        assert [(r.command, r.args.get("level")) for r in told] == [
            ("volume", 0.5),
            ("play", None),
            ("next", None),
            ("next", None),
        ]
        # A take-over's pause isn't something a play takes the place of.
        await commands.take_over(db, me, PHONE, PLAYER, PHONE_NAME)
        await commands.send(db, me, PLAYER, "play")
        await db.commit()
        told = await commands.waiting(db, me, PLAYER)
        assert [r.command for r in told][-2:] == ["pause", "play"]


@pytest.mark.db
async def test_the_one_that_asked_hears_the_answer(app: FastAPI) -> None:
    from tests.own import signed_in

    await signed_in(app)
    me = await _me()
    since = utcnow() - dt.timedelta(seconds=1)
    async with get_sessionmaker()() as db:
        await commands.send(db, me, PLAYER, "play", by=PHONE)
        second = await commands.send(db, me, PLAYER, "play", by=PHONE)
        await db.commit()
        assert await commands.done(db, me, PHONE, second.id) is None  # (not the phone's to do)
        await commands.done(db, me, PLAYER, second.id, failed="needs a click")
        await db.commit()
        [answer] = await commands.answered(db, me, PHONE, since)
        # (The first, which the second took the place of, isn't an answer.)
        assert (answer.id, answer.failed) == (second.id, "needs a click")


@pytest.mark.db
async def test_the_line_shows_the_others_and_says_as_they_change(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, base, queue = await _queue(app, plex, folder)
    await owner.post(
        f"{base}/timeline", json={**_timeline(queue), "volume": 0.7, "muted": False}, headers=HEAD
    )
    library_id = (await _row(PLAYER)).library_id
    assert library_id is not None
    monkeypatch.setattr(
        "humpback.api.routes.player_remote.get_connection",
        lambda *_: asyncio.sleep(0, SimpleNamespace(library_id=library_id)),
    )
    phone = SimpleNamespace(
        headers={"user-agent": "HumpbackiOS/0.5", "x-humpback-device": "Sam%E2%80%99s%20iPhone"}
    )
    async with get_sessionmaker()() as db:
        user = await db.scalar(select(User))
        assert user is not None
        answer = await player_line(library_id, db, user, phone, PHONE)  # type: ignore[arg-type]
    lines = answer.body_iterator
    try:
        assert await anext(lines) == "retry: 3000\n\n"
        # The browser, as it last said.
        browser = str(await anext(lines))
        assert browser.startswith("event: player\n")
        assert f'"player":"{PLAYER}"' in browser
        assert '"title":"Karma Police"' in browser
        assert '"volume":0.7' in browser
        assert '"there":false' in browser
        assert '"kind":"browser"' in browser

        # The phone's line is open: the browser can choose it, and tell it what to do.
        mine = await _row(PHONE)
        assert (mine.kind, mine.client, mine.line_seen_at is not None) == (
            "phone",
            PHONE_NAME,
            True,
        )
        [listed] = (await owner.get(f"{base}/players", headers=HEAD)).json()
        assert (listed["player"], listed["there"], listed["kind"]) == (PHONE, True, "phone")

        await asyncio.wait_for(commands.hub.listening.wait(), 10)
        told = await owner.post(
            f"{base}/players/{PHONE}/commands", json={"command": "next"}, headers=HEAD
        )
        assert told.status_code == 200, told.text
        command = str(await asyncio.wait_for(anext(lines), 5))
        assert "event: command\n" in command
        assert '"command":"next"' in command

        # The browser pauses: the phone hears.
        await owner.post(f"{base}/timeline", json=_timeline(queue, "paused"), headers=HEAD)
        changed = str(await asyncio.wait_for(anext(lines), 5))
        assert changed.startswith("event: player\n")
        assert '"state":"paused"' in changed
    finally:
        await lines.aclose()  # type: ignore[attr-defined]
        await commands.hub.stop()
    # Closed: the phone isn't open any more.
    assert (await _row(PHONE)).line_seen_at is None


@pytest.mark.db
async def test_a_line_is_seen_while_the_others_play(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each timeline wakes every line; one that plays says so more often than a line's
    keep-alive. The line is still seen, and still sends something, on time: else the player
    stops being one the others can choose."""
    owner, base, queue = await _queue(app, plex, folder)
    await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
    library_id = (await _row(PLAYER)).library_id
    assert library_id is not None
    monkeypatch.setattr(
        "humpback.api.routes.player_remote.get_connection",
        lambda *_: asyncio.sleep(0, SimpleNamespace(library_id=library_id)),
    )
    monkeypatch.setattr("humpback.api.routes.player_remote.STILL_HERE_S", 0.6)
    phone = SimpleNamespace(headers={"user-agent": "HumpbackiOS/0.5"})
    async with get_sessionmaker()() as db:
        user = await db.scalar(select(User))
        assert user is not None
        answer = await player_line(library_id, db, user, phone, PHONE)  # type: ignore[arg-type]
    lines = answer.body_iterator

    async def playing() -> None:
        # (The browser plays on, waking the line far more often than its keep-alive.)
        while True:
            await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
            await asyncio.sleep(0.05)

    heard: list[str] = []

    async def reading() -> None:
        async for line in lines:
            heard.append(str(line))

    reader = asyncio.create_task(reading())
    plays: asyncio.Task[None] | None = None
    try:
        # (Open: seen once, the browser said.)
        for _ in range(100):
            if len(heard) >= 2:
                break
            await asyncio.sleep(0.05)
        assert heard[0] == "retry: 3000\n\n" and heard[1].startswith("event: player\n")
        opened = (await _row(PHONE)).line_seen_at
        assert opened is not None
        await asyncio.wait_for(commands.hub.listening.wait(), 10)
        plays = asyncio.create_task(playing())
        # Within a few of its keep-alives: something sent, and seen again.
        for _ in range(60):
            await asyncio.sleep(0.05)
            if ": still here\n\n" in heard:
                break
        assert ": still here\n\n" in heard
        seen = (await _row(PHONE)).line_seen_at
        assert seen is not None and seen > opened
    finally:
        for task in (plays, reader):
            if task is not None:
                task.cancel()
        await asyncio.wait({t for t in (plays, reader) if t is not None}, timeout=5)
        await commands.hub.stop()


@pytest.mark.db
async def test_a_rating_comes_down_every_line(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rated on one player (or the iPhone, controlling another): each line says so, so the
    stars of the player that plays it follow, and the remote's of the one controlling it. An
    undo says the rating it went back to."""
    owner, base, queue = await _queue(app, plex, folder)
    await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
    library_id = (await _row(PLAYER)).library_id
    assert library_id is not None
    monkeypatch.setattr(
        "humpback.api.routes.player_remote.get_connection",
        lambda *_: asyncio.sleep(0, SimpleNamespace(library_id=library_id)),
    )
    phone = SimpleNamespace(headers={"user-agent": "HumpbackiOS/0.5"})
    async with get_sessionmaker()() as db:
        user = await db.scalar(select(User))
        assert user is not None
        answer = await player_line(library_id, db, user, phone, PHONE)  # type: ignore[arg-type]
    lines = answer.body_iterator
    heard: list[str] = []

    async def reading() -> None:
        async for line in lines:
            heard.append(str(line))

    async def said(what: str) -> list[str]:
        for _ in range(100):
            if found := [x for x in heard if x.startswith(what)]:
                return found
            await asyncio.sleep(0.05)
        return []

    reader = asyncio.create_task(reading())
    ratings = base.removesuffix("/player") + "/ratings"
    try:
        assert await said("event: player\n")
        await asyncio.wait_for(commands.hub.listening.wait(), 10)
        rating = {"item_key": queue["key"], "rating": 8}
        rated = await owner.post(ratings, json=rating, headers=HEAD)
        assert rated.status_code == 200, rated.text
        [first] = await said("event: rated\n")
        assert first == (
            f'event: rated\ndata: {{"item_key": {queue["key"]}, "user_rating": 8.0}}\n\n'
        )
        heard.clear()
        undone = await owner.post(f"{ratings}/undo", headers=HEAD)
        assert undone.status_code == 200, undone.text
        [back] = await said("event: rated\n")
        assert f'"item_key": {queue["key"]}, "user_rating": null' in back
    finally:
        reader.cancel()
        await asyncio.wait({reader}, timeout=5)
        await commands.hub.stop()
