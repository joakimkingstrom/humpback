"""Buoys: reaching servers that have no address of their own, and being reached without
one (spec page 12, humpback-network's `buoy/`).

A server connects out to a buoy with a WebSocket, signed with its network key
(humpback.federation.keys.network), and the buoy passes messages between the servers
connected to it. Everything said through it is sealed with HPKE to the other server's box
key, so the buoy sees which keys talk, how much and when, never what is said.

- **Asking** (`Link.ask`): a request signed as any other (humpback.federation.signing),
  sealed to the server it's for, and its answer opened. `Transport` lets the network's
  code ask through a buoy as it asks anywhere: `buoy://<key id>/federation/…`.
- **Answering**: a sealed request is opened and given to `serve` (the echo container
  hands it to the app's own routes), and the answer is sealed back to the asker.
- **Looking up**: a server's keys come from the buoy, but are checked here: the key must
  hash to its key id, and the box key must be signed by it, so the buoy can't put a key of
  its own in between.

Never music or images: what may be asked is what servers ask each other anyway.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import random
import re
import secrets
import struct
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

from humpback.federation import signing
from humpback.federation.keys import NetworkKey, box_signed

log = logging.getLogger(__name__)

TO = "buoy"  # `Humpback-To` when connecting: the buoy has no key of its own
REQUEST, ANSWER = 1, 2
HEAD = 21  # kind (1), key id (16), number (4)
INFO = b"humpback-echo:"
MOST_SEALED = 8 * 1024 * 1024
ASK_TIMEOUT = 60.0
LOOK_TIMEOUT = 10.0
SCHEME = "buoy"
KEY_ID = re.compile(r"^[0-9a-f]{32}$")
BUOY_ADDRESS = re.compile(r"^buoy://([A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?)/([0-9a-f]{32})$")
SUITE = hpke.Suite(hpke.KEM.X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.CHACHA20_POLY1305)


class BuoyError(Exception):
    """Something couldn't be said through the buoy (why, in words)."""


# --- messages ---------------------------------------------------------------------------------


def head(kind: int, key_id: str, number: int) -> bytes:
    return struct.pack(">B16sI", kind, bytes.fromhex(key_id), number)


def seal(plain: bytes, box_public: bytes, kind: int, to: str, number: int) -> bytes:
    """A message for the buoy: its head (to whom) and what's said, sealed to `box_public`."""
    first = head(kind, to, number)
    return first + SUITE.encrypt(
        plain, X25519PublicKey.from_public_bytes(box_public), info=INFO + first
    )


@dataclass(frozen=True)
class Opened:
    kind: int
    sender: str  # the key id the buoy says it's from
    number: int
    plain: bytes


def open_(message: bytes, box: X25519PrivateKey, me: str) -> Opened:
    """A message from the buoy, opened with this server's box key. BuoyError when it isn't
    one, or wasn't sealed for this server (and that number, and kind)."""
    if len(message) < HEAD or len(message) > HEAD + MOST_SEALED + 64:
        raise BuoyError("not a message")
    kind, sender, number = struct.unpack(">B16sI", message[:HEAD])
    if kind not in (REQUEST, ANSWER):
        raise BuoyError("not a message")
    try:
        plain = SUITE.decrypt(message[HEAD:], box, info=INFO + head(kind, me, number))
    except Exception as exc:  # a wrong key, or a message that was changed
        raise BuoyError("couldn't be opened") from exc
    return Opened(kind, sender.hex(), number, plain)


def request_body(method: str, path: str, query: str, headers: dict[str, str], body: bytes) -> bytes:
    return json.dumps(
        {
            "method": method,
            "path": path,
            "query": query,
            "headers": headers,
            "body": base64.b64encode(body).decode() if body else None,
        },
        separators=(",", ":"),
    ).encode()


def answer_body(status: int, headers: dict[str, str], body: bytes) -> bytes:
    return json.dumps(
        {
            "status": status,
            "headers": headers,
            "body": base64.b64encode(body).decode() if body else None,
        },
        separators=(",", ":"),
    ).encode()


def _unbody(value: Any) -> bytes:
    if value is None:
        return b""
    if not isinstance(value, str):
        raise BuoyError("not a body")
    try:
        return base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise BuoyError("not a body") from exc


