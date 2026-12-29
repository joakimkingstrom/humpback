"""The DJs on a play queue, kept on the server (humpback.player.queue_djs): a station kept ten
ahead as its tracks start, its dials turned, the DJ on anything playing along, and MOAR!. What
they pick is tested with the DJs themselves (test_radio, test_guest_dj, test_moar): here
they pick what they're told to."""

from __future__ import annotations

from itertools import cycle
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from humpback.api.schemas import RadioSong
from humpback.player import guest_dj, moar, radio
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library

pytestmark = pytest.mark.db

HEAD = {**CSRF, "X-Humpback-Player": "player-0001"}
# The fake library's tracks: 300-303 Radiohead, 304 Portishead, 305 Secret Band.
TRACKS = [300, 301, 302, 303, 304, 305]


def _song(key: int, bridge: bool = False) -> RadioSong:
    return RadioSong(item_key=key, title=str(key), artist=None, bridge=bridge)


@pytest.fixture
def picks(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The station picks the library's tracks in turn (the second of each lot its bridge);
    the DJ on anything puts in what `dj` says after each track (a list, or "close")."""
    turn = cycle(TRACKS)
    told: dict[str, Any] = {"station": [], "dj": {}, "asked": [], "moar": cycle([302, 303])}

    async def next_songs(*args: Any, **kwargs: Any) -> list[RadioSong]:
        spec, history, count = args[4], args[5], args[6]
        told["station"].append((spec, list(history), count))
        return [_song(next(turn), bridge=n == 1) for n in range(count)]

    async def guest_songs(*args: Any, **kwargs: Any) -> guest_dj.DjAnswer:
        dj, after, next_key = args[4], args[5], args[6]
        told["asked"].append((dj, after, next_key))
        said = told["dj"].get(after, [])
        if said == "close":
            return guest_dj.DjAnswer(close=True)
        return guest_dj.DjAnswer([_song(k) for k in said])

    async def pick(*args: Any, **kwargs: Any) -> moar.Pick:
        return moar.Pick(item_key=next(told["moar"]), title="More", artist="Radiohead")

    monkeypatch.setattr(radio, "next_songs", next_songs)
    monkeypatch.setattr(guest_dj, "guest_songs", guest_songs)
    monkeypatch.setattr(moar, "pick", pick)
    return told


async def _started(owner: httpx.AsyncClient, base: str, queue: dict[str, Any], at: int) -> int:
    """The player says the item at `at` started: the queue's version after."""
    item = queue["items"][at]
    told = await owner.post(
        f"{base}/timeline",
        json={
            "queue_id": queue["queue_id"],
            "item_id": item["item_id"],
            "item_key": item["item_key"],
            "queue_version": queue["version"],
            "state": "playing",
            "time_ms": 0,
            "duration_ms": 200_000,
        },
        headers=HEAD,
    )
    assert told.status_code == 200, told.text
    version: int = told.json()["queue_version"]
    return version


async def _queue(owner: httpx.AsyncClient, base: str, queue_id: int) -> dict[str, Any]:
    got = await owner.get(f"{base}/queues/{queue_id}", headers=HEAD)
    assert got.status_code == 200, got.text
    queue: dict[str, Any] = got.json()
    return queue


def _by(queue: dict[str, Any]) -> list[str]:
    return [i["added_by"] for i in queue["items"]]


async def test_a_station_plays_on_from_the_server(
    app: FastAPI,
    plex: FakePlex,
    picks: dict[str, Any],
) -> None:
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/player"
    station = {"id": None, "name": "Night drive", "spec": {"dj": "bridge"}}

    # It starts with one track, so it plays sooner.
    made = await owner.post(
        f"{base}/queues", json={"kind": "station", "station": station}, headers=HEAD
    )
    assert made.status_code == 200, made.text
    queue = made.json()
    assert [i["item_key"] for i in queue["items"]] == [300]
    assert _by(queue) == ["station"]
    assert queue["station"]["name"] == "Night drive" and queue["dj"] is None
    assert picks["station"][-1][1:] == ([], 1)

    # As it starts, the station puts ten more in (its bridge's are the DJ's).
    version = await _started(owner, base, queue, 0)
    assert version > queue["version"]
    queue = await _queue(owner, base, queue["queue_id"])
    assert len(queue["items"]) == 11 and queue["version"] == version
    assert _by(queue)[:3] == ["station", "station", "dj"]
    # It went on from what it had played, the last the track to go on from.
    assert picks["station"][-1][1:] == ([300], 10)
    # Said again (every 15 seconds): nothing more.
    assert await _started(owner, base, queue, 0) == version
    assert len(picks["station"]) == 2

    # Its dials turned: what it picked after the next one goes, and new ones come.
    keep = [i["item_id"] for i in queue["items"][:2]]
    tuned = await owner.post(
        f"{base}/queues/{queue['queue_id']}/station",
        json={"dials": {"energy": 2}},
        headers=HEAD,
    )
    assert tuned.status_code == 200, tuned.text
    queue = await _queue(owner, base, queue["queue_id"])
    assert [i["item_id"] for i in queue["items"][:2]] == keep
    assert len(queue["items"]) == 11
    assert all(i["item_id"] > max(keep) for i in queue["items"][2:])
    assert queue["station"]["spec"]["dials"]["energy"] == 2
    assert queue["station"]["spec"]["dj"] == "bridge"  # (only what was sent changed)
    assert picks["station"][-1][0].dials.energy == 2

    # MOAR!: right after the playing one, then after MOAR!'s own.
    first = await owner.post(f"{base}/queues/{queue['queue_id']}/moar", headers=HEAD)
    assert first.status_code == 200, first.text
    assert first.json()["added"]["item_key"] == 302
    second = await owner.post(f"{base}/queues/{queue['queue_id']}/moar", headers=HEAD)
    queue = second.json()["queue"]
    assert [i["item_key"] for i in queue["items"][1:3]] == [302, 303]
    assert _by(queue)[1:3] == ["moar", "moar"]

    # A queue no station plays can't be tuned.
    plain = await owner.post(
        f"{base}/queues", json={"kind": "songs", "item_keys": [300, 301]}, headers=HEAD
    )
    assert plain.json()["station"] is None
    assert (
        await owner.post(f"{base}/queues/{plain.json()['queue_id']}/station", json={}, headers=HEAD)
    ).status_code == 409


async def test_a_station_keeps_as_many_ahead_as_the_app_downloads(
    app: FastAPI,
    plex: FakePlex,
    picks: dict[str, Any],
) -> None:
    """Someone whose iPhone downloads twenty tracks in advance has twenty to download."""
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/player"
    station = {"id": None, "name": "Night drive", "spec": {}}
    for wifi, mobile, kept in ((20, 1, 20), (0, 20, 20), (5, 5, 10)):
        saved = await owner.put(
            "/api/auth/me/preferences",
            json={"player": {"tracks_ahead": wifi, "tracks_ahead_mobile": mobile}},
            headers=CSRF,
        )
        assert saved.status_code == 200, saved.text
        made = await owner.post(
            f"{base}/queues", json={"kind": "station", "station": station}, headers=HEAD
        )
        await _started(owner, base, made.json(), 0)
        queue = await _queue(owner, base, made.json()["queue_id"])
        assert queue["total"] == 1 + kept


async def test_a_new_dj_leaves_the_stations_tracks(
    app: FastAPI,
    plex: FakePlex,
    picks: dict[str, Any],
) -> None:
    """A radio's DJ changed: the last one's tracks go, and what the radio picked stays."""
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/player"
    station = {"id": None, "name": "Night drive", "spec": {"dj": "freeze"}}
    made = await owner.post(
        f"{base}/queues", json={"kind": "station", "station": station}, headers=HEAD
    )
    picks["dj"] = {300: [305]}
    await _started(owner, base, made.json(), 0)
    queue = await _queue(owner, base, made.json()["queue_id"])
    assert [i["item_key"] for i in queue["items"]][:2] == [300, 305]
    url = f"{base}/queues/{queue['queue_id']}/station"

    def stations(q: dict[str, Any]) -> list[int]:
        return [i["item_id"] for i in q["items"] if i["added_by"] == "station"]

    async def change(**turned: Any) -> dict[str, Any]:
        got = await owner.post(url, json=turned, headers=HEAD)
        assert got.status_code == 200, got.text
        return await _queue(owner, base, queue["queue_id"])

    kept, asked = stations(queue), len(picks["station"])
    picks["dj"] = {300: [304]}
    queue = await change(dj="twofer")
    assert stations(queue) == kept
    assert [i["item_key"] for i in queue["items"]][:2] == [300, 304]
    assert _by(queue).count("dj") == 1 and picks["asked"][-1][0] == "twofer"

    # None: just the radio's tracks (and one more at the end, to keep ten ahead).
    queue = await change(dj="none")
    assert stations(queue)[:-1] == kept and set(_by(queue)) == {"station"}
    assert picks["station"][-1][2] == 1
    kept, said, asked = stations(queue), len(picks["asked"]), len(picks["station"])

    # The bridge leads between the tracks picked before it, as each starts.
    queue = await change(dj="bridge")
    assert stations(queue) == kept and picks["asked"][-1][0] == "bridge"
    assert len(picks["asked"]) == said + 1
    after = picks["asked"][-1][1:]
    assert after == (300, queue["items"][2]["item_key"])
    assert len(picks["station"]) == asked  # (nothing picked again)
    await _started(owner, base, queue, 2)
    assert picks["asked"][-1][0] == "bridge" and len(picks["asked"]) == said + 2

    # The energy arc is in what's picked: new ones come, after the next one.
    queue = await _queue(owner, base, queue["queue_id"])
    before = stations(queue)[3:]
    queue = await change(dj="arc")
    assert len(picks["station"]) > asked
    assert stations(queue)[:2] == kept[:2] and not set(stations(queue)) & set(before)
    assert len(picks["asked"]) == said + 2


async def test_a_new_dj_is_a_new_version(
    app: FastAPI,
    plex: FakePlex,
    picks: dict[str, Any],
) -> None:
    # Every player playing the queue shows its DJ: a change of DJ is a new version (so a
    # player told by another reads the queue again), even when no track comes or goes.
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/player"
    made = await owner.post(
        f"{base}/queues", json={"kind": "songs", "item_keys": [300, 301]}, headers=HEAD
    )
    queue = made.json()
    await _started(owner, base, queue, 0)
    queue = await _queue(owner, base, queue["queue_id"])
    picks["dj"] = {300: "close"}
    url = f"{base}/queues/{queue['queue_id']}/dj"

    on = (await owner.put(url, json={"dj": "freeze"}, headers=HEAD)).json()
    assert on["dj"] == "freeze" and _by(on) == ["you", "you"]
    assert on["version"] > queue["version"]
    assert (await _queue(owner, base, queue["queue_id"]))["version"] == on["version"]

    off = (await owner.put(url, json={"dj": None}, headers=HEAD)).json()
    assert off["dj"] is None and _by(off) == ["you", "you"]
    assert off["version"] > on["version"]
    # The same again changes nothing.
    again = (await owner.put(url, json={"dj": None}, headers=HEAD)).json()
    assert again["version"] == off["version"]


async def test_a_dj_on_anything_follows_the_person(
    app: FastAPI,
    plex: FakePlex,
    picks: dict[str, Any],
) -> None:
    owner, sid = await owner_with_own_library(app)
    base = f"/api/libraries/{sid}/player"
    made = await owner.post(
        f"{base}/queues", json={"kind": "songs", "item_keys": [300, 301, 302]}, headers=HEAD
    )
    queue = made.json()
    assert queue["dj"] is None and _by(queue) == ["you"] * 3
    # Without a DJ, a track starting changes nothing.
    assert await _started(owner, base, queue, 0) == queue["version"]
    assert picks["asked"] == []

    # A DJ: it starts with the track playing, on the way to the next of yours.
    picks["dj"] = {300: [304], 301: "close", 302: [305]}
    put = await owner.put(
        f"{base}/queues/{queue['queue_id']}/dj", json={"dj": "freeze"}, headers=HEAD
    )
    assert put.status_code == 200, put.text
    queue = put.json()
    assert queue["dj"] == "freeze"
    assert [i["item_key"] for i in queue["items"]] == [300, 304, 301, 302]
    assert _by(queue) == ["you", "dj", "you", "you"]
    assert picks["asked"] == [("freeze", 300, 301)]
    # Kept for the person, on every device, as the DJ they chose last.
    me = (await owner.get("/api/auth/me")).json()["preferences"]["player"]
    assert me["guest_dj"] == "freeze"

    # The DJ's own track starting: nothing more from the DJ.
    await _started(owner, base, queue, 1)
    assert len(picks["asked"]) == 1
    # One of yours: the DJ has its say (here, that the two already sound close enough).
    version = await _started(owner, base, queue, 2)
    queue = await _queue(owner, base, queue["queue_id"])
    assert queue["version"] == version
    ids = [i["item_id"] for i in queue["items"]]
    assert queue["close"] == [{"after": ids[2], "next": ids[3]}]
    await _started(owner, base, queue, 3)
    queue = await _queue(owner, base, queue["queue_id"])
    assert [i["item_key"] for i in queue["items"]] == [300, 304, 301, 302, 305]

    # What the person plays next starts without a DJ, unless it asks for one.
    again = await owner.post(
        f"{base}/queues", json={"kind": "songs", "item_keys": [303, 300]}, headers=HEAD
    )
    assert again.json()["dj"] is None
    asked = await owner.post(
        f"{base}/queues",
        json={"kind": "songs", "item_keys": [303, 300], "dj": "freeze"},
        headers=HEAD,
    )
    assert asked.json()["dj"] == "freeze"

    # No DJ: the last one's tracks still to come go, and what it said with them.
    await _started(owner, base, queue, 0)
    off = await owner.put(f"{base}/queues/{queue['queue_id']}/dj", json={"dj": None}, headers=HEAD)
    queue = off.json()
    assert [i["item_key"] for i in queue["items"]] == [300, 301, 302]
    assert queue["dj"] is None and queue["close"] == []
    # The one chosen last stays (for a DJ button to turn on again).
    me = (await owner.get("/api/auth/me")).json()["preferences"]["player"]
    assert me["guest_dj"] == "freeze"
