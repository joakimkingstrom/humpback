"""The open network: servers finding each other without being paired
(humpback.federation.open_network)."""

from __future__ import annotations

import datetime as dt
import json
import random
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from sqlalchemy import select

from humpback.artwork import fetch
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import (
    keys,
    open_analysis,
    open_network,
    popularity,
    records,
    rounds,
    said,
    signing,
    texts,
)
from humpback.federation.pairing import PairingError
from humpback.security.crypto import token_cipher
from tests.fakes import CSRF, FakePlex
from tests.test_federation import URL, _paired, _public

MEET = open_network.MEET


class Other:
    """A server of the open network, as this one finds it."""

    def __init__(self, name: str, *, takes_part: bool = True) -> None:
        self.name = name
        self.address = f"https://{name.lower()}.example"
        self.private = Ed25519PrivateKey.generate()
        self.takes_part = takes_part
        self.tells: list[dict[str, str]] = []
        self.answer = 200
        self.met = 0
        self.doubts: list[dict[str, str]] = []
        self.census: dict[str, str] | None = None
        self.map: dict[str, str] | None = None
        self.gigs: dict[str, str] | None = None
        # Other servers' records it passes on: (kind, record), and what it was asked for.
        self.passes: list[tuple[str, dict[str, str]]] = []
        self.wanted: list[list[str]] = []
        # The sound analysis it gives: {"version", "models", "items": {recording: item}},
        # and what it was asked (humpback.federation.open_analysis).
        self.analysis: dict[str, Any] | None = None
        self.analysis_asked: list[dict[str, Any]] = []
        # What it says of artists and albums ({key: names}; None: it says nothing), and
        # the buckets it was asked for (humpback.federation.said).
        self.says: dict[str, list[str]] | None = None
        self.said_asked: list[int] = []
        # The texts it lists ({(key, source): (revision, url, text)}; None: it gives none),
        # and what it was asked for.
        self.writes: dict[tuple[str, str], tuple[str, str, str]] | None = None
        self.texts_asked: list[Any] = []
        # How popular it says recordings are ({recording: listeners}; None: it says nothing).
        self.popular: dict[str, int] | None = None
        self.popular_asked: list[int] = []

    @property
    def id(self) -> str:
        return signing.key_id(_public(self.private))

    def told(self) -> dict[str, str]:
        return {"address": self.address, "key_id": self.id}

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/humpback":
            return httpx.Response(
                200,
                json={
                    "name": self.name,
                    "address": self.address,
                    "key": signing.b64(_public(self.private)),
                    "key_id": self.id,
                    "supports": ["pairing", *(["open"] if self.takes_part else [])],
                },
            )
        if request.url.path == "/federation/open/claims":
            return httpx.Response(404)  # (it gives no answers from the source)
        assert request.url.path in (
            MEET,
            records.PATH,
            open_analysis.PATH,
            said.PATH,
            texts.PATH,
            popularity.PATH,
        )
        said_ = json.loads(request.content)
        signed = signing.read(
            method="POST", path=request.url.path, query="", body=request.content,
            headers={k.lower(): v for k, v in request.headers.items()}, me=self.id,
        )  # fmt: skip
        signed.check(signing.unb64(said_["key"]))
        if request.url.path == records.PATH:
            return self.records(said_)
        if request.url.path == open_analysis.PATH:
            return self.analysed(said_)
        if request.url.path == said.PATH:
            if self.says is None:
                return httpx.Response(404)
            self.said_asked.append(said_["bucket"])
            return httpx.Response(200, json={"items": [[k, v] for k, v in self.says.items()]})
        if request.url.path == popularity.PATH:
            if self.popular is None:
                return httpx.Response(404)
            self.popular_asked.append(said_["bucket"])
            numbers = [
                [m, n] for m, n in self.popular.items() if popularity.bucket(m) == said_["bucket"]
            ]
            return httpx.Response(200, json={"items": numbers})
        if request.url.path == texts.PATH:
            if self.writes is None:
                return httpx.Response(404)
            if "bucket" in said_:
                self.texts_asked.append(said_["bucket"])
                items = [
                    [key, source, "en", revision, texts.digest(url, text), len(text)]
                    for (key, source), (revision, url, text) in sorted(self.writes.items())
                    if texts.bucket(key) == said_["bucket"]
                ]
                return httpx.Response(200, json={"items": items})
            self.texts_asked.append(sorted(tuple(pair) for pair in said_["want"]))
            given = [
                [key, source, *self.writes[(key, source)]]
                for key, source in (tuple(pair) for pair in said_["want"])
                if (key, source) in self.writes
            ]
            return httpx.Response(200, json={"texts": given})
        self.met += 1
        if self.answer != 200:
            return httpx.Response(self.answer, headers={"Retry-After": "120"})
        return httpx.Response(
            200,
            json={
                "name": self.name,
                "key_id": self.id,
                "servers": self.tells,
                "doubts": self.doubts,
            },
        )

    def analysed(self, said: dict[str, Any]) -> httpx.Response:
        if self.analysis is None:
            return httpx.Response(404)
        self.analysis_asked.append({k: said[k] for k in ("bucket", "want", "models") if k in said})
        out = {"version": self.analysis["version"], "models": self.analysis["models"]}
        items = self.analysis["items"]
        if "bucket" in said:
            listed = [
                [mbid, item["seconds"]]
                for mbid, item in items.items()
                if open_analysis.bucket(mbid) == said["bucket"] or item.get("anywhere")
            ]
            return httpx.Response(200, json={**out, "items": listed})
        given = [
            {k: v for k, v in items[mbid].items() if k != "anywhere"} | {"id": mbid}
            for mbid in [*said["want"], *self.analysis.get("unasked", [])]
            if mbid in items
        ]
        return httpx.Response(200, json={**out, "items": given})

    def records(self, said: dict[str, Any]) -> httpx.Response:
        """Its own records (listed as its own, whatever they say), and those it passes on."""
        held: dict[tuple[str, str], dict[str, str]] = {}
        for kind, own in (("census", self.census), ("map", self.map), ("gigs", self.gigs)):
            if own is not None:
                held[(kind, self.id)] = own
        for kind, passed in self.passes:
            held[(kind, json.loads(passed["record"])["from"])] = passed
        if "want" not in said:
            listed: dict[str, list[list[str]]] = {"census": [], "map": [], "gigs": []}
            for (kind, whose), one in held.items():
                listed[kind].append([whose, json.loads(one["record"])["made"]])
            return httpx.Response(200, json={"held": listed})
        self.wanted += said["want"]
        return httpx.Response(
            200,
            json={
                "records": [
                    {"kind": kind, "from": whose, **held[(kind, whose)]}
                    for kind, whose in said["want"]
                    if (kind, whose) in held
                ]
            },
        )


