"""Broadcasts (humpback.broadcasts): off until an admin allows them; whoever has the link hears
what the broadcaster's player plays, from where it is, only while their line's open and there's
room; they get the tracks around the one playing and nothing else; the broadcast moves with the
music, and once it's stopped the link does nothing. When they may, listeners ask for tracks and
vote: only the broadcaster, or the votes when that's on, put one in the queue."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, Response
from sqlalchemy import select, update

from humpback import broadcasts, origins, sharing
from humpback.api.routes.broadcasts import SAVE_EVERY, _counted, broadcast_line
from humpback.artist_flags import FLAGS
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import (
    Artist,
    Broadcast,
    BroadcastListener,
    BroadcastRequest,
    NowPlaying,
    OwnPlaylist,
    OwnQueue,
    Track,
)
from humpback.db.models.base import utcnow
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

    def __init__(self, token: str, back: str | None = None, visitor: str | None = None) -> None:
        self.token = token
        self.back = back
        self.visitor = visitor
        self.heard: list[tuple[str, Any]] = []

    async def __aenter__(self) -> Line:
        async with get_sessionmaker()() as db:
            answer = await broadcast_line(self.token, db, get_settings(), self.back, self.visitor)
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

    async def until(self, true: Callable[[Any], bool]) -> Any:
        """The first `now` of which this is true."""
        while True:
            if true(now := await self.hears("now")):
                return now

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


async def test_listeners_hear_how_the_next_track_will_start(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    owner, base, queue, token = await _on_air(app, plex, folder)
    first, second = (i["item_id"] for i in queue["items"])
    plan = {"item_id": second, "at_ms": 252_000, "from_ms": 0, "out_after_ms": 2000}
    plan |= {"out_ms": 10_000, "in_after_ms": 0, "in_ms": 0}
    async with Line(token) as line:
        now = await line.hears("now")
        assert (now["handover"], now["skipped"]) == (None, None)
        await asyncio.wait_for(commands.hub.listening.wait(), 10)
        # Said once it's known, with the track playing on as it was.
        skipped = {"out_ms": 3000, "in_ms": 1500}
        body = {**_timeline(queue), "handover": plan, "skipped": skipped}
        assert (await owner.post(f"{base}/timeline", json=body, headers=HEAD)).status_code == 200
        now = await line.hears("now")
        assert (now["track"]["id"], now["handover"], now["skipped"]) == (first, plan, skipped)
        # One for a track that isn't next any more isn't passed on.
        body["handover"] = {**plan, "item_id": 999}
        await owner.post(f"{base}/timeline", json=body, headers=HEAD)
        now = await line.hears("now")
        assert (now["handover"], now["skipped"]) == (None, skipped)
        # Not said again: forgotten.
        await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)
        assert (await line.hears("now"))["skipped"] is None
    odd = {**_timeline(queue), "handover": {**plan, "out_ms": 10**9}}
    assert (await owner.post(f"{base}/timeline", json=odd, headers=HEAD)).status_code == 422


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


async def test_a_line_that_closes_while_its_seen_gives_its_place_back(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    _hub: None,
) -> None:
    monkeypatch.setattr("humpback.api.routes.broadcasts.STILL_HERE_S", 0.1)
    _, _, _, token = await _on_air(app, plex, folder, most=1)
    real, saved = broadcasts.still_here, asyncio.Event()

    async def slow(db: Any, *args: Any) -> bool:
        there = await real(db, *args)
        await db.commit()
        saved.set()
        await asyncio.sleep(30)  # (Saved, but the line hasn't heard so yet.)
        return there

    monkeypatch.setattr(broadcasts, "still_here", slow)
    async with Line(token) as line:
        await line.hears("hello")
        await asyncio.wait_for(saved.wait(), 10)
    async with get_sessionmaker()() as db:
        assert (await db.scalars(select(BroadcastListener))).all() == []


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


async def test_what_is_sent_is_counted_as_its_sent(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Many can be asked for at once, so each stops when the listener, or the address they're at,
    has had enough."""
    _, _, queue, token = await _on_air(app, plex, folder, most=1)

    async def body() -> AsyncIterator[bytes]:
        for _ in range(10):
            yield b"x" * SAVE_EVERY

    async def taken(me: str, room: int) -> int:
        left = iter([True] * room)
        sent = _counted(cast_id, me, body(), lambda: next(left, False))
        return sum([len(chunk) async for chunk in sent]) // SAVE_EVERY

    async with Line(token) as line:
        me = (await line.hears("hello"))["listener"]
        async with get_sessionmaker()() as db:
            cast_id = await db.scalar(select(Broadcast.id))
        assert cast_id is not None
        assert await taken(me, 100) == 10
        assert await taken(me, 3) == 3
        monkeypatch.setattr(broadcasts, "HEAD_START", 15 * SAVE_EVERY)
        monkeypatch.setattr(broadcasts, "A_SECOND", 0)
        assert await taken(me, 100) == 0  # (they've had more than that)
        # A line that's closed: what it had begun is sent to the end.
        assert await taken("somebody-else", 100) == 10
        # The address has a limit of its own, whoever they say they are.
        monkeypatch.setattr(broadcasts, "HEAD_START", 10**12)
        url = f"/api/broadcast/{token}/tracks/{queue['items'][0]['item_id']}/stream"
        monkeypatch.setattr("humpback.api.routes.broadcasts.EACH_TAKES", 1)
        got = [await client_for(app).get(url, params={"listener": me}) for _ in range(5)]
        assert [r.status_code for r in got] == [200, 200, 200, 200, 429]


