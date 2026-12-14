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
from humpback.db.models import OpenServer, Peer
from humpback.db.models.base import utcnow
from humpback.federation import (
    album_ratings,
    census,
    friends_pictures,
    keys,
    open_analysis,
    open_dials,
    open_network,
    open_pictures,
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

    def __init__(self, name: str, *, takes_part: bool = True, own: bool = False) -> None:
        self.name = name
        self.address = f"https://{name.lower()}.example"
        self.private = Ed25519PrivateKey.generate()  # (the key it takes part with)
        # With `own`, a key of its own for paired servers besides, shown as `key` with this
        # one as `network` (as Humpback does); else the one key is both.
        self.own = Ed25519PrivateKey.generate() if own else None
        self.takes_part = takes_part
        self.tells: list[dict[str, str]] = []
        self.answer = 200
        self.met = 0
        self.sees: str | None = None  # how it says it sees the server asking (`you`)
        self.doubts: list[dict[str, str]] = []
        self.proofs: list[dict[str, Any]] = []  # proofs it tells of at a meeting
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
        # How it says sources rate albums ([mbid, source, rating, votes, url]; None: it
        # says nothing), and the buckets asked for (humpback.federation.album_ratings).
        self.rates: list[list[Any]] | None = None
        self.rates_asked: list[int] = []
        # What it says its listeners taught the dials ([dial, model, answers, agreement,
        # base64 float32s]; None: it says nothing), and how often it was asked.
        self.dials: list[list[Any]] | None = None
        self.dials_asked = 0
        # Which of fanart.tv's pictures its people chose ({"pictures/<mbid>": choice}; None:
        # it gives none), and the buckets asked for (humpback.federation.open_pictures).
        self.chose: dict[str, Any] | None = None
        self.chose_asked: list[int] = []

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
                    "key": signing.b64(_public(self.own or self.private)),
                    "key_id": signing.key_id(_public(self.own or self.private)),
                    "supports": ["pairing", *(["open"] if self.takes_part else [])],
                    **(
                        {"network": {"key": signing.b64(_public(self.private)), "key_id": self.id}}
                        if self.own
                        else {}
                    ),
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
            album_ratings.PATH,
            open_dials.PATH,
            open_pictures.PATH,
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
        if request.url.path == open_pictures.PATH:
            if self.chose is None:
                return httpx.Response(404)
            self.chose_asked.append(said_["bucket"])
            given = [
                [k, v]
                for k, v in self.chose.items()
                if friends_pictures.bucket(k) == said_["bucket"]
            ]
            return httpx.Response(200, json={"items": given})
        if request.url.path == open_dials.PATH:
            if self.dials is None:
                return httpx.Response(404)
            self.dials_asked += 1
            return httpx.Response(200, json={"items": self.dials})
        if request.url.path == album_ratings.PATH:
            if self.rates is None:
                return httpx.Response(404)
            self.rates_asked.append(said_["bucket"])
            listed = [r for r in self.rates if album_ratings.bucket(r[0]) == said_["bucket"]]
            return httpx.Response(200, json={"items": listed})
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
                    for (key, source), (revision, url, text, *_) in sorted(self.writes.items())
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
                **({"you": self.sees} if self.sees else {}),
                **({"proofs": self.proofs} if self.proofs else {}),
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
        me = await keys.network(db, token_cipher(get_settings()))
        await db.commit()
        return me


async def _on(*, through_buoy: bool = False) -> None:
    """Taking part (at its address, unless `through_buoy`)."""
    async with get_sessionmaker()() as db:
        await open_network.set_through_buoy(db, through_buoy)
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
    assert "open" not in said["supports"] and "network" not in said
    other = Other("Other")
    body, headers = _ask(other, (await _me()).id)
    assert (await owner.post(MEET, content=body, headers=headers)).status_code == 404
    now = (await owner.get(f"{URL}/open")).json()
    assert now == {
        "on": False, "can": True, "known": 0, "servers": [], "agreed": 0, "established": 0,
        "trial": False, "container": False, "mb_a_day": open_network.MB_A_DAY, "used_mb": 0.0,
        "requests_a_day": open_network.REQUESTS_A_DAY, "used_requests": 0,
        "starting_list": {"url": None, "read_at": None, "servers": 0, "problem": None},
        # (Through the buoy unless the admin chooses otherwise.)
        "through_buoy": True, "buoy": "buoy.humpback.network",
        "buoy_address": f"buoy://buoy.humpback.network/{(await _me()).id}",
        "waiting": {"addresses": [], "problem": None},
    }  # fmt: skip
    # Taking part at its address needs an https address of this server's own (the tests'
    # is http).
    refused = await owner.put(f"{URL}/open", json={"on": True, "through_buoy": False}, headers=CSRF)
    assert refused.status_code == 409 and "https" in refused.json()["detail"]
    add = await owner.post(f"{URL}/open/servers", json={"address": other.address}, headers=CSRF)
    assert add.status_code == 409

    await _on()
    said = (await owner.get("/.well-known/humpback")).json()
    assert "open" in said["supports"]
    # Taking part, it shows the key it takes part with: not the one its paired servers know.
    network = await _me()
    assert said["network"] == {"key": signing.b64(network.public), "key_id": network.id}
    assert said["key_id"] != network.id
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
    assert got.json()["you"] == "new"  # (how this server sees the asker)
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


async def test_this_server_learns_how_others_see_it(app: FastAPI, plex: FakePlex) -> None:
    """The answer to a meeting says how the answering server sees the asker; a server that
    stopped this one answers 403. Kept, and shown in the list."""
    owner, _, _ = await _paired(app, plex)
    await _on()
    me = await _me()
    fond, wary, quiet = Other("Fond"), Other("Wary"), Other("Quiet")
    fond.sees = "long_standing"
    wary.answer = 403
    quiet.sees = "the best"  # (not a word it may say: not kept)
    async with get_sessionmaker()() as db, _net(fond, wary, quiet) as http:
        for other in (fond, wary, quiet):
            await open_network.add(db, http, me, other.address)
        await db.commit()
        # (A round meets some of them: rounds until each has been met.)
        for seed in range(10):
            await open_network.round_(db, http, get_settings(), me, random.Random(seed))  # noqa: S311
            for row in await db.scalars(select(OpenServer)):
                row.busy_until = None
            await db.commit()
            open_network.places = rounds.Places()
            if fond.met and wary.met and quiet.met:
                break
    assert fond.met and wary.met and quiet.met
    listed = {s["name"]: s for s in (await owner.get(f"{URL}/open")).json()["servers"]}
    assert listed["Fond"]["sees_us"] == "long_standing" and listed["Fond"]["sees_us_at"]
    assert listed["Wary"]["sees_us"] == "stopped"
    assert listed["Quiet"]["sees_us"] is None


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


async def test_an_admin_blocks_a_server_and_can_unblock_it(app: FastAPI, plex: FakePlex) -> None:
    """Blocked is stopped by choice: no neighbour, asked nothing, answered nothing; it can be
    unblocked, and forgetting the servers learnt of keeps it blocked."""
    owner, _, _ = await _paired(app, plex)
    await _on()
    me = await _me()
    settings = get_settings()
    bad, good, stranger = Other("Bad"), Other("Good"), Other("Stranger")
    async with get_sessionmaker()() as db, _net(bad, good) as http:
        await open_network.add(db, http, me, bad.address)
        await open_network.add(db, http, me, good.address)
        await db.commit()
    blocked = await owner.post(f"{URL}/open/servers/{bad.id}/block", headers=CSRF)
    assert blocked.status_code == 200, blocked.text
    shown = {s["name"]: s for s in blocked.json()["servers"]}
    assert shown["Bad"]["status"] == "blocked" and shown["Bad"]["blocked_at"]
    assert shown["Bad"]["problem"] == open_network.BLOCKED and not shown["Bad"]["neighbour"]
    # It's asked nothing in a round, and what it asks is answered with nothing.
    async with get_sessionmaker()() as db, _net(bad, good) as http:
        await open_network.round_(db, http, settings, me, random.Random(1))  # noqa: S311
    assert bad.met == 0 and good.met == 1
    said = (await owner.get("/.well-known/humpback")).json()
    body, headers = _ask(bad, said["network"]["key_id"])
    assert (await owner.post(MEET, content=body, headers=headers)).status_code == 403
    # A server not met yet can be blocked by its address.
    async with _net(stranger) as http:
        from humpback.federation import open_network as on

        real = on.client
        on.client = lambda: _net(stranger)  # type: ignore[assignment]
        try:
            by_address = await owner.post(
                f"{URL}/open/blocked", json={"address": stranger.address}, headers=CSRF
            )
        finally:
            on.client = real  # type: ignore[assignment]
        del http
    assert by_address.status_code == 200, by_address.text
    assert {s["name"]: s["status"] for s in by_address.json()["servers"]}["Stranger"] == "blocked"
    # Forgotten while off: the blocked ones stay.
    await _off()
    gone = await owner.delete(f"{URL}/open/servers", headers=CSRF)
    assert set(await _known()) == {"Bad", "Stranger"} and gone.json()["known"] == 2
    # Unblocked: it can be met again.
    await _on()
    back = await owner.delete(f"{URL}/open/servers/{bad.id}/block", headers=CSRF)
    assert back.status_code == 200
    row = (await _known())["Bad"]
    assert row.blocked_at is None and row.stopped_at is None and row.problem is None
    assert (
        await owner.delete(f"{URL}/open/servers/{bad.id}/block", headers=CSRF)
    ).status_code == 404


async def test_with_nobody_to_ask_a_server_starts_from_the_starting_list(
    app: FastAPI, plex: FakePlex
) -> None:
    """The starting list is read once a day, only while there's room and nobody else to
    ask, and a server found there is taken up like any other."""
    owner, _, _ = await _paired(app, plex)
    await _on()
    me = await _me()
    settings = get_settings()
    listed = Other("Listed")
    lists = 0

    class Lister(Other):
        def handle(self, request: httpx.Request) -> httpx.Response:
            nonlocal lists
            if request.url.path == "/start.json":
                lists += 1
                return httpx.Response(
                    200, json={"servers": [listed.told(), {"address": "not one"}], "x": 1}
                )
            return super().handle(request)

    publisher = Lister("Publisher", takes_part=False)
    bad = await owner.put(
        f"{URL}/open/starting-list",
        json={"url": "http://publisher.example/start.json"},
        headers=CSRF,
    )
    assert bad.status_code == 422
    put = await owner.put(
        f"{URL}/open/starting-list",
        json={"url": "https://publisher.example/start.json"},
        headers=CSRF,
    )
    assert put.json()["starting_list"]["url"] == "https://publisher.example/start.json"
    # (Paired servers that take part come first: here, the paired one doesn't.)
    async with get_sessionmaker()() as db, _net(listed, publisher) as http:
        await open_network.round_(db, http, settings, me, random.Random(1))  # noqa: S311
        await open_network.round_(db, http, settings, me, random.Random(2))  # noqa: S311
    assert lists == 1 and (await _known())["Listed"].neighbour
    now = (await owner.get(f"{URL}/open")).json()["starting_list"]
    assert now["servers"] == 1 and now["read_at"] and now["problem"] is None
    # None again: nothing is read.
    off = await owner.put(f"{URL}/open/starting-list", json={"url": ""}, headers=CSRF)
    assert off.json()["starting_list"]["url"] is None


async def test_what_this_server_asks_counts_against_the_days_budget(
    app: FastAPI, plex: FakePlex
) -> None:
    """Requests this server makes, and what they send and bring back, are counted; with the
    day's spent it asks nobody."""
    await _paired(app, plex)
    await _on()
    me = await _me()
    settings = get_settings()
    other = Other("Other")
    by_host = {"other.example": other}

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host not in by_host:
            raise httpx.ConnectError("nobody there", request=request)
        return by_host[request.url.host].handle(request)

    counted = httpx.AsyncClient(transport=open_network.Counted(httpx.MockTransport(handle)))
    async with get_sessionmaker()() as db, counted as http:
        await open_network.add(db, http, me, other.address)
        await db.commit()
        await open_network.round_(db, http, settings, me, random.Random(1))  # noqa: S311
        asked = await open_network.requests_today(db)
        assert asked >= 2 and await open_network.used_today(db) > 100
        # None a day: nobody is asked.
        await open_network.set_budget(db, requests=0)
        await db.commit()
        met = other.met
        await open_network.round_(db, http, settings, me, random.Random(1))  # noqa: S311
        assert other.met == met


async def test_strangers_leave_a_share_of_the_days_budget(app: FastAPI) -> None:
    """Servers without standing may spend only part of the day's budget: the rest is kept
    for this server's own asking and for servers with standing."""
    now = utcnow()
    earned = OpenServer(
        key_id="a" * 32, public_key="k", address="https://a.example", name="A",
        ok_since=now - dt.timedelta(days=30), checked=60, mismatches=0, near=0,
    )  # fmt: skip
    stranger = OpenServer(
        key_id="b" * 32, public_key="k", address="https://b.example", name="B",
        checked=0, mismatches=0, near=0,
    )  # fmt: skip
    async with get_sessionmaker()() as db:
        await open_network.set_budget(db, requests=100)
        await open_network.spend(db, 0, now, requests=open_network.STRANGERS_SHARE - 1)
        assert (await open_network.left_for(db, stranger, now))[0]
        await open_network.spend(db, 0, now, requests=1)
        # The strangers' share spent: one not met yet, and one without standing, are told
        # to try later; one with standing is answered, and this server still asks.
        assert not (await open_network.left_for(db, None, now))[0]
        assert not (await open_network.left_for(db, stranger, now))[0]
        assert (await open_network.left_for(db, earned, now))[0]
        assert (await open_network.left_today(db, now))[0]
        # The megabytes too.
        await open_network.set_budget(db, megabytes=1, requests=1000)
        await open_network.spend(db, 800_000, now, requests=0)
        assert not (await open_network.left_for(db, stranger, now))[0]
        assert (await open_network.left_for(db, earned, now))[0]


async def test_a_server_takes_part_with_its_network_key(app: FastAPI, plex: FakePlex) -> None:
    await _paired(app, plex)
    await _on()
    me = await _me()
    cipher = token_cipher(get_settings())
    other = Other("Other", own=True)
    assert other.own is not None
    own_id = signing.key_id(_public(other.own))
    async with _net(other) as http, get_sessionmaker()() as db:
        # Known by the key it takes part with, never the one its paired servers know.
        row = await open_network.add(db, http, me, other.address)
        assert row.key_id == other.id != own_id
        await db.rollback()
        # Found as a paired server: by its own key, then known by its network key.
        with pytest.raises(PairingError):
            await open_network.add(db, http, me, other.address, paired=other.id)
        row = await open_network.add(db, http, me, other.address, paired=own_id)
        assert row.key_id == other.id
        # Paired and met, it's the one server: met at the address it's paired at.
        db.add(
            Peer(
                name=other.name, address=other.address, key_id=own_id,
                public_key=signing.b64(_public(other.own)),
            )
        )  # fmt: skip
        await db.flush()
        assert await open_network.also_met(db, {own_id}) == {other.id}
        assert await open_network.also_met(db, {"f" * 32}) == set()
        await db.rollback()
        # Its records are signed apart for each key, and neither takes the other's place.
        ours = await keys.ours(db, cipher)
        for_paired = await census.own(db, ours)
        for_network = await census.own(db, me)
        assert json.loads(for_paired["record"])["from"] == ours.id != me.id
        assert json.loads(for_network["record"])["from"] == me.id
        assert (await census.own(db, ours))["record"] == for_paired["record"]
        await census.set_on(db, True)
        given = await census.to_give(db, me)
        assert given is not None and given["record"] == for_network["record"]
