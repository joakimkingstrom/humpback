"""Buoys, as this server uses them (humpback.federation.buoy): sealing, looking a server up
and checking its keys, asking and answering through a buoy that passes messages on and
can't read them."""

from __future__ import annotations

import asyncio
import datetime as dt
import json

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from fastapi import FastAPI, Request

from humpback import __version__
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import OpenServer
from humpback.federation import buoy, keys, signing
from humpback.federation.keys import NetworkKey
from humpback.security.crypto import token_cipher
from tests.fakes import CSRF, FakePlex


def made() -> NetworkKey:
    private, box = Ed25519PrivateKey.generate(), X25519PrivateKey.generate()
    public = keys._raw(private)[1]
    box_public = keys._box_raw(box)[1]
    return NetworkKey(
        private,
        public,
        None,
        box=box,
        box_public=box_public,
        box_signature=private.sign(keys.BOX_SIGNED + box_public),
    )


class Gone(Exception):
    pass


class Line:
    """One end of a connection to the fake buoy."""

    def __init__(self, hub: Hub, key_id: str) -> None:
        self.hub, self.key_id = hub, key_id
        self.inbox: asyncio.Queue[str | bytes | None] = asyncio.Queue()

    async def send(self, message: str | bytes) -> None:
        self.hub.passed.append(message)
        self.hub.route(self.key_id, message)

    async def recv(self) -> str | bytes:
        message = await self.inbox.get()
        if message is None:
            raise Gone
        return message

    async def close(self) -> None:
        self.hub.lines.pop(self.key_id, None)
        self.inbox.put_nowait(None)


class Hub:
    """The buoy, as far as a server can tell: page 12's messages, passed on unread."""

    def __init__(self) -> None:
        self.lines: dict[str, Line] = {}
        self.keys: dict[str, dict[str, str]] = {}
        self.passed: list[str | bytes] = []
        self.forged: dict[str, str] = {}  # key id → a box key it gives instead

    async def connect(self, url: str, headers: dict[str, str]) -> Line:
        public = signing.unb64(headers["humpback-key"])
        key_id = signing.key_id(public)
        assert headers["humpback-to"] == "buoy"
        assert headers["humpback-open"] == "1"  # (it asks to be introduced)
        assert keys.box_signed(
            public,
            signing.unb64(headers["humpback-box-key"]),
            signing.unb64(headers["humpback-box-signature"]),
        )
        line = self.lines[key_id] = Line(self, key_id)
        self.keys[key_id] = {
            "key_id": key_id,
            "key": headers["humpback-key"],
            "box": headers["humpback-box-key"],
            "box_signature": headers["humpback-box-signature"],
            "group": "0123456789abcdef",  # (the network it connects from, as a group)
        }
        line.inbox.put_nowait(
            json.dumps({"hello": {"key_id": key_id, "allowance": {}, "used": {}}})
        )
        return line

    def route(self, sender: str, message: str | bytes) -> None:
        line = self.lines[sender]
        if isinstance(message, str):
            said = json.loads(message)
            if "introduce" in said:
                others = [
                    {**self.keys[key], **({"box": self.forged[key]} if key in self.forged else {})}
                    for key in self.lines
                    if key != sender
                ]
                line.inbox.put_nowait(json.dumps({"introduced": others[:3]}))
                return
            look = said["look"]
            if look in self.lines:
                found = dict(self.keys[look])
                if look in self.forged:
                    found["box"] = self.forged[look]
                line.inbox.put_nowait(json.dumps({"found": found}))
            else:
                line.inbox.put_nowait(json.dumps({"away": look}))
            return
        to = message[1:17].hex()
        if to not in self.lines:
            number = int.from_bytes(message[17:21])
            line.inbox.put_nowait(
                json.dumps({"refused": {"to": to, "kind": message[0], "id": number, "why": "away"}})
            )
            return
        self.lines[to].inbox.put_nowait(message[:1] + bytes.fromhex(sender) + message[17:])


async def pong(asked: buoy.Asked) -> buoy.Answer:
    return buoy.Answer(
        200,
        {"content-type": "text/plain"},
        f"{asked.method} {asked.path}?{asked.query} {asked.body.decode()}".encode(),
    )


async def linked(
    hub: Hub, me: NetworkKey, serve: buoy.Serve = pong
) -> tuple[buoy.Link, asyncio.Task[None]]:
    link = buoy.Link("wss://buoy.example/connect", me, serve, connect=hub.connect)
    await link.connect()
    return link, asyncio.create_task(link.listen())