async def test_nonsense_is_refused(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    """What the database can't take is the asker's mistake, not the server's."""
    _, _, queue, token = await _on_air(app, plex, folder, can="request")
    url = f"/api/broadcast/{token}"
    stranger = client_for(app)
    first, huge, nul = queue["items"][0]["item_id"], 2**70, "a\x00b"
    async with Line(token) as line:
        me = (await line.hears("hello"))["listener"]
        for path, params in (
            ("/search", {"listener": me, "q": nul}),
            ("/search", {"listener": nul, "q": "a"}),
            (f"/tracks/{first}/stream", {"listener": nul}),
            ("/line", {"back": nul}),
            (f"/found/{huge}/cover", {}),
        ):
            got = await stranger.get(url + path, params=params)
            assert got.status_code == 422, path
        for body in ({"listener": me, "key": huge}, {"listener": nul, "key": 1}):
            asked = await stranger.post(f"{url}/requests", json=body, headers=CSRF)
            assert asked.status_code == 422
        for request, who in ((huge, me), (1, nul)):
            voted = await stranger.put(
                f"{url}/requests/{request}/vote", json={"listener": who, "on": True}, headers=CSRF
            )
            assert voted.status_code == 422


async def test_covers_only_while_requests_are_taken(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, base, queue, token = await _on_air(app, plex, folder, can="request")
    url = base.removesuffix("/player") + "/broadcast"

    async def picture(*_: Any) -> Response:
        return Response(b"jpeg", media_type="image/jpeg")

    monkeypatch.setattr("humpback.api.routes.broadcasts._photo", picture)
    key = next(iter((await _others(queue)).values()))
    cover = f"/api/broadcast/{token}/found/{key}/cover"
    stranger = client_for(app)
    assert (await stranger.get(cover)).status_code == 200
    await owner.patch(url, json={"requests_open": False}, headers=HEAD)
    assert (await stranger.get(cover)).status_code == 404


async def test_a_line_to_another_process_keeps_the_place(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    """The old line may only be noticed gone after the new one's open."""
    _, _, _, token = await _on_air(app, plex, folder)
    async with Line(token) as line:
        me = (await line.hears("hello"))["listener"]
        async with get_sessionmaker()() as db:
            cast_id = await db.scalar(select(Broadcast.id))
            assert cast_id is not None
            touched = utcnow()
            assert await broadcasts.still_here(db, me)  # (by the new line)
            await broadcasts.gone(db, me, touched)
            assert await broadcasts.may_take(db, cast_id, me) is True
            await broadcasts.gone(db, me, utcnow())
            assert await broadcasts.may_take(db, cast_id, me) is None
            assert not await broadcasts.still_here(db, me)


async def test_the_quality_is_the_broadcasters_under_the_admins(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    owner, base, queue, token = await _on_air(app, plex, folder)
    url = base.removesuffix("/player") + "/broadcast"
    stream = f"/api/broadcast/{token}/tracks/{queue['items'][0]['item_id']}/stream"
    async with get_sessionmaker()() as db:  # (as big as a lossless file)
        await db.execute(update(Track).values(file_size=30_000_000, duration_ms=240_000))
        await db.commit()
    async with Line(token) as line:
        me = (await line.hears("hello"))["listener"]
        assert (await line.hears("now"))["quality"] == "original"
        await asyncio.wait_for(commands.hub.listening.wait(), 10)

        async def sent(quality: str) -> httpx.Response:
            return await client_for(app).get(stream, params={"listener": me, "quality": quality})

        assert (await sent("original")).headers["content-type"] == "audio/flac"
        lower = await owner.patch(url, json={"quality": "128"}, headers=HEAD)
        assert lower.json()["quality"] == "128"
        await line.until(lambda n: n["quality"] == "128")
        # The rest of a track isn't sent in another quality than its start.
        assert (await sent("original")).status_code == 409
        assert (await sent("128")).headers["content-type"] == "audio/mp4"
        # Never above the admin's.
        await owner.put(
            "/api/admin/sharing", json={"broadcasts": True, "quality": "96"}, headers=CSRF
        )
        assert (await owner.get(url)).json()["quality"] == "96"
        assert (await sent("128")).status_code == 409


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
        await db.execute(
            update(Artist).values(summary="A band from Oxfordshire.", mbid=next(iter(FLAGS)))
        )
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
    assert said["flag"] == "hif"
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


# --- requests and votes ---


async def _titles(owner: httpx.AsyncClient, base: str, queue: Any) -> list[str]:
    got = await owner.get(f"{base}/queues/{queue['queue_id']}", headers=HEAD)
    return [i["title"] for i in got.json()["items"]]


async def _others(queue: Any) -> dict[str, int]:
    """The library's tracks that aren't in the queue, by title."""
    async with get_sessionmaker()() as db:
        rows = await db.execute(select(Track.title, Track.item_key).order_by(Track.item_key))
    there = {i["title"] for i in queue["items"]}
    return {title: key for title, key in rows if title not in there}


async def test_listeners_ask_and_vote_and_the_broadcaster_adds(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    owner, base, queue, token = await _on_air(app, plex, folder, can="request")
    url = base.removesuffix("/player") + "/broadcast"
    others = await _others(queue)
    title, key = next(iter(others.items()))
    stranger = client_for(app)
    live = f"/api/broadcast/{token}"

    async def ask(who: str, key: int, name: str | None = None) -> httpx.Response:
        body = {"listener": who, "key": key, "name": name}
        return await stranger.post(f"{live}/requests", json=body, headers=CSRF)

    # Only with a line open.
    assert (await ask("made-up", key)).status_code == 403
    no = await stranger.get(f"{live}/search", params={"listener": "made-up", "q": title})
    assert no.status_code == 403
    async with (
        Line(token, visitor="a" * 20) as sam,
        Line(token, visitor="b" * 20) as alex,
    ):
        one = (await sam.hears("hello"))["listener"]
        two = (await alex.hears("hello"))["listener"]
        now = await sam.hears("now")
        assert (now["can"], now["requests_open"], now["requests"]) == ("request", True, [])
        await asyncio.wait_for(commands.hub.listening.wait(), 10)

        found = await stranger.get(f"{live}/search", params={"listener": one, "q": title})
        assert found.status_code == 200, found.text
        assert (found.json()[0]["title"], found.json()[0]["on"]) == (title, None)
        # What it can say of a track, and no more.
        assert set(found.json()[0]) == {"key", "title", "artist", "album", "duration_ms", "on"}
        playing = await stranger.get(
            f"{live}/search", params={"listener": one, "q": "karma police"}
        )
        assert [f["on"] for f in playing.json()] == ["playing"]
        assert (await ask(one, queue["key"])).status_code == 409  # (it's on already)
        assert (await ask(one, 999_999)).status_code == 409

        assert (await ask(one, key, "  Sam\n ")).status_code == 204
        [asked] = (await alex.until(lambda n: n["requests"]))["requests"]
        assert (asked["title"], asked["by"], asked["votes"], asked["voted"]) == (
            title,
            "Sam",
            1,
            False,
        )
        [mine] = (await sam.until(lambda n: n["requests"]))["requests"]
        assert mine["voted"] is True
        cover = await stranger.get(f"{live}/found/{key}/cover")
        assert cover.status_code in (200, 404)

        # Asked for again, it's a vote; and a vote counts once.
        assert (await ask(two, key, "Alex")).status_code == 204
        vote = f"{live}/requests/{asked['id']}/vote"
        for _ in range(2):
            got = await stranger.put(vote, json={"listener": two, "on": True}, headers=CSRF)
            assert got.status_code == 204
        [waiting] = (await owner.get(url)).json()["requests"]
        assert (waiting["votes"], waiting["by"], waiting["item_key"]) == (2, "Sam", key)
        await stranger.put(vote, json={"listener": two, "on": False}, headers=CSRF)
        assert (await owner.get(url)).json()["requests"][0]["votes"] == 1
        # Nothing's in the queue until the broadcaster says so.
        assert title not in await _titles(owner, base, queue)

        out = await owner.post(f"{url}/requests/{asked['id']}/add", headers=HEAD)
        assert out.status_code == 200 and out.json()["requests"] == []
        assert (await _titles(owner, base, queue))[-1] == title
        coming = (await sam.until(lambda n: n["coming"][-1]["requested"]))["coming"]
        assert coming[-1]["title"] == title
        # The player's told that its queue changed.
        told = (await owner.post(f"{base}/timeline", json=_timeline(queue), headers=HEAD)).json()
        assert "queue" in [c["command"] for c in told["commands"]]
        read = await owner.get(f"{base}/queues/{queue['queue_id']}", headers=HEAD)
        last = read.json()["items"][-1]
        assert (last["requested"], last["added_by"]) == (True, "you")


async def test_requests_closed_blocked_and_turned_off(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    owner, base, queue, token = await _on_air(app, plex, folder)
    url = base.removesuffix("/player") + "/broadcast"
    keys = list((await _others(queue)).values())
    stranger = client_for(app)
    asks = f"/api/broadcast/{token}/requests"
    async with Line(token, visitor="a" * 20) as sam:
        me = (await sam.hears("hello"))["listener"]
        body = {"listener": me, "key": keys[0]}
        # Only to listen to, unless the broadcaster says otherwise.
        assert (await stranger.post(asks, json=body, headers=CSRF)).status_code == 404
        await owner.patch(url, json={"can": "request", "requests_open": False}, headers=HEAD)
        shut = await stranger.post(asks, json=body, headers=CSRF)
        assert (shut.status_code, shut.json()["detail"]) == (409, broadcasts.CLOSED)
        await owner.patch(url, json={"requests_open": True}, headers=HEAD)
        assert (await stranger.post(asks, json=body, headers=CSRF)).status_code == 204
        [asked] = (await owner.get(url)).json()["requests"]
        # Taken away, and asked for again.
        gone = await owner.delete(f"{url}/requests/{asked['id']}", headers=HEAD)
        assert gone.json()["requests"] == []
        assert (await stranger.post(asks, json=body, headers=CSRF)).status_code == 204
        [asked] = (await owner.get(url)).json()["requests"]
        out = await owner.post(f"{url}/requests/{asked['id']}/block", headers=HEAD)
        assert out.json()["requests"] == []
        assert (await stranger.post(asks, json=body, headers=CSRF)).status_code == 409
        looked = await stranger.get(
            f"/api/broadcast/{token}/search", params={"listener": me, "q": "a"}
        )
        assert looked.json() == []
    # Back on the same browser: still not. On another: as anyone.
    async with Line(token, visitor="a" * 20) as again, Line(token, visitor="b" * 20) as alex:
        await again.hears("hello")
        assert (await again.hears("now"))["requests_open"] is False
        await alex.hears("hello")
        assert (await alex.hears("now"))["requests_open"] is True


async def test_only_so_many_requests_each(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    _hub: None,
) -> None:
    monkeypatch.setattr(broadcasts, "EACH_WAITING", 1)
    _, _, queue, token = await _on_air(app, plex, folder, can="request")
    first, second = list((await _others(queue)).values())[:2]
    stranger = client_for(app)
    asks = f"/api/broadcast/{token}/requests"
    async with Line(token, visitor="a" * 20) as sam:
        me = (await sam.hears("hello"))["listener"]
        assert (
            await stranger.post(asks, json={"listener": me, "key": first}, headers=CSRF)
        ).status_code == 204
        more = await stranger.post(asks, json={"listener": me, "key": second}, headers=CSRF)
        assert more.status_code == 409


async def test_only_from_the_playlist(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    owner, base, queue, token = await _on_air(app, plex, folder, can="request")
    url = base.removesuffix("/player") + "/broadcast"
    (inside, key), (outside, other) = list((await _others(queue)).items())[:2]
    async with get_sessionmaker()() as db:
        track = await db.scalar(select(Track).where(Track.item_key == key))
        user = await db.scalar(select(Broadcast.user_id))
        assert track is not None and user is not None
        db.add(
            OwnPlaylist(
                id=77_777,
                library_id=track.library_id,
                user_id=user,
                title="Late night",
                track_keys=[key],
            )
        )
        await db.commit()
    assert (await owner.patch(url, json={"from_playlist": 88_888}, headers=HEAD)).status_code == 404
    set_to = await owner.patch(url, json={"from_playlist": 77_777}, headers=HEAD)
    assert set_to.json()["from_playlist"] == 77_777
    stranger = client_for(app)
    live = f"/api/broadcast/{token}"
    async with Line(token) as line:
        me = (await line.hears("hello"))["listener"]
        assert (await line.hears("now"))["look_in"] == "Late night"

        async def finds(q: str) -> list[str]:
            got = await stranger.get(f"{live}/search", params={"listener": me, "q": q})
            return [f["title"] for f in got.json()]

        assert await finds(inside) == [inside]
        assert await finds(outside) == []
        no = await stranger.post(
            f"{live}/requests", json={"listener": me, "key": other}, headers=CSRF
        )
        assert no.status_code == 409
        assert (await stranger.get(f"{live}/found/{other}/cover")).status_code == 404
        # The playlist gone: nothing to ask for, not everything.
        async with get_sessionmaker()() as db:
            await db.delete(await db.get(OwnPlaylist, 77_777))
            await db.commit()
        assert await finds(inside) == []
        whole = await owner.patch(url, json={"from_playlist": 0}, headers=HEAD)
        assert whole.json()["from_playlist"] is None
        assert outside in await finds(outside)


async def test_the_top_request_goes_in_by_itself(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    _hub: None,
) -> None:
    owner, base, queue, token = await _on_air(app, plex, folder, can="request")
    url = base.removesuffix("/player") + "/broadcast"
    (_, key), (liked, better) = list((await _others(queue)).items())[:2]
    stranger = client_for(app)
    live = f"/api/broadcast/{token}"
    async with Line(token, visitor="a" * 20) as sam, Line(token, visitor="b" * 20) as alex:
        one = (await sam.hears("hello"))["listener"]
        two = (await alex.hears("hello"))["listener"]
        for who, what in ((one, key), (one, better), (two, better)):
            got = await stranger.post(
                f"{live}/requests", json={"listener": who, "key": what}, headers=CSRF
            )
            assert got.status_code == 204
        assert len((await owner.get(url)).json()["requests"]) == 2
        # One's lined up: there's room for one more, the one with the most votes.
        on = await owner.patch(url, json={"auto_add": True}, headers=HEAD)
        assert [r["item_key"] for r in on.json()["requests"]] == [key]
        assert (await _titles(owner, base, queue))[-1] == liked
        # On to the next track: room for the other, and the player hears in the answer.
        second = queue["items"][1]
        body = {**_timeline(queue), "item_id": second["item_id"], "item_key": second["item_key"]}
        before = (await owner.get(f"{base}/queues/{queue['queue_id']}", headers=HEAD)).json()
        told = await owner.post(f"{base}/timeline", json=body, headers=HEAD)
        assert told.json()["queue_version"] > before["version"]
        assert (await owner.get(url)).json()["requests"] == []
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(BroadcastRequest)) is None


async def test_listeners_add_tracks_themselves(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    _hub: None,
) -> None:
    monkeypatch.setattr(broadcasts, "EACH_ADDED", 1)
    owner, base, queue, token = await _on_air(app, plex, folder, can="add")
    url = base.removesuffix("/player") + "/broadcast"
    (title, key), (other, another) = list((await _others(queue)).items())[:2]
    stranger = client_for(app)
    live = f"/api/broadcast/{token}"

    async def add(who: str, key: int, name: str | None = None) -> httpx.Response:
        body = {"listener": who, "key": key, "name": name}
        return await stranger.post(f"{live}/requests", json=body, headers=CSRF)

    before = await _titles(owner, base, queue)
    assert (await add("made-up", key)).status_code == 403
    async with (
        Line(token, visitor="a" * 20) as sam,
        Line(token, visitor="b" * 20) as alex,
    ):
        one = (await sam.hears("hello"))["listener"]
        two = (await alex.hears("hello"))["listener"]
        now = await sam.hears("now")
        assert (now["can"], now["requests_open"], now["requests"]) == ("add", True, [])
        await asyncio.wait_for(commands.hub.listening.wait(), 10)
        assert (await add(one, queue["key"])).status_code == 409  # (it's playing)
        assert (await add(one, 999_999)).status_code == 409
        assert (await stranger.get(f"{live}/found/{key}/cover")).status_code in (200, 404)

        # In the queue at once, and everyone hears who by.
        assert (await add(one, key, " Sam ")).status_code == 204
        now = await alex.until(lambda n: len(n["coming"]) == 2)
        added = now["coming"][-1]
        assert (added["title"], added["requested"], added["by"]) == (title, True, "Sam")
        assert await _titles(owner, base, queue) == [*before, title]
        mine = (await owner.get(url)).json()
        [shown] = mine["added"]
        assert (mine["can"], mine["requests"]) == ("add", [])
        assert (shown["title"], shown["by"], shown["item_key"]) == (title, "Sam", key)

        # Once each, and only so many each.
        assert (await add(two, key)).json()["detail"] == "That one's already coming up."
        assert "three tracks" in (await add(one, another)).json()["detail"]
        assert (await add(two, another)).status_code == 204
        assert await _titles(owner, base, queue) == [*before, title, other]

        # Taken out again by the broadcaster: only what listeners added.
        own = queue["items"][1]["item_id"]
        assert len((await owner.delete(f"{url}/added/{own}", headers=HEAD)).json()["added"]) == 2
        assert await _titles(owner, base, queue) == [*before, title, other]
        left = await owner.delete(f"{url}/added/{shown['item_id']}", headers=HEAD)
        assert [a["title"] for a in left.json()["added"]] == [other]
        assert await _titles(owner, base, queue) == [*before, other]

        # Closed for a while, and blocked: theirs go, and no more is taken.
        await owner.patch(url, json={"requests_open": False}, headers=HEAD)
        assert (await add(one, key)).status_code == 409
        await owner.patch(url, json={"requests_open": True}, headers=HEAD)
        [theirs] = left.json()["added"]
        gone = await owner.post(f"{url}/added/{theirs['item_id']}/block", headers=HEAD)
        assert gone.json()["added"] == []
        assert await _titles(owner, base, queue) == before
        assert (await add(two, another)).status_code == 409
        assert (await alex.until(lambda n: not n["requests_open"]))["can"] == "add"
        assert (await add(one, another)).status_code == 204

        # There's nothing to vote for, and only to listen, nothing to add.
        vote = {"listener": one, "on": True}
        no = await stranger.put(f"{live}/requests/1/vote", json=vote, headers=CSRF)
        assert no.status_code == 409
        await owner.patch(url, json={"can": "listen"}, headers=HEAD)
        assert (await add(one, key)).status_code == 404


def test_with_a_radio_on_requests_go_before_its_own() -> None:
    queue = OwnQueue(
        items=[[1, 10], [2, 20], [3, 30], [4, 40]],
        marks={"1": "station", "2": "station", "3": "station", "4": "station"},
        station={"name": "A radio"},
    )
    # After the next one, on its way already; then after the last one somebody chose.
    assert broadcasts._goes_after(queue, 1) == 2
    queue.items = [[1, 10], [2, 20], [5, 50], [3, 30], [4, 40]]
    queue.marks = {**queue.marks, "5": "request"}
    assert broadcasts._goes_after(queue, 1) == 5
    assert broadcasts._lined_up(queue, 1) == [5]
    # Without a radio, at the end.
    queue.station = None
    assert broadcasts._goes_after(queue, 1) is None
