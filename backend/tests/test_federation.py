"""Servers working together: keys, pairing by an invite link, signed requests, revoking,
changing a key, and a limit per pairing. The other server ("Away") is played here: it has a
key of its own, signs what it asks of the app, and checks what the app asks of it."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI

from humpback.federation import keys, signing
from humpback.federation.signing import BadSignature, b64, key_id, unb64
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library, signed_in

pytestmark = pytest.mark.db
URL = "/api/federation"
HOME = "http://testserver"


def _public(private: Ed25519PrivateKey) -> bytes:
    return private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )


class Away:
    """Another Humpback server, as the app meets it."""

    address = "https://away.example"

    def __init__(self, app_client: httpx.AsyncClient, plex: FakePlex) -> None:
        self.client = app_client
        self.private = Ed25519PrivateKey.generate()
        self.previous: dict[str, str] | None = None
        self.home: bytes | None = None  # the app's key, once paired
        self.token = "an-invite-token-of-aways-own-1234"
        self.asked: list[tuple[str, str, Any]] = []  # what the app asked: method, path, body
        self.knows_home = True
        router = plex.router
        router.get(f"{self.address}/.well-known/humpback").mock(side_effect=self._describe)
        router.post(f"{self.address}/federation/pair").mock(side_effect=self._pair)
        router.get(f"{self.address}/federation/hello").mock(side_effect=self._signed)
        router.delete(f"{self.address}/federation/pairing").mock(side_effect=self._signed)
        router.post(f"{self.address}/federation/key").mock(side_effect=self._signed)
        router.post(f"{self.address}/federation/shares/changed").mock(side_effect=self._signed)
        # Who's there: shown when `shows` (as its admin chose), and asked about by name.
        self.people = ["anna", "Bob", "carl"]
        self.shows = False
        router.get(f"{self.address}/federation/people").mock(side_effect=self._signed)
        router.get(f"{self.address}/federation/people/known").mock(side_effect=self._signed)
        # What it has on offer, asked every hour.
        self.offer: dict[str, Any] = {"analysis": 97462, "said": 1200, "gigs": None}
        router.get(f"{self.address}/federation/offer").mock(side_effect=self._signed)

    @property
    def id(self) -> str:
        return key_id(_public(self.private))

    @property
    def link(self) -> str:
        return f"{self.address}/pair/{self.token}.{self.id}"

    # --- what it asks of the app ---

    def headers(self, method: str, path: str, body: bytes = b"", **more: Any) -> dict[str, str]:
        assert self.home is not None
        to = more.pop("to", key_id(self.home))
        return signing.sign(
            more.pop("private", self.private),
            more.pop("signer", self.id),
            method=method,
            path=path,
            body=body,
            to=to,
            **more,
        )

    async def ask(self, method: str, path: str, payload: Any = None, **more: Any) -> httpx.Response:
        body = json.dumps(payload).encode() if payload is not None else b""
        headers = self.headers(method, path, body, **more)
        return await self.client.request(method, path, content=body or None, headers=headers)

    async def pair_with(self, link: str) -> httpx.Response:
        """Use a link the app made, as a real server would."""
        token, named = link.rsplit("/pair/", 1)[1].split(".")
        said = (await self.client.get("/.well-known/humpback")).json()
        assert said["key_id"] == named == key_id(unb64(said["key"]))
        self.home = unb64(said["key"])
        return await self.ask(
            "POST",
            "/federation/pair",
            {
                "token": token,
                "name": "Away",
                "address": self.address,
                "key": b64(_public(self.private)),
            },
        )

    # --- what the app asks of it ---

    def _describe(self, request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "name": "Away",
                "address": self.address,
                "key": b64(_public(self.private)),
                "key_id": self.id,
                "previous": self.previous,
            },
        )

    def _read(self, request: httpx.Request, public: bytes) -> None:
        signed = signing.read(
            method=request.method,
            path=request.url.path,
            query=request.url.query.decode(),
            body=request.content,
            headers={k.lower(): v for k, v in request.headers.items()},
            me=self.id,
        )
        assert signed.signer == key_id(public)
        signed.check(public)

    def _pair(self, request: httpx.Request) -> httpx.Response:
        said = json.loads(request.content)
        self._read(request, unb64(said["key"]))  # (signed with the key it brings)
        if said["token"] != self.token:
            return httpx.Response(403, json={"detail": "That link has been used."})
        self.home = unb64(said["key"])
        self.asked.append(("POST", "/federation/pair", said))
        return httpx.Response(200, json={"name": "Away", "key_id": self.id})

    def _signed(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        if not self.knows_home:
            return httpx.Response(401, json={"detail": "Not a server this one is paired with"})
        assert self.home is not None
        self._read(request, self.home)
        self.asked.append((request.method, request.url.path, body))
        if request.url.path.endswith("/hello"):
            return httpx.Response(200, json={"name": "Away", "you": "Home", "may": []})
        if request.url.path.endswith("/people"):
            if not self.shows:
                return httpx.Response(403, json={"detail": "This server doesn't show who's here"})
            return httpx.Response(200, json={"people": self.people})
        if request.url.path.endswith("/offer"):
            return httpx.Response(200, json=self.offer)
        if request.url.path.endswith("/people/known"):
            name = request.url.params["name"].strip().lower()
            return httpx.Response(200, json={"known": name in {p.lower() for p in self.people}})
        if request.url.path.endswith("/key"):
            assert keys.follows(self.home, unb64(body["key"]), body["proof"])
            self.home = unb64(body["key"])
        return httpx.Response(204)


async def _paired(app: FastAPI, plex: FakePlex) -> tuple[httpx.AsyncClient, Away, int]:
    """The app's admin, Away, and the pairing's id: Away used a link made here."""
    owner, _ = await owner_with_own_library(app)
    away = Away(owner, plex)
    made = await owner.post(f"{URL}/invites", json={"note": "For Away"}, headers=CSRF)
    assert made.status_code == 201, made.text
    assert (await away.pair_with(made.json()["link"])).status_code == 200
    (peer,) = (await owner.get(URL)).json()["peers"]
    return owner, away, peer["id"]


async def test_a_server_says_who_it_is(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await owner_with_own_library(app)
    said = (await owner.get("/.well-known/humpback")).json()
    assert said["name"] == "owner's Humpback" and said["address"] == HOME
    assert len(unb64(said["key"])) == 32 and said["key_id"] == key_id(unb64(said["key"]))
    assert said["previous"] is None
    # The same key every time; the admin sees it too, and names the server.
    assert (await owner.get("/.well-known/humpback")).json()["key"] == said["key"]
    put = await owner.put(f"{URL}/name", json={"name": "Home"}, headers=CSRF)
    assert put.status_code == 204
    mine = (await owner.get(URL)).json()
    assert (mine["name"], mine["key_id"], mine["peers"]) == ("Home", said["key_id"], [])
    assert mine["reachable"] is False  # (http: fine on a tailnet, not for the open internet)


async def test_pairing_with_a_link_made_here_and_signed_requests(
    app: FastAPI, plex: FakePlex
) -> None:
    owner, _ = await owner_with_own_library(app)
    away = Away(owner, plex)
    made = (await owner.post(f"{URL}/invites", json={"note": "For Away"}, headers=CSRF)).json()
    link = made["link"]
    assert link.startswith(f"{HOME}/pair/")
    (waiting,) = (await owner.get(URL)).json()["invites"]
    assert (waiting["note"], waiting["link"]) == ("For Away", None)  # (the link is shown once)

    # A wrong token gets nowhere; the right one pairs, once.
    wrong = link.replace("/pair/", "/pair/x")
    assert (await away.pair_with(wrong)).status_code == 403
    assert (await away.pair_with(link)).status_code == 200
    assert (await away.pair_with(link)).status_code == 403
    mine = (await owner.get(URL)).json()
    assert mine["invites"] == []
    (peer,) = mine["peers"]
    assert (peer["name"], peer["address"], peer["key_id"], peer["invited"]) == (
        "Away", away.address, away.id, True
    )  # fmt: skip

    # Signed, it's known; and for one of its people, what they may do here.
    got = await away.ask("GET", "/federation/hello")
    assert got.status_code == 200, got.text
    assert got.json() == {"name": "owner's Humpback", "you": "Away", "person": None, "may": []}
    grant = await owner.post(
        f"{URL}/pairings/{peer['id']}/grants",
        json={"person": "anna"},
        headers=CSRF,
    )
    assert grant.status_code == 201, grant.text
    for_anna = await away.ask("GET", "/federation/hello", person="anna")
    assert for_anna.json()["person"] == "anna" and for_anna.json()["may"] == ["library"]
    assert (await away.ask("GET", "/federation/hello", person="bo")).json()["may"] == []
    gone = await owner.delete(
        f"{URL}/pairings/{peer['id']}/grants/{grant.json()['id']}", headers=CSRF
    )
    assert gone.status_code == 204
    assert (await away.ask("GET", "/federation/hello", person="anna")).json()["may"] == []

    # What isn't believed: unsigned; the same request again; one signed for another path, or
    # for another server; an old one; one signed by a key this server doesn't know; a person
    # slipped in after signing.
    path = "/federation/hello"
    assert (await owner.get(path)).status_code == 401
    once = away.headers("GET", path)
    assert (await owner.get(path, headers=once)).status_code == 200
    assert (await owner.get(path, headers=once)).status_code == 401
    elsewhere = away.headers("GET", "/federation/other")
    assert (await owner.get(path, headers=elsewhere)).status_code == 401
    assert (await away.ask("GET", path, to="0" * 32)).status_code == 401
    assert (await away.ask("GET", path, now=1_000_000_000)).status_code == 401
    stranger = Ed25519PrivateKey.generate()
    unknown = await away.ask("GET", path, private=stranger, signer=key_id(_public(stranger)))
    assert unknown.status_code == 401
    forged = await away.ask("GET", path, private=stranger)  # (Away's id, someone else's key)
    assert forged.status_code == 401
    slipped = {**away.headers("GET", path), "humpback-on-behalf-of": "anna"}
    assert (await owner.get(path, headers=slipped)).status_code == 401
    queried = await owner.get(path, params={"x": "1"}, headers=away.headers("GET", path))
    assert queried.status_code == 401


async def test_revoking_is_instant(app: FastAPI, plex: FakePlex) -> None:
    owner, away, peer_id = await _paired(app, plex)
    assert (await away.ask("GET", "/federation/hello")).status_code == 200

    ended = await owner.delete(f"{URL}/pairings/{peer_id}", headers=CSRF)
    assert ended.status_code == 204
    # Away was told (signed), and nothing it signs is believed from this moment.
    assert away.asked[-1][:2] == ("DELETE", "/federation/pairing")
    assert (await away.ask("GET", "/federation/hello")).status_code == 401
    assert (await owner.get(URL)).json()["peers"] == []

    async def ended_notes() -> list[dict[str, Any]]:
        items = (await owner.get("/api/notifications")).json()["items"]
        return [n for n in items if n["title"].endswith("ended the pairing")]

    assert await ended_notes() == []  # (ended here: nothing to tell)

    # The other way round: Away ends it, and it's ended here, and the admins are told.
    owner2_link = (await owner.post(f"{URL}/invites", json={}, headers=CSRF)).json()["link"]
    assert (await away.pair_with(owner2_link)).status_code == 200
    (paired,) = (await owner.get(URL)).json()["peers"]
    assert (await away.ask("DELETE", "/federation/pairing")).status_code == 204
    assert (await owner.get(URL)).json()["peers"] == []
    assert (await away.ask("GET", "/federation/hello")).status_code == 401
    (note,) = await ended_notes()
    assert note["title"] == f"{paired['name']} ended the pairing"
    assert (note["level"], note["instance"], note["link"]) == (
        "warning", True, "/settings/common/network/general",
    )  # fmt: skip


async def test_pairing_with_another_servers_link(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await owner_with_own_library(app)
    away = Away(owner, plex)

    async def pair(link: str) -> httpx.Response:
        return await owner.post(f"{URL}/pairings", json={"link": link}, headers=CSRF)

    # Not a link; a link naming another key than the server that answers has; a used one.
    assert (await pair("https://away.example/somewhere")).status_code == 422
    other = f"{away.address}/pair/{away.token}.{'0' * 32}"
    refused = await pair(other)
    assert refused.status_code == 422 and "another key" in refused.json()["detail"]
    used = await pair(away.link.replace(away.token, "another-token-that-was-used-0000"))
    assert used.status_code == 422 and used.json()["detail"] == "That link has been used."
    assert (await owner.get(URL)).json()["peers"] == []

    done = await pair(away.link)
    assert done.status_code == 201, done.text
    peer = done.json()
    assert (peer["name"], peer["address"], peer["key_id"], peer["invited"]) == (
        "Away", away.address, away.id, False
    )  # fmt: skip
    # What Away was sent: this server's name, address and key, signed with that key.
    sent = away.asked[-1][2]
    assert (sent["name"], sent["address"]) == ("owner's Humpback", HOME)
    assert key_id(unb64(sent["key"])) == (await owner.get(URL)).json()["key_id"]
    # Its own link is for the other server.
    own = (await owner.post(f"{URL}/invites", json={}, headers=CSRF)).json()["link"]
    assert (await pair(own)).status_code == 422

    # Both ways now: Away's signed requests are believed, and it answers ours.
    assert (await away.ask("GET", "/federation/hello")).status_code == 200
    hello = (await owner.post(f"{URL}/pairings/{peer['id']}/hello", headers=CSRF)).json()
    assert hello == {"ok": True, "detail": "Away knows this server as Home."}
    # Away ends it without a word: the hello says so.
    away.knows_home = False
    hello = (await owner.post(f"{URL}/pairings/{peer['id']}/hello", headers=CSRF)).json()
    assert hello["ok"] is False and "no longer accepts" in hello["detail"]


async def test_a_key_can_be_changed(app: FastAPI, plex: FakePlex) -> None:
    owner, away, peer_id = await _paired(app, plex)
    before = (await owner.get(URL)).json()["key_id"]

    # Ours: Away is told, signed with the key it knows, and the proof is published.
    changed = (await owner.post(f"{URL}/key", headers=CSRF)).json()
    assert changed["key_id"] != before and (changed["told"], changed["missed"]) == (["Away"], [])
    assert away.asked[-1][:2] == ("POST", "/federation/key")
    said = (await owner.get("/.well-known/humpback")).json()
    assert said["key_id"] == changed["key_id"] == key_id(away.home or b"")
    assert said["previous"]["key_id"] == before
    assert (await away.ask("GET", "/federation/hello")).status_code == 200  # (to the new key)

    # Away's, announced: signed with its old key, which then stops being believed.
    old, new = away.private, Ed25519PrivateKey.generate()
    proof = b64(old.sign(keys.PROVES + _public(new)))
    stranger = Ed25519PrivateKey.generate()
    bad = await away.ask("POST", "/federation/key", {"key": b64(_public(stranger)), "proof": proof})
    assert bad.status_code == 400  # (a key the old one didn't sign)
    told = await away.ask("POST", "/federation/key", {"key": b64(_public(new)), "proof": proof})
    assert told.status_code == 204, told.text
    assert (await away.ask("GET", "/federation/hello")).status_code == 401
    away.private = new
    assert (await away.ask("GET", "/federation/hello")).status_code == 200
    (peer,) = (await owner.get(URL)).json()["peers"]
    assert peer["key_id"] == away.id and peer["key_changed_at"] is not None

    # Away's, missed: the hello reads its published key, follows the proof, and goes on.
    newer = Ed25519PrivateKey.generate()
    away.previous = {"key_id": away.id, "proof": b64(new.sign(keys.PROVES + _public(newer)))}
    away.private = newer
    hello = (await owner.post(f"{URL}/pairings/{peer_id}/hello", headers=CSRF)).json()
    assert hello["ok"] is True, hello
    assert (await owner.get(URL)).json()["peers"][0]["key_id"] == away.id
    # A key that doesn't follow from the one known: not taken.
    away.private = Ed25519PrivateKey.generate()
    hello = (await owner.post(f"{URL}/pairings/{peer_id}/hello", headers=CSRF)).json()
    assert hello["ok"] is False and "pair again" in hello["detail"]
    assert (await owner.get(URL)).json()["peers"][0]["key_id"] == key_id(_public(newer))


async def test_a_pairing_has_a_limit(app: FastAPI, plex: FakePlex) -> None:
    owner, away, peer_id = await _paired(app, plex)
    limited = await owner.patch(
        f"{URL}/pairings/{peer_id}", json={"requests_per_hour": 2}, headers=CSRF
    )
    assert limited.json()["requests_per_hour"] == 2
    codes = [(await away.ask("GET", "/federation/hello")).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    await owner.patch(f"{URL}/pairings/{peer_id}", json={"requests_per_hour": 0}, headers=CSRF)
    assert (await away.ask("GET", "/federation/hello")).status_code == 429


async def test_only_admins_pair(app: FastAPI, plex: FakePlex) -> None:

    owner, _ = await owner_with_own_library(app)
    friend = await signed_in(app, "friend", admin=owner)
    assert (await friend.get(URL)).status_code == 403
    assert (await friend.post(f"{URL}/invites", json={}, headers=CSRF)).status_code == 403
    assert (await friend.post(f"{URL}/key", headers=CSRF)).status_code == 403


def test_a_signature_covers_the_body() -> None:
    private = Ed25519PrivateKey.generate()
    public, me = _public(private), "f" * 32
    body = b'{"a": 1}'
    headers = signing.sign(
        private, key_id(public), method="POST", path="/federation/x", body=body, to=me
    )
    read = signing.read(
        method="POST", path="/federation/x", query="", body=body, headers=headers, me=me
    )
    read.check(public)
    with pytest.raises(BadSignature):
        signing.read(
            method="POST", path="/federation/x", query="", body=b'{"a": 2}', headers=headers, me=me
        )
    with pytest.raises(BadSignature):
        signing.read(
            method="POST", path="/federation/x", query="", body=b"", headers=headers, me=me
        )
    with pytest.raises(BadSignature):
        signing.read(
            method="PUT", path="/federation/x", query="", body=body, headers=headers, me=me
        ).check(public)


# --- busy, try later ------------------------------------------------------------------------


async def test_a_refusal_says_when_to_come_back(app: FastAPI, plex: FakePlex) -> None:
    owner, away, peer_id = await _paired(app, plex)
    await owner.patch(f"{URL}/pairings/{peer_id}", json={"requests_per_hour": 1}, headers=CSRF)
    assert (await away.ask("GET", "/federation/hello")).status_code == 200
    refused = await away.ask("GET", "/federation/hello")
    assert refused.status_code == 429
    assert 1 <= int(refused.headers["retry-after"]) <= 3600
    await owner.patch(f"{URL}/pairings/{peer_id}", json={"requests_per_hour": 0}, headers=CSRF)
    assert (await away.ask("GET", "/federation/hello")).headers["retry-after"] == "3600"


def test_a_busy_server_is_left_alone_for_as_long_as_it_said() -> None:
    import datetime as dt

    import httpx

    from humpback.db.models import Peer
    from humpback.db.models.base import utcnow
    from humpback.federation import pairing, rounds

    peer = Peer(name="Away", address="https://away.example", key_id="k", public_key="p")
    assert not pairing.waiting(peer)
    assert not pairing.told_to_wait(peer, httpx.Response(200))
    assert not pairing.told_to_wait(peer, httpx.Response(404))
    assert peer.busy_until is None

    def left() -> float:
        assert peer.busy_until is not None
        return (peer.busy_until - utcnow()).total_seconds()

    assert pairing.told_to_wait(peer, httpx.Response(429, headers={"Retry-After": "600"}))
    assert pairing.waiting(peer) and 590 <= left() <= 901
    # No time given, or one that can't be read: a round.
    assert pairing.told_to_wait(peer, httpx.Response(503))
    assert rounds.ROUND - 10 <= left() <= rounds.ROUND * 1.5 + 1
    assert pairing.told_to_wait(peer, httpx.Response(429, headers={"Retry-After": "soon"}))
    assert left() <= rounds.ROUND * 1.5 + 1
    # Never longer than a day and a half, whatever it says.
    assert pairing.told_to_wait(peer, httpx.Response(429, headers={"Retry-After": "99999999"}))
    assert left() <= pairing.MOST_WAIT * 1.5 + 1
    peer.busy_until = utcnow() - dt.timedelta(seconds=1)
    assert not pairing.waiting(peer)


async def test_what_can_wait_isnt_asked_of_a_busy_server() -> None:
    import datetime as dt

    import httpx

    from humpback.db.models import Peer
    from humpback.db.models.base import utcnow
    from humpback.federation import metadata, shared
    from humpback.federation.pairing import PairingError

    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(429, headers={"Retry-After": "120"})

    key = Ed25519PrivateKey.generate()
    me = keys.OurKey(key, _public(key), None)
    peer = Peer(name="Away", address="https://away.example", key_id="k" * 32, public_key="p")
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        with pytest.raises(PairingError, match="busy"):
            await metadata._ask(http, me, peer, "/federation/claims/summary")
        assert asked == ["/federation/claims/summary"] and peer.busy_until is not None
        # Told once: neither the metadata nor the catalogue is asked for until its time is up.
        with pytest.raises(PairingError, match="busy"):
            await metadata._ask(http, me, peer, "/federation/claims/summary")
        with pytest.raises(PairingError, match="busy"):
            await shared._get(http, me, peer, "/federation/shares")
        assert len(asked) == 1
        peer.busy_until = utcnow() - dt.timedelta(seconds=1)
        with pytest.raises(PairingError, match="busy"):
            await shared._get(http, me, peer, "/federation/shares")
        assert len(asked) == 2