def test_sealed_for_one_server_and_one_message() -> None:
    a, b = made(), made()
    sealed = buoy.seal(b"hello", b.box_public, buoy.REQUEST, b.id, 7)
    assert sealed[1:17] == bytes.fromhex(b.id)
    passed = sealed[:1] + bytes.fromhex(a.id) + sealed[17:]  # as the buoy passes it on
    assert buoy.open_(passed, b.box, b.id) == buoy.Opened(buoy.REQUEST, a.id, 7, b"hello")
    with pytest.raises(buoy.BuoyError):  # another number
        buoy.open_(passed[:17] + (8).to_bytes(4) + passed[21:], b.box, b.id)
    with pytest.raises(buoy.BuoyError):  # passed off as an answer
        buoy.open_(bytes([buoy.ANSWER]) + passed[1:], b.box, b.id)
    with pytest.raises(buoy.BuoyError):  # for somebody else
        buoy.open_(passed, a.box, a.id)


async def test_asks_and_answers_through_the_buoy_which_cant_read_it() -> None:
    hub = Hub()
    a, b = made(), made()
    asking, listening_a = await linked(hub, a)
    _, listening_b = await linked(hub, b)
    at = buoy.address("wss://Buoy.example/connect", b.id)
    assert at == f"buoy://buoy.example/{b.id}" and buoy.where(at) == ("buoy.example", b.id)
    assert buoy.where(f"https://buoy.example/{b.id}") is None
    async with httpx.AsyncClient(transport=buoy.Transport(asking)) as http:
        got = await http.post(f"{at}/federation/open/meet?x=1", content=b"a secret library")
        # Only through the buoy this server is connected to.
        with pytest.raises(httpx.ConnectError):
            await http.get(f"buoy://elsewhere.example/{b.id}/federation/open/meet")
    assert got.status_code == 200
    assert got.text == "POST /federation/open/meet?x=1 a secret library"
    found = await asking.look(b.id)
    assert found is not None and found.group == "0123456789abcdef"
    assert not any(b"secret" in m for m in hub.passed if isinstance(m, bytes))
    listening_a.cancel()
    listening_b.cancel()


async def test_a_server_that_isnt_there_and_one_whose_keys_dont_hold_together() -> None:
    hub = Hub()
    a, b, c = made(), made(), made()
    asking, listening_a = await linked(hub, a)
    _, listening_b = await linked(hub, b)
    assert await asking.look(c.id) is None
    with pytest.raises(buoy.BuoyError, match="isn't at the buoy"):
        await asking.ask(c.id, "GET", "/federation/x", "", {}, b"")
    hub.forged[b.id] = signing.b64(made().box_public)  # the buoy puts a box key of its own in
    with pytest.raises(buoy.BuoyError, match="don't hold together"):
        await asking.look(b.id)
    listening_a.cancel()
    listening_b.cancel()


async def test_the_buoy_introduces_others_their_keys_checked() -> None:
    hub = Hub()
    a, b, c = made(), made(), made()
    asking, listening_a = await linked(hub, a)
    _, listening_b = await linked(hub, b)
    assert await asking.introduce() != []
    (met,) = await asking.introduce()  # (never the one asking)
    assert met.key_id == b.id and met.group == "0123456789abcdef"
    _, listening_c = await linked(hub, c)
    hub.forged[b.id] = signing.b64(made().box_public)  # left out: its keys don't hold together
    assert [one.key_id for one in await asking.introduce()] == [c.id]
    # Introduced, it can be asked straight away.
    answer = await asking.ask(c.id, "GET", "/federation/x", "", {}, b"")
    assert answer.status == 200
    for listening in (listening_a, listening_b, listening_c):
        listening.cancel()


async def test_says_when_the_server_went_away_between_looking_and_asking() -> None:
    hub = Hub()
    a, b = made(), made()
    asking, listening_a = await linked(hub, a)
    gone, listening_b = await linked(hub, b)
    assert await asking.look(b.id) is not None
    await gone.close()
    with pytest.raises(buoy.BuoyError, match="refused it: away"):
        await asking.ask(b.id, "GET", "/federation/x", "", {}, b"")
    listening_a.cancel()
    listening_b.cancel()


async def test_a_failing_answer_still_goes_back() -> None:
    async def broken(_: buoy.Asked) -> buoy.Answer:
        raise RuntimeError("oops")

    hub = Hub()
    a, b = made(), made()
    asking, listening_a = await linked(hub, a)
    _, listening_b = await linked(hub, b, broken)
    answer = await asking.ask(b.id, "GET", "/federation/x", "", {}, b"")
    assert answer.status == 500
    listening_a.cancel()
    listening_b.cancel()