def _headers(value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise BuoyError("not headers")
    return {k.lower(): v for k, v in value.items()}


@dataclass(frozen=True)
class Asked:
    """A request that came through the buoy, opened."""

    sender: str
    method: str
    path: str
    query: str
    headers: dict[str, str]
    body: bytes


@dataclass(frozen=True)
class Answer:
    status: int
    headers: dict[str, str]
    body: bytes


def read_request(sender: str, plain: bytes) -> Asked:
    try:
        given = json.loads(plain)
    except ValueError as exc:
        raise BuoyError("not a request") from exc
    if not isinstance(given, dict):
        raise BuoyError("not a request")
    method, path, query = given.get("method"), given.get("path"), given.get("query") or ""
    if not isinstance(method, str) or not isinstance(path, str) or not isinstance(query, str):
        raise BuoyError("not a request")
    return Asked(
        sender,
        method.upper(),
        path,
        query,
        _headers(given.get("headers")),
        _unbody(given.get("body")),
    )


def read_answer(plain: bytes) -> Answer:
    try:
        given = json.loads(plain)
    except ValueError as exc:
        raise BuoyError("not an answer") from exc
    if not isinstance(given, dict) or not isinstance(given.get("status"), int):
        raise BuoyError("not an answer")
    return Answer(given["status"], _headers(given.get("headers") or {}), _unbody(given.get("body")))


# --- the connection ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Found:
    """A server connected to the buoy, its keys checked here."""

    key_id: str
    public: bytes
    box_public: bytes
    group: str | None = None  # the network it connects from, as the buoy tells it apart


class Socket(Protocol):
    async def send(self, message: str | bytes) -> None: ...
    async def recv(self) -> str | bytes: ...
    async def close(self) -> None: ...


Connect = Callable[[str, dict[str, str]], Awaitable[Socket]]
Serve = Callable[[Asked], Awaitable[Answer]]


async def _websocket(url: str, headers: dict[str, str]) -> Socket:
    import websockets

    return await websockets.connect(
        url, additional_headers=headers, max_size=HEAD + MOST_SEALED + 1024, open_timeout=20
    )


def connecting_headers(me: NetworkKey, url: str) -> dict[str, str]:
    """The connecting request's headers: signed with the network key, its public key and
    its signed box key along, and asking to be introduced to others (the echo container is
    only connected while this server takes part)."""
    parts = urlsplit(url)
    return {
        **signing.sign(
            me.private, me.id, method="GET", path=parts.path or "/", query=parts.query, to=TO
        ),
        "humpback-key": signing.b64(me.public),
        "humpback-box-key": signing.b64(me.box_public),
        "humpback-box-signature": signing.b64(me.box_signature),
        "humpback-open": "1",
    }


class Link:
    """This server's connection to a buoy: asking through it, and answering what comes."""

    def __init__(
        self, url: str, me: NetworkKey, serve: Serve, connect: Connect = _websocket
    ) -> None:
        assert me.box is not None
        self.url, self.me, self.serve, self._connect = url, me, serve, connect
        self.socket: Socket | None = None
        self.hello: dict[str, Any] | None = None
        self.connected = asyncio.Event()
        self._number = secrets.randbelow(1 << 32)
        self._asked: dict[tuple[str, int], asyncio.Future[Answer]] = {}
        self._looked: dict[str, asyncio.Future[Found | None]] = {}
        self._introduced: asyncio.Future[list[Found]] | None = None
        self._known: dict[str, Found] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    # Connecting, and staying connected.

    async def connect(self) -> None:
        self.socket = await self._connect(self.url, connecting_headers(self.me, self.url))
        first = await self.socket.recv()
        try:
            hello = json.loads(first)["hello"] if isinstance(first, str) else None
        except ValueError, KeyError, TypeError:
            hello = None
        if not isinstance(hello, dict) or hello.get("key_id") != self.me.id:
            await self.socket.close()
            self.socket = None
            raise BuoyError("the buoy didn't say hello")
        self.hello = hello
        self.connected.set()

    async def listen(self) -> None:
        """Reads what the buoy passes on until the connection ends."""
        assert self.socket is not None
        try:
            while True:
                message = await self.socket.recv()
                if isinstance(message, str):
                    self._said(message)
                else:
                    self._message(bytes(message))
        finally:
            self.connected.clear()
            self.socket = None
            self._known.clear()
            pending: list[asyncio.Future[Any]] = [*self._asked.values(), *self._looked.values()]
            if self._introduced is not None:
                pending.append(self._introduced)
                self._introduced = None
            for waiting in pending:
                if not waiting.done():
                    waiting.set_exception(BuoyError("the buoy went away"))
            self._asked.clear()
            self._looked.clear()

    async def run(self, stop: asyncio.Event) -> None:
        """Connected until `stop`, connecting again after a wait that grows (up to ten
        minutes) when the buoy can't be reached."""
        wait = 5.0
        while not stop.is_set():
            try:
                await self.connect()
                log.info("buoy: connected to %s", urlsplit(self.url).hostname)
                wait = 5.0
                listening = asyncio.create_task(self.listen())
                stopping = asyncio.create_task(stop.wait())
                await asyncio.wait({listening, stopping}, return_when=asyncio.FIRST_COMPLETED)
                stopping.cancel()
                if stop.is_set():
                    await self.close()
                    listening.cancel()
                    return
            except Exception as exc:  # unreachable, refused, or the connection broke
                log.info("buoy: %s; trying again in %d s", exc, wait)
            try:
                await asyncio.wait_for(stop.wait(), timeout=wait * random.uniform(0.8, 1.2))  # noqa: S311
            except TimeoutError:
                pass
            wait = min(wait * 2, 600.0)

    async def close(self) -> None:
        if self.socket is not None:
            await self.socket.close()

    # Asking.

    async def look(self, key_id: str) -> Found | None:
        """A server connected to the buoy, its keys checked; None when it isn't there."""
        if key_id in self._known:
            return self._known[key_id]
        if self.socket is None:
            raise BuoyError("not connected to the buoy")
        waiting = self._looked.get(key_id)
        if waiting is None:
            waiting = self._looked[key_id] = asyncio.get_running_loop().create_future()
            await self.socket.send(json.dumps({"look": key_id}))
        return await asyncio.wait_for(asyncio.shield(waiting), LOOK_TIMEOUT)

    async def introduce(self) -> list[Found]:
        """Up to three servers that take part, as the buoy introduces them, their keys
        checked; picked again each time (spec page 12)."""
        if self.socket is None:
            raise BuoyError("not connected to the buoy")
        if self._introduced is None:
            self._introduced = asyncio.get_running_loop().create_future()
            await self.socket.send(json.dumps({"introduce": {}}))
        return await asyncio.wait_for(asyncio.shield(self._introduced), LOOK_TIMEOUT)

    async def ask(
        self, key_id: str, method: str, path: str, query: str, headers: dict[str, str], body: bytes
    ) -> Answer:
        """Asks a server through the buoy: the request goes sealed, the answer comes back
        opened. BuoyError when it can't be."""
        found = await self.look(key_id)
        if found is None:
            raise BuoyError("that server isn't at the buoy")
        assert self.socket is not None
        self._number = (self._number + 1) % (1 << 32)
        number = self._number
        waiting: asyncio.Future[Answer] = asyncio.get_running_loop().create_future()
        self._asked[(key_id, number)] = waiting
        try:
            plain = request_body(method, path, query, headers, body)
            if len(plain) > MOST_SEALED:
                raise BuoyError("too large to ask through the buoy")
            await self.socket.send(seal(plain, found.box_public, REQUEST, key_id, number))
            return await asyncio.wait_for(waiting, ASK_TIMEOUT)
        except TimeoutError as exc:
            raise BuoyError("no answer through the buoy") from exc
        finally:
            self._asked.pop((key_id, number), None)

    # What comes in.

    def _said(self, text: str) -> None:
        try:
            said = json.loads(text)
        except ValueError:
            return
        if not isinstance(said, dict):
            return
        if isinstance(found := said.get("found"), dict):
            key_id = str(found.get("key_id"))
            checked = self._check(found)
            waiting = self._looked.pop(key_id, None)
            if waiting is not None and not waiting.done():
                if checked is not None:
                    waiting.set_result(checked)
                else:
                    waiting.set_exception(BuoyError("the buoy gave keys that don't hold together"))
        elif isinstance(introduced := said.get("introduced"), list):
            # (one whose keys don't hold together is left out)
            met = [c for one in introduced[:3] if isinstance(one, dict) if (c := self._check(one))]
            waiting_for, self._introduced = self._introduced, None
            if waiting_for is not None and not waiting_for.done():
                waiting_for.set_result([one for one in met if one.key_id != self.me.id])
        elif isinstance(away := said.get("away"), str):
            self._known.pop(away, None)
            waiting = self._looked.pop(away, None)
            if waiting is not None and not waiting.done():
                waiting.set_result(None)
        elif isinstance(refused := said.get("refused"), dict):
            why = str(refused.get("why"))
            to, number = refused.get("to"), refused.get("id")
            asked = self._asked.get((str(to), number)) if isinstance(number, int) else None
            if asked is not None and not asked.done():
                asked.set_exception(BuoyError(f"the buoy refused it: {why}"))
            if why == "away" and isinstance(to, str):
                self._known.pop(to, None)
            looked = self._looked.pop(str(to), None) if number is None else None
            if looked is not None and not looked.done():
                looked.set_exception(BuoyError(f"the buoy refused it: {why}"))
            if to is None and number is None and self._introduced is not None:
                waiting_for, self._introduced = self._introduced, None
                if not waiting_for.done():
                    waiting_for.set_exception(BuoyError(f"the buoy refused it: {why}"))

    def _check(self, found: dict[str, Any]) -> Found | None:
        """A server as the buoy gave it, kept when its keys hold together: its key hashes
        to its key id, and its box key is signed by it."""
        key_id = str(found.get("key_id"))
        try:
            public, box = signing.unb64(str(found["key"])), signing.unb64(str(found["box"]))
            signature = signing.unb64(str(found["box_signature"]))
        except KeyError, signing.BadSignature:
            return None
        if signing.key_id(public) != key_id or not box_signed(public, box, signature):
            return None
        group = found.get("group")
        group = group if isinstance(group, str) and len(group) <= 64 else None
        self._known[key_id] = Found(key_id, public, box, group)
        return self._known[key_id]

    def _message(self, message: bytes) -> None:
        assert self.me.box is not None
        try:
            opened = open_(message, self.me.box, self.me.id)
        except BuoyError:
            return  # (nothing to say to whoever sent it: it may not be who the buoy says)
        if opened.kind == ANSWER:
            waiting = self._asked.get((opened.sender, opened.number))
            if waiting is not None and not waiting.done():
                try:
                    waiting.set_result(read_answer(opened.plain))
                except BuoyError as exc:
                    waiting.set_exception(exc)
            return
        task = asyncio.create_task(self._answer(opened))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _answer(self, opened: Opened) -> None:
        try:
            asked = read_request(opened.sender, opened.plain)
            answer = await self.serve(asked)
        except BuoyError:
            answer = Answer(
                400, {"content-type": "application/json"}, b'{"detail":"Not a request."}'
            )
        except Exception:
            log.exception("buoy: answering a request")
            answer = Answer(
                500, {"content-type": "application/json"}, b'{"detail":"Something went wrong."}'
            )
        try:
            found = await self.look(opened.sender)
            if found is None or self.socket is None:
                return
            plain = answer_body(answer.status, answer.headers, answer.body)
            if len(plain) > MOST_SEALED:
                plain = answer_body(
                    507, {"content-type": "application/json"}, b'{"detail":"Too large."}'
                )
            await self.socket.send(
                seal(plain, found.box_public, ANSWER, opened.sender, opened.number)
            )
        except Exception as exc:  # gone, or the connection broke
            log.info("buoy: an answer couldn't go back: %s", exc)


# --- asking as anywhere else -------------------------------------------------------------------


# The link this process has to its buoy, while it has one (the echo container's): what
# humpback.network's requests to buoy addresses go through.
connected: Link | None = None


def address(buoy_url: str, key_id: str) -> str:
    """How a server reached through a buoy is written where an address goes:
    `buoy://<the buoy's host>/<its network key id>` (spec page 7)."""
    return f"{SCHEME}://{urlsplit(buoy_url).netloc.lower()}/{key_id}"


def where(address: str) -> tuple[str, str] | None:
    """A buoy address read: (the buoy's host, the key id); None when it isn't one."""
    found = BUOY_ADDRESS.match(address)
    return (found[1].lower(), found[2]) if found else None


def is_buoy(address: str) -> bool:
    return address.startswith(f"{SCHEME}://")


class Transport(httpx.AsyncBaseTransport):
    """httpx requests to buoy addresses (`buoy://<the buoy's host>/<key id>/…`) go through
    the link, when it's to that buoy; anything else to `other`."""

    def __init__(self, link: Link, other: httpx.AsyncBaseTransport | None = None) -> None:
        self.link, self.other = link, other

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.scheme != SCHEME:
            if self.other is None:
                raise httpx.UnsupportedProtocol(f"only {SCHEME}:// here")
            return await self.other.handle_async_request(request)
        host, _, rest = str(request.url).removeprefix(f"{SCHEME}://").partition("/")
        key_id, _, rest = rest.partition("/")
        if host.lower() != urlsplit(self.link.url).netloc.lower() or not KEY_ID.match(key_id):
            raise httpx.ConnectError("not at the buoy this server uses", request=request)
        path = "/" + rest.partition("?")[0]
        body = await request.aread()
        headers = {
            k.decode().lower(): v.decode()
            for k, v in request.headers.raw
            if k.lower() not in (b"host", b"content-length", b"connection", b"accept-encoding")
        }
        try:
            answer = await self.link.ask(
                key_id,
                request.method,
                path,
                request.url.query.decode(),
                headers,
                body,
            )
        except BuoyError as exc:
            raise httpx.ConnectError(str(exc), request=request) from exc
        return httpx.Response(
            answer.status, headers=answer.headers, content=answer.body, request=request
        )

    async def aclose(self) -> None:
        if self.other is not None:
            await self.other.aclose()
