"""Taking over from another player: it's told to pause at once, and to stop once the new one
plays (humpback.player.commands), on its open line or in its timeline's answer."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.api.routes.player_remote import player_line
from humpback.db import get_sessionmaker
from humpback.db.models import Library, User
from humpback.own_plays import device_name, player_of
from humpback.player import commands
from tests.fakes import CSRF, FakePlex
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import HEAD, PLAYER, _keys, _library

PHONE = "phone-0001"
PHONE_NAME = "Humpback on Sam\u2019s iPhone"
PHONE_HEAD = {
    **CSRF,
    "X-Humpback-Player": PHONE,
    "X-Humpback-Device": "Sam%E2%80%99s%20iPhone",
}


def test_an_app_on_a_named_device_goes_by_its_name() -> None:
    mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/130.0 HumpbackDesktop/0.9.0"
    assert player_of(mac) == "Humpback · macOS"
    assert player_of(mac, "Studio%20Mac") == "Humpback on Studio Mac"
    assert player_of("HumpbackiOS/0.4", "Sam%E2%80%99s%20iPhone") == PHONE_NAME
    assert player_of("HumpbackiOS/0.4", "  ") == "Humpback iOS v. 0.4"
    # (Kept short and plain: no control characters, one space at a time, 60 at most.)
    assert device_name("a%0Ab%20%20%20c") == "a b c"
    assert device_name("x" * 100) == "x" * 60
    assert device_name(None) is None


async def _queue(app: FastAPI, plex: FakePlex, root: Path) -> tuple[httpx.AsyncClient, str, Any]:
    owner, mine, sid = await _library(app, plex, root)
    keys = await _keys(sid)
    base = f"/api/libraries/{mine}/player"
    made = await owner.post(
        f"{base}/queues",
        json={"kind": "songs", "item_keys": [keys["Karma Police"], keys["Paranoid Android"]]},
        headers=HEAD,
    )
    assert made.status_code == 200, made.text
    queue = made.json()
    return owner, base, {**queue, "key": keys["Karma Police"]}


def _timeline(queue: Any, state: str = "playing") -> dict[str, Any]:
    first = queue["items"][0]
    return {
        "queue_id": queue["queue_id"],
        "item_id": first["item_id"],
        "item_key": queue["key"],
        "state": state,
        "time_ms": 30000,
        "duration_ms": 264000,
    }


@pytest.mark.db
async def test_taking_over_pauses_the_other_player_then_stops_it(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, base, queue = await _queue(app, plex, folder)
    # The browser plays; nothing to tell it.
    told = await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
    assert told.json()["commands"] == []

    # The phone carries on from it: the browser is told to pause...
    took = await owner.post(f"{base}/take-over", json={"player": PLAYER}, headers=PHONE_HEAD)
    assert took.status_code == 204, took.text
    [pause] = (await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)).json()[
        "commands"
    ]
    assert (pause["command"], pause["by"], pause["take_over"]) == (
        "pause",
        PHONE_NAME,
        True,
    )
    # ...and the phone isn't told anything.
    phone = (
        await owner.post(f"{base}/timeline", json=_timeline(queue, "buffering"), headers=PHONE_HEAD)
    ).json()
    assert phone["commands"] == []

    # Once done, it isn't told again.
    done = await owner.post(f"{base}/commands/{pause['id']}/done", headers=HEAD)
    assert done.status_code == 204
    paused = await owner.post(f"{base}/timeline", json=_timeline(queue, "paused"), headers=HEAD)
    assert paused.json()["commands"] == []

    # The phone plays: now the browser's told to stop, once.
    await owner.post(f"{base}/timeline", json=_timeline(queue), headers=PHONE_HEAD)
    await owner.post(f"{base}/timeline", json=_timeline(queue), headers=PHONE_HEAD)
    [stop] = (
        await owner.post(f"{base}/timeline", json=_timeline(queue, "paused"), headers=HEAD)
    ).json()["commands"]
    assert (stop["command"], stop["by"], stop["take_over"]) == (
        "stop",
        PHONE_NAME,
        False,
    )


@pytest.mark.db
async def test_a_player_cant_take_over_from_itself_or_do_anothers_command(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, base, _ = await _queue(app, plex, folder)
    itself = await owner.post(f"{base}/take-over", json={"player": PLAYER}, headers=HEAD)
    assert itself.status_code == 400
    await owner.post(f"{base}/take-over", json={"player": PLAYER}, headers=PHONE_HEAD)
    async with get_sessionmaker()() as db:
        me = await db.scalar(select(User.id))
        assert me is not None
        [pause] = await commands.waiting(db, me, PLAYER)
    # (Only the player told can say it's done.)
    theirs = await owner.post(f"{base}/commands/{pause.id}/done", headers=PHONE_HEAD)
    assert theirs.status_code == 404


@pytest.mark.db
async def test_an_open_line_hears_at_once(app: FastAPI) -> None:
    from tests.own import signed_in

    await signed_in(app)
    hub = commands.Hub()
    try:
        async with get_sessionmaker()() as db:
            me = await db.scalar(select(User.id))
            assert me is not None
        async with hub.line(me, PLAYER) as woken:
            await asyncio.wait_for(hub.listening.wait(), 10)
            woken.clear()
            async with get_sessionmaker()() as db:
                await commands.send(db, me, "someone-else", "pause")
                await db.commit()
            await asyncio.sleep(0.3)
            assert not woken.is_set()  # (not for another player)
            async with get_sessionmaker()() as db:
                await commands.send(db, me, PLAYER, "pause", by="phone-0001")
                await db.commit()
            await asyncio.wait_for(woken.wait(), 5)
    finally:
        await hub.stop()


@pytest.mark.db
async def test_the_line_says_what_the_player_hasnt_done_yet(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _queue(app, plex, folder)
    async with get_sessionmaker()() as db:
        user = await db.scalar(select(User))
        library_id = await db.scalar(select(Library.id).where(Library.kind == "own"))
        assert user is not None and library_id is not None
        await commands.send(
            db, user.id, PLAYER, "pause", by_client="Humpback on Studio Mac", take_over=True
        )
        await db.commit()
    monkeypatch.setattr(
        "humpback.api.routes.player_remote.get_connection",
        lambda *_: asyncio.sleep(0, SimpleNamespace(library_id=library_id)),
    )
    browser = SimpleNamespace(headers={"user-agent": "Mozilla/5.0 (Macintosh) Firefox/133.0"})
    async with get_sessionmaker()() as db:
        answer = await player_line(library_id, db, user, browser, PLAYER)  # type: ignore[arg-type]
    lines = answer.body_iterator
    assert await anext(lines) == "retry: 3000\n\n"
    event = await anext(lines)
    assert str(event).startswith("id: ")
    assert '"command":"pause"' in str(event)
    assert '"by":"Humpback on Studio Mac"' in str(event)
    await lines.aclose()  # type: ignore[attr-defined]
    await commands.hub.stop()