async def test_the_network_key_is_apart_from_the_servers_own(app: FastAPI) -> None:
    cipher = token_cipher(get_settings())
    async with get_sessionmaker()() as db:
        network = await keys.network(db, cipher)
        own = await keys.ours(db, cipher)
        await db.commit()
    async with get_sessionmaker()() as db:
        again = await keys.network(db, cipher)
    assert network.id == again.id != own.id
    assert network.box_public == again.box_public
    assert keys.box_signed(network.public, network.box_public, network.box_signature)
    assert not keys.box_signed(own.public, network.box_public, network.box_signature)


async def test_the_echo_container_shows_only_the_network_key_and_hands_on_only_its_paths() -> None:
    from humpback import echo

    inner = FastAPI()

    @inner.api_route("/federation/{rest:path}", methods=["GET", "POST"])
    async def federation(request: Request) -> dict[str, object]:
        return {
            "from": request.client.host if request.client else None,
            "cookie": request.headers.get("cookie"),
            "forwarded": request.headers.get("x-forwarded-for"),
            "signed": request.headers.get("signature"),
            "query": request.url.query,
            "body": (await request.body()).decode(),
        }

    @inner.get("/api/me")
    async def account() -> dict[str, str]:
        return {"name": "the admin"}

    def asked(path: str, query: str = "") -> buoy.Asked:
        headers = {"cookie": "session=1", "x-forwarded-for": "10.0.0.2", "signature": "hb=:x:"}
        return buoy.Asked("a" * 32, "POST", path, query, headers, b"hi")

    me = made()
    async with echo.app_client(inner) as http:
        # Through a buoy the server is its network key alone.
        well_known = buoy.Asked("a" * 32, "GET", "/.well-known/humpback", "", {}, b"")
        itself = await echo.serving(http, me)(well_known)
        assert json.loads(itself.body) == {
            "humpback": __version__,
            "key": signing.b64(me.public),
            "key_id": me.id,
            "supports": ["buoy", "open"],
        }
        # Only humpback.network's routes, which answer as the network key, are handed on:
        # never what paired servers ask, which answers as the server's own key.
        serve = echo.serving(http, me)
        assert (await serve(asked("/federation/hello"))).status == 404
        assert (await serve(asked("/federation/figures"))).status == 404
        got = await serve(asked("/federation/open/meet", "x=1"))
        assert got.status == 200
        assert json.loads(got.body) == {
            "from": "buoy",
            "cookie": None,
            "forwarded": None,
            "signed": "hb=:x:",
            "query": "x=1",
            "body": "hi",
        }
        assert (await serve(asked("/api/me"))).status == 404
        assert (await serve(asked("/federation/open/../play/abc"))).status == 404
        assert (await serve(asked("/federation/open/../../api/me"))).status == 404
        everything = echo.serving(http, me, routes=("/federation/",))
        assert (await everything(asked("/federation/play/abc"))).status == 404


def test_the_rounds_are_the_echo_containers_alone() -> None:
    from humpback import echo_jobs, worker

    assert echo_jobs.open_network_round.queue == echo_jobs.ECHO
    others = worker.queues()
    assert echo_jobs.ECHO not in others and "maintenance" in others


async def test_the_buoy_is_connected_to_only_while_the_server_takes_part() -> None:
    from humpback import echo

    stop, taking_part, looked = asyncio.Event(), [False, True, True, False, True], 0
    connected: list[int] = []

    async def on() -> bool:
        nonlocal looked
        looked += 1
        if looked > len(taking_part):
            stop.set()
            return False
        return taking_part[looked - 1]

    async def linked(off: asyncio.Event) -> None:
        connected.append(looked)
        await off.wait()

    await asyncio.wait_for(echo.while_on(stop, on, linked, every=0.01), 5)
    # Off, then on for two looks (one connection), off, on again (another), then stopped.
    assert connected == [2, 5]


async def test_the_admin_is_told_when_the_network_container_isnt_running(app: FastAPI) -> None:
    from humpback.db.models.base import utcnow
    from humpback.federation import open_network

    now = utcnow()
    async with get_sessionmaker()() as db:
        assert not await open_network.container_running(db, now)
        await open_network.container_seen(db, now - dt.timedelta(minutes=1))
        assert await open_network.container_running(db, now)
        assert not await open_network.container_running(db, now + open_network.CONTAINER_GONE)
        await db.rollback()