def _net(*servers: Other) -> httpx.AsyncClient:
    by_host = {httpx.URL(s.address).host: s for s in servers}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host not in by_host:
            raise httpx.ConnectError("nobody there", request=request)
        return by_host[request.url.host].handle(request)

    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


@pytest.fixture(autouse=True)
def _fresh_round() -> None:
    open_network.places = rounds.Places()


async def _me() -> keys.OurKey:
    async with get_sessionmaker()() as db:
        me = await keys.ours(db, token_cipher(get_settings()))
        await db.commit()
        return me


async def _on() -> None:
    async with get_sessionmaker()() as db:
        await open_network.set_on(db, True)
        await db.commit()


async def _off() -> None:
    async with get_sessionmaker()() as db:
        await open_network.set_on(db, False)
        await db.commit()


async def _known() -> dict[str, OpenServer]:
    async with get_sessionmaker()() as db:
        return {row.name: row for row in await db.scalars(select(OpenServer))}


def _ask(other: Other, home: str, **more: Any) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(
        {"name": other.name, "address": other.address,
         "key": signing.b64(_public(more.get("key", other.private)))}
    ).encode()  # fmt: skip
    headers = signing.sign(other.private, other.id, method="POST", path=MEET, body=body, to=home)
    return body, {**headers, "content-type": "application/json"}


async def test_its_off_until_an_admin_turns_it_on(app: FastAPI, plex: FakePlex) -> None:
    owner, _, _ = await _paired(app, plex)
    said = (await owner.get("/.well-known/humpback")).json()
    assert "open" not in said["supports"]
    other = Other("Other")
    body, headers = _ask(other, said["key_id"])
    assert (await owner.post(MEET, content=body, headers=headers)).status_code == 404
    now = (await owner.get(f"{URL}/open")).json()
    assert now == {
        "on": False, "can": False, "known": 0, "servers": [], "agreed": 0, "established": 0,
        "trial": False, "mb_a_day": open_network.MB_A_DAY, "used_mb": 0.0,
    }  # fmt: skip
    # Taking part needs an https address of this server's own (the tests' is http).
    refused = await owner.put(f"{URL}/open", json={"on": True}, headers=CSRF)
    assert refused.status_code == 409 and "https" in refused.json()["detail"]
    add = await owner.post(f"{URL}/open/servers", json={"address": other.address}, headers=CSRF)
    assert add.status_code == 409

    await _on()
    assert "open" in (await owner.get("/.well-known/humpback")).json()["supports"]
    assert (await owner.get(f"{URL}/open")).json()["on"] is True


