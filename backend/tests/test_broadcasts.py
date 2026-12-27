"""Broadcasts (humpback.broadcasts): off until an admin allows them; whoever has the link hears
what the broadcaster's player plays, from where it is, only while their line's open and there's
room; they get the tracks around the one playing and nothing else; the broadcast moves with the
music, and once it's stopped the link does nothing."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from humpback import broadcasts, origins, sharing
from humpback.api.routes.broadcasts import broadcast_line
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Artist, Broadcast, BroadcastListener, NowPlaying, Track
from humpback.player import commands
from tests.fakes import CSRF, FakePlex, client_for
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import HEAD, PLAYER
from tests.test_player_commands import PHONE, PHONE_HEAD, _queue, _timeline

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    origins.forget()
    yield
    origins.forget()


class Line:
    """A listener's page, with its line open."""

    def __init__(self, token: str, back: str | None = None) -> None:
        self.token = token
        self.back = back
        self.heard: list[tuple[str, Any]] = []

    async def __aenter__(self) -> Line:
        async with get_sessionmaker()() as db:
            answer = await broadcast_line(self.token, db, get_settings(), self.back)
        self._body: AsyncIterator[Any] = answer.body_iterator  # type: ignore[assignment]
        self._reader = asyncio.create_task(self._read())
        return self

    async def _read(self) -> None:
        async for line in self._body:
            if str(line).startswith("event: "):
                kind, data = str(line).strip().split("\n", 1)
                self.heard.append(
                    (kind.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
                )

    async def hears(self, kind: str) -> Any:
        """The next event of this kind (those before it are dropped)."""
        for _ in range(100):
            for n, (k, data) in enumerate(self.heard):
                if k == kind:
                    del self.heard[: n + 1]
                    return data
            await asyncio.sleep(0.05)
        raise AssertionError(f"No {kind}: {self.heard}")

    async def __aexit__(self, *_: object) -> None:
        self._reader.cancel()
        await asyncio.wait({self._reader}, timeout=5)
        await self._body.aclose()  # type: ignore[attr-defined]


@pytest.fixture
async def _hub() -> AsyncIterator[None]:
    yield
    await commands.hub.stop()


async def _allow(owner: httpx.AsyncClient) -> None:
    origins.add("https://music.example.org")
    on = await owner.put("/api/admin/sharing", json={"broadcasts": True}, headers=CSRF)
    assert on.status_code == 200, on.text
    assert (on.json()["broadcasts"], on.json()["enabled"]) == (True, False)


async def _on_air(
    app: FastAPI, plex: FakePlex, root: Path, **body: Any
) -> tuple[httpx.AsyncClient, str, Any, str]:
    """The owner plays the first track of two and broadcasts it: the token."""
    owner, base, queue = await _queue(app, plex, root)
    await _allow(owner)
    await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
    url = base.removesuffix("/player") + "/broadcast"
    made = await owner.post(url, json=body, headers=HEAD)
    assert made.status_code == 201, made.text
    return owner, base, queue, made.json()["token"]


async def test_off_until_an_admin_allows_them(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, base, queue = await _queue(app, plex, folder)
    url = base.removesuffix("/player") + "/broadcast"
    await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
    assert (await owner.post(url, json={}, headers=HEAD)).status_code == 403
    # Only with an https address, as public links.
    no = await owner.put("/api/admin/sharing", json={"broadcasts": True}, headers=CSRF)
    assert no.status_code == 422
    await _allow(owner)
    assert (await owner.get(url)).json() is None
    unknown = await owner.post(url, json={"player": "nobody-0001"}, headers=HEAD)
    assert unknown.status_code == 404
    made = await owner.post(url, json={"most": 5, "lasts": "1"}, headers=HEAD)
    assert made.status_code == 201, made.text
    out = made.json()
    assert (out["player"], out["on_air"], out["listeners"], out["most"]) == (PLAYER, True, 0, 5)
    assert out["address"] == "https://music.example.org" and out["expires_at"]
    async with get_sessionmaker()() as db:
        row = await db.scalar(select(Broadcast))
        assert row is not None and out["token"] not in (row.token_hash, row.token_enc)
    # Turned off by the admin: every link stops.
    stranger = client_for(app)
    first = queue["items"][0]["item_id"]
    about = f"/api/broadcast/{out['token']}/tracks/{first}/about"
    assert (await stranger.get(about)).status_code == 200
    await owner.put("/api/admin/sharing", json={"broadcasts": False}, headers=CSRF)
    assert (await stranger.get(about)).status_code == 404
    assert (await stranger.get(f"/api/broadcast/{out['token']}/line")).status_code == 404


async def test_a_listener_hears_what_plays(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    owner, base, queue, token = await _on_air(app, plex, folder)
    first, second = (i["item_id"] for i in queue["items"])
    stranger = client_for(app)
    tracks = f"/api/broadcast/{token}/tracks"
    # Not without a line open.
    no = await stranger.get(f"{tracks}/{first}/stream", params={"listener": "made-up"})
    assert no.status_code == 403
    async with Line(token) as line:
        me = (await line.hears("hello"))["listener"]
        now = await line.hears("now")
        assert (now["state"], now["listeners"], now["next_id"]) == ("playing", 1, second)
        assert (now["track"]["id"], now["track"]["title"]) == (first, "Karma Police")
        assert now["track"]["playable"] is True
        assert 30000 <= now["position_ms"] < 40000
        assert [t["title"] for t in now["coming"]] == ["Paranoid Android"]
        # Nothing says which track in the library it is, or where its file is.
        assert "item_key" not in json.dumps(now) and "/music" not in json.dumps(now)

        got = await stranger.get(
            f"{tracks}/{first}/stream", params={"listener": me}, headers={"Range": "bytes=0-9"}
        )
        assert (got.status_code, len(got.content)) == (206, 10)
        assert (
            await stranger.get(f"{tracks}/{second}/stream", params={"listener": me})
        ).status_code == 200
        # (A track that isn't near, or another broadcast's listener: no.)
        assert (
            await stranger.get(f"{tracks}/999/stream", params={"listener": me})
        ).status_code == 404

        # Paused, then played from further on.
        await asyncio.wait_for(commands.hub.listening.wait(), 10)
        await owner.post(f"{base}/timeline", json=_timeline(queue, "paused"), headers=HEAD)
        assert (await line.hears("now"))["state"] == "paused"
        later = {**_timeline(queue), "time_ms": 120_000}
        await owner.post(f"{base}/timeline", json=later, headers=HEAD)
        assert (await line.hears("now"))["position_ms"] >= 120_000
        # A seek is said too, though nothing else changed; the place counting on isn't.
        await owner.post(f"{base}/timeline", json=later, headers=HEAD)
        sought = {**later, "time_ms": 10_000}
        await owner.post(f"{base}/timeline", json=sought, headers=HEAD)
        assert 10_000 <= (await line.hears("now"))["position_ms"] < 20_000

        # What's coming up, no longer shown: only which is next, to load it.
        url = base.removesuffix("/player") + "/broadcast"
        changed = await owner.patch(url, json={"show_queue": False}, headers=HEAD)
        assert changed.status_code == 200 and changed.json()["listeners"] == 1
        hidden = await line.hears("now")
        assert (hidden["coming"], hidden["next_id"]) == (None, second)

        # Stopped: over, and the link does nothing.
        assert (await owner.delete(url, headers=HEAD)).status_code == 204
        await line.hears("over")
    assert (
        await stranger.get(f"{tracks}/{first}/stream", params={"listener": me})
    ).status_code == 404
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(BroadcastListener)) is None


async def test_no_more_than_there_is_room_for(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    _hub: None,
) -> None:
    monkeypatch.setattr("humpback.api.routes.broadcasts.STILL_HERE_S", 0.2)
    _, _, _, token = await _on_air(app, plex, folder, most=1)
    async with Line(token) as one:
        await one.hears("hello")
        async with Line(token) as two:
            assert (await two.hears("full"))["most"] == 1
            assert not [k for k, _ in two.heard if k in ("hello", "now")]
            # The first one leaves: the second's let in.
            await one.__aexit__()
            await two.hears("hello")
            assert (await two.hears("now"))["listeners"] == 1


async def test_a_dropped_line_keeps_its_place(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    _hub: None,
) -> None:
    monkeypatch.setattr("humpback.api.routes.broadcasts.STILL_HERE_S", 0.2)
    _, _, _, token = await _on_air(app, plex, folder, most=1)
    async with Line(token) as one:
        me = (await one.hears("hello"))["listener"]
        async with Line(token) as waiting:
            await waiting.hears("full")
            # Back on a new line before the old one has gone: the same place, and the old line
            # going doesn't give it away.
            async with Line(token, back=me) as again:
                assert (await again.hears("hello"))["listener"] == me
                await one.__aexit__()
                assert (await again.hears("now"))["listeners"] == 1
                await asyncio.sleep(0.5)
                assert not [k for k, _ in waiting.heard if k == "hello"]
            await waiting.hears("hello")
    # Someone who never was: a place as anyone's.
    async with Line(token, back="made-up") as new:
        assert (await new.hears("hello"))["listener"] != "made-up"


async def test_a_line_closed_by_the_server_keeps_its_place(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    _hub: None,
) -> None:
    monkeypatch.setattr("humpback.api.routes.broadcasts.STILL_HERE_S", 0.1)
    monkeypatch.setattr("humpback.api.routes.broadcasts.LINE_FOR_S", 0.4)
    _, _, _, token = await _on_air(app, plex, folder, most=1)
    async with Line(token) as one:
        me = (await one.hears("hello"))["listener"]
        await asyncio.wait_for(one._reader, 10)
    async with Line(token) as other:
        await other.hears("full")
    async with Line(token, back=me) as again:
        assert (await again.hears("hello"))["listener"] == me


async def test_a_listener_can_only_take_so_much(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    _, _, queue, token = await _on_air(app, plex, folder)
    async with Line(token) as line:
        me = (await line.hears("hello"))["listener"]
        async with get_sessionmaker()() as db:
            await db.execute(update(BroadcastListener).values(sent=broadcasts.HEAD_START * 10))
            await db.commit()
        got = await client_for(app).get(
            f"/api/broadcast/{token}/tracks/{queue['items'][0]['item_id']}/stream",
            params={"listener": me},
        )
        assert got.status_code == 429


async def test_it_moves_with_the_music(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, base, queue, _ = await _on_air(app, plex, folder)
    url = base.removesuffix("/player") + "/broadcast"
    took = await owner.post(f"{base}/take-over", json={"player": PLAYER}, headers=PHONE_HEAD)
    assert took.status_code == 204
    await owner.post(f"{base}/timeline", json=_timeline(queue), headers=PHONE_HEAD)
    now = (await owner.get(url)).json()
    assert (now["player"], now["on_air"]) == (PHONE, True)
    # Or by choosing: back to the browser.
    back = await owner.patch(url, json={"player": PLAYER}, headers=HEAD)
    assert back.json()["player"] == PLAYER
    # Another broadcast takes the first one's place.
    again = await owner.post(url, json={}, headers=HEAD)
    assert again.status_code == 201
    async with get_sessionmaker()() as db:
        rows = list(await db.scalars(select(Broadcast)))
        assert len([r for r in rows if r.ended_at is None]) == 1 and len(rows) == 2


async def test_off_air_when_the_player_has_gone(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    owner, base, queue, token = await _on_air(app, plex, folder)
    async with get_sessionmaker()() as db:
        row = await db.get(NowPlaying, ((await db.scalar(select(Broadcast.user_id))), PLAYER))
        assert row is not None
        row.reported_at -= 2 * (broadcasts.SEEN_FOR)
        await db.commit()
    async with Line(token) as line:
        off = await line.hears("now")
        assert (off["state"], off["track"], off["coming"]) == ("off", None, None)
        await asyncio.wait_for(commands.hub.listening.wait(), 10)
        await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
        assert (await line.hears("now"))["state"] == "playing"


async def test_about_and_lyrics(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    _, _, queue, token = await _on_air(app, plex, folder)
    first, second = (i["item_id"] for i in queue["items"])
    async with get_sessionmaker()() as db:
        await db.execute(update(Artist).values(summary="A band from Oxfordshire."))
        await db.commit()
    stranger = client_for(app)
    tracks = f"/api/broadcast/{token}/tracks"
    about = await stranger.get(f"{tracks}/{first}/about")
    assert about.status_code == 200, about.text
    said = about.json()
    assert (said["artist"], said["album"]) == ("Radiohead", "OK Computer")
    assert said["artist_text"] == {
        "text": "A band from Oxfordshire.",
        "source": "",
        "url": None,
        "licence": None,
    }
    # Nothing of whose library it is.
    assert not {"plays", "user_rating", "your_listens", "item_key"} & set(said)
    assert (await stranger.get(f"{tracks}/{second}/about")).status_code == 200
    assert (await stranger.get(f"{tracks}/999/about")).status_code == 404
    lyrics = await stranger.get(f"{tracks}/{first}/lyrics")
    assert lyrics.status_code == 200 and lyrics.json()["look_up"] is False
    assert (await stranger.get(f"{tracks}/{first}/levels")).status_code == 200


async def test_a_paired_servers_tracks_are_not_sent_on(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    _, _, queue, token = await _on_air(app, plex, folder)
    first = queue["items"][0]["item_id"]
    async with get_sessionmaker()() as db:
        await db.execute(update(Track).where(Track.item_key == queue["key"]).values(part_key=None))
        await db.commit()
    async with Line(token) as line:
        me = (await line.hears("hello"))["listener"]
        now = await line.hears("now")
        assert (now["track"]["title"], now["track"]["playable"]) == ("Karma Police", False)
        got = await client_for(app).get(
            f"/api/broadcast/{token}/tracks/{first}/stream", params={"listener": me}
        )
        assert got.status_code == 404


async def test_old_ones_are_cleared_away(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, base, _, token = await _on_air(app, plex, folder)
    await owner.delete(base.removesuffix("/player") + "/broadcast", headers=HEAD)
    async with get_sessionmaker()() as db:
        assert await broadcasts.by_token(db, token) is None
        await broadcasts.clear_away(db)
        assert await db.scalar(select(Broadcast)) is not None  # (just ended)
        await db.execute(
            update(Broadcast).values(ended_at=Broadcast.ended_at - 2 * broadcasts.KEPT)
        )
        await broadcasts.clear_away(db)
        assert await db.scalar(select(Broadcast)) is None
        assert sharing.token_hash(token)