@pytest.mark.parametrize("given", [True, False], ids=["address given", "introduced"])
async def test_a_server_takes_part_through_the_buoy_by_its_network_key_alone(
    app: FastAPI, plex: FakePlex, given: bool
) -> None:
    """Another server through the buoy, at the address an admin gives, or introduced by the
    buoy when there's nobody else to ask."""
    import random

    from humpback.federation import open_network
    from tests.test_federation import URL, _paired
    from tests.test_open_network import MEET, Other, _me, _on

    owner, _, _ = await _paired(app, plex)
    await _on(through_buoy=True)
    me = await _me()
    settings = get_settings()
    assert settings.buoy_url is not None
    # Through the buoy, its address and name aren't tied to its network key anywhere.
    said = (await owner.get("/.well-known/humpback")).json()
    assert "open" not in said["supports"] and "network" not in said

    # Another server reached only through the buoy, answering what comes through it.
    hub, other = Hub(), Other("Far")
    bodies: list[dict[str, object]] = []

    async def serve(asked: buoy.Asked) -> buoy.Answer:
        if asked.path == "/.well-known/humpback":  # (as page 12 has it)
            return buoy.Answer(200, {"content-type": "application/json"}, json.dumps({
                "humpback": "1", "key": signing.b64(keys._raw(other.private)[1]),
                "key_id": other.id, "supports": ["buoy", "open"],
            }).encode())  # fmt: skip
        if asked.path == MEET:
            bodies.append(json.loads(asked.body))
        query = f"?{asked.query}" if asked.query else ""
        got = other.handle(
            httpx.Request(
                asked.method, f"https://far.example{asked.path}{query}",
                headers=asked.headers, content=asked.body,
            )
        )  # fmt: skip
        return buoy.Answer(got.status_code, dict(got.headers), got.content)

    far_key = made()
    far_key = NetworkKey(
        other.private, keys._raw(other.private)[1], None, box=far_key.box,
        box_public=far_key.box_public,
        box_signature=other.private.sign(keys.BOX_SIGNED + far_key.box_public),
    )  # fmt: skip
    far = buoy.Link(settings.buoy_url, far_key, serve, connect=hub.connect)
    here = buoy.Link(settings.buoy_url, me, pong, connect=hub.connect)
    for link in (far, here):
        await link.connect()
    tasks = [asyncio.create_task(link.listen()) for link in (far, here)]
    try:
        # The admin gives its buoy address: the web app can't reach the buoy, so the network
        # container looks it up at its next round.
        at = buoy.address(settings.buoy_url, other.id)
        if given:
            put = await owner.post(f"{URL}/open/servers", json={"address": at}, headers=CSRF)
            assert put.status_code == 200, put.text
            assert put.json()["waiting"]["addresses"] == [at]
        buoy.connected = here
        async with get_sessionmaker()() as db, open_network.client() as http:
            await open_network.round_(db, http, settings, me, random.Random(1))  # noqa: S311
            await db.commit()
    finally:
        buoy.connected = None
        for task in tasks:
            task.cancel()
    seen = (await owner.get(f"{URL}/open")).json()
    assert seen["waiting"] == {"addresses": [], "blocks": [], "problem": None}
    assert seen["buoy_address"] == buoy.address(settings.buoy_url, me.id)  # (for giving out)
    (row,) = seen["servers"]
    assert (row["key_id"], row["address"], row["name"]) == (other.id, at, other.id[:12])
    async with get_sessionmaker()() as db:
        kept = await db.get(OpenServer, other.id)
        assert kept is not None and kept.buoy_group == "0123456789abcdef"
    # It met it, saying of itself only its buoy address and network key: no name.
    assert other.met == 1
    assert bodies[0] == {
        "address": buoy.address(settings.buoy_url, me.id),
        "key": signing.b64(me.public),
    }


async def test_servers_through_an_buoy_are_told_apart_by_the_buoys_groups() -> None:
    from humpback.federation import standing

    def at(key: str, group: str | None) -> OpenServer:
        return OpenServer(
            key_id=key * 32, public_key="", name=key, address=f"buoy://buoy.example/{key * 32}",
            buoy_group=group,
        )  # fmt: skip

    servers = [at("a", "g1"), at("b", "g1"), at("c", "g2"), at("d", None)]
    found = await standing.unrelated(servers)
    # One group for the first two (one network), the buoy's name counting for nothing.
    assert found["a" * 32] == found["b" * 32] != found["c" * 32]
    assert found["d" * 32] is None
    assert standing.site_of(f"buoy://buoy.example/{'a' * 32}") is None


async def test_the_echo_serves_the_networks_routes_alone() -> None:
    from humpback import echo_app
    from humpback.config import get_settings

    app = echo_app.create(get_settings())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://e") as c:
        # (The network's route is there, for another method; nothing else is.)
        assert (await c.get("/federation/open/meet")).status_code == 405
        for elsewhere in ("/api/me", "/federation/hello", "/api/federation", "/"):
            assert (await c.get(elsewhere)).status_code == 404