async def test_turning_it_off_keeps_the_servers_until_theyre_forgotten(
    app: FastAPI, plex: FakePlex
) -> None:
    owner, _, _ = await _paired(app, plex)
    await _on()
    me = await _me()
    other = Other("Other")
    async with get_sessionmaker()() as db, _net(other) as http:
        await open_network.add(db, http, me, other.address)
        row = await db.get(OpenServer, other.id)
        assert row is not None
        row.silent, row.busy_until = 2, utcnow() + dt.timedelta(hours=1)
        await db.commit()
    # Forgetting is for a server that's stopped: one taking part needs its neighbours.
    refused = await owner.delete(f"{URL}/open/servers", headers=CSRF)
    assert refused.status_code == 409 and "off first" in refused.json()["detail"]

    off = await owner.put(f"{URL}/open", json={"on": False}, headers=CSRF)
    assert off.status_code == 200
    assert off.json()["on"] is False and off.json()["known"] == 1
    assert [s["name"] for s in off.json()["servers"]] == ["Other"]
    # Off, nothing is asked of them...
    async with get_sessionmaker()() as db, _net(other) as http:
        await open_network.round_(db, http, get_settings(), me, random.Random(1))  # noqa: S311
    assert other.met == 0
    # ...and on again, they're there, each tried afresh.
    await _on()
    again = (await _known())["Other"]
    assert again.neighbour and again.silent == 0 and again.busy_until is None

    await _off()
    gone = await owner.delete(f"{URL}/open/servers", headers=CSRF)
    assert gone.status_code == 200 and gone.json()["known"] == 0 and gone.json()["servers"] == []
    assert await _known() == {}


async def test_a_server_never_met_is_answered_by_its_key_alone(
    app: FastAPI, plex: FakePlex
) -> None:
    owner, _, _ = await _paired(app, plex)
    await _on()
    me = await _me()
    reached, unreached, asker = Other("Reached"), Other("Unreached"), Other("Asker")
    async with get_sessionmaker()() as db, _net(reached, unreached, asker) as http:
        (await open_network.add(db, http, me, reached.address)).last_reached_at = utcnow()
        await open_network.add(db, http, me, unreached.address)
        await db.commit()

    body, headers = _ask(asker, me.id)
    got = await owner.post(MEET, content=body, headers=headers)
    assert got.status_code == 200, got.text
    # Only neighbours it has itself reached are named; nothing of the asker is kept.
    assert got.json()["key_id"] == me.id and got.json()["servers"] == [reached.told()]
    assert set(await _known()) == {"Reached", "Unreached"}
    # Once a round each.
    body, headers = _ask(asker, me.id)
    again = await owner.post(MEET, content=body, headers=headers)
    assert again.status_code == 429 and 1 <= int(again.headers["retry-after"]) <= rounds.ROUND

    # Signed with another key than the one sent, or meant for another server: refused.
    body, headers = _ask(Other("Liar"), me.id, key=asker.private)
    assert (await owner.post(MEET, content=body, headers=headers)).status_code == 401
    body, headers = _ask(Other("Lost"), reached.id)
    assert (await owner.post(MEET, content=body, headers=headers)).status_code == 401


async def test_places_run_out_for_servers_that_arent_its_own(app: FastAPI, plex: FakePlex) -> None:
    owner, _, _ = await _paired(app, plex)
    await _on()
    me = await _me()
    codes = []
    for i in range(rounds.FOR_OTHERS + 1):
        body, headers = _ask(Other(f"S{i}"), me.id)
        codes.append((await owner.post(MEET, content=body, headers=headers)).status_code)
    assert codes == [200] * rounds.FOR_OTHERS + [429]
    # A neighbour still has a place.
    friend = Other("Neighbour")
    async with get_sessionmaker()() as db, _net(friend) as http:
        await open_network.add(db, http, me, friend.address)
        await db.commit()
    body, headers = _ask(friend, me.id)
    assert (await owner.post(MEET, content=body, headers=headers)).status_code == 200


async def test_a_round_takes_up_only_servers_found_where_they_were_said_to_be(
    app: FastAPI, plex: FakePlex
) -> None:
    await _paired(app, plex)
    await _on()
    me = await _me()
    settings = get_settings()
    first, second, quiet, wrong = (
        Other("First"),
        Other("Second"),
        Other("Quiet", takes_part=False),
        Other("Wrong"),
    )
    first.tells = [
        second.told(),
        quiet.told(),  # there, but not taking part
        {"address": wrong.address, "key_id": "0" * 32},  # there, with another key
        {"address": "http://192.168.1.10", "key_id": "1" * 32},  # not an address to fetch
        {"address": me_address(settings), "key_id": me.id},  # this server itself
    ][: rounds.PASSED_ON]
    rng = random.Random(1)  # noqa: S311
    async with get_sessionmaker()() as db, _net(first, second, quiet, wrong) as http:
        await open_network.add(db, http, me, first.address)
        await db.commit()
        did = await open_network.round_(db, http, settings, me, rng)
    assert did == {
            "asked": 1, "answered": 1, "new": 1, "taken": 0,
            "records": 0, "analysis": 0, "said": 0, "texts": 0,
        }  # fmt: skip
    known = await _known()
    assert set(known) == {"First", "Second"}
    assert known["Second"].neighbour and known["Second"].told_by == first.id
    assert known["First"].last_reached_at is not None and known["First"].silent == 0


def me_address(settings: Any) -> str:
    return str(settings.app_url)


async def test_a_busy_server_is_left_and_a_silent_one_let_go(app: FastAPI, plex: FakePlex) -> None:
    await _paired(app, plex)
    await _on()
    me = await _me()
    settings = get_settings()
    busy, gone = Other("Busy"), Other("Gone")
    busy.answer = 429
    rng = random.Random(1)  # noqa: S311
    async with get_sessionmaker()() as db, _net(busy, gone) as http:
        await open_network.add(db, http, me, busy.address)
        await open_network.add(db, http, me, gone.address)
        await db.commit()
    async with get_sessionmaker()() as db, _net(busy) as http:  # (Gone isn't there any more)
        await open_network.round_(db, http, settings, me, rng)
        known = await _known()
        assert busy.met == 1 and known["Busy"].neighbour and known["Busy"].silent == 0
        left = (known["Busy"].busy_until - utcnow()).total_seconds()
        assert 110 <= left <= 181
        assert known["Gone"].silent == 1 and known["Gone"].neighbour
        # Neither is asked again while its time runs.
        await open_network.round_(db, http, settings, me, rng)
        assert busy.met == 1 and (await _known())["Gone"].silent == 1
        for _ in range(rounds.SILENT - 1):
            row = await db.get(OpenServer, gone.id)
            assert row is not None
            row.busy_until = utcnow() - dt.timedelta(seconds=1)
            await db.commit()
            await open_network.round_(db, http, settings, me, rng)
    known = await _known()
    assert known["Gone"].silent == rounds.SILENT and not known["Gone"].neighbour


async def test_addresses_from_others_are_only_fetched_on_the_public_internet(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for bad in (
        "http://other.example",
        "ftp://other.example",
        "https://",
        "https://x.example/?a=1",
    ):
        with pytest.raises(PairingError):
            open_network.good_address(bad)
    assert (
        open_network.good_address("https://Other.example/music/") == "https://Other.example/music"
    )

    async def home(host: str) -> list[str]:
        return {
            "home.example": ["192.168.1.10"],
            "both.example": ["93.184.216.34", "127.0.0.1"],
        }.get(host, ["93.184.216.34"])

    monkeypatch.setattr(fetch, "resolver", home)
    assert await open_network._public_host("other.example") == "93.184.216.34"
    for host in ("home.example", "both.example"):
        with pytest.raises(PairingError, match="public internet"):
            await open_network._public_host(host)


def test_a_servers_round_falls_in_one_minute_in_five() -> None:
    for key_id in ("00000000" + "0" * 24, "0000012b" + "0" * 24, "ffffffff" + "0" * 24):
        turns = [open_network.turn(key_id, minute) for minute in range(10)]
        assert sum(1 for mine, _ in turns if mine) == 2
        assert all(0 <= wait < 60 for _, wait in turns)
    assert open_network.turn("0000012b" + "0" * 24, 4) == (True, 59.0)  # 299 seconds in
