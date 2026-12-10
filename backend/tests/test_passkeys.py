"""Signing in with a passkey, against an authenticator made for the test (a key pair that
answers as a device would)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any

import cbor2
import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI

from tests.fakes import CSRF, FakePlex
from tests.test_sync import sign_in

ORIGIN = "http://testserver"
HEAD = {**CSRF, "Origin": ORIGIN}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Device:
    """A passkey: one key pair, for one site."""

    def __init__(self, origin: str = ORIGIN, host: str = "testserver") -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id = os.urandom(32)
        self.origin, self.host = origin, host
        self.count = 0

    def _data(self, flags: int, extra: bytes = b"") -> bytes:
        self.count += 1
        site = hashlib.sha256(self.host.encode()).digest()
        return site + bytes([flags]) + self.count.to_bytes(4, "big") + extra

    def _client(self, kind: str, challenge: str) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin}).encode()

    def made(self, options: dict[str, Any]) -> dict[str, Any]:
        numbers = self.key.public_key().public_numbers()
        cose = {
            1: 2,
            3: -7,
            -1: 1,
            -2: numbers.x.to_bytes(32, "big"),
            -3: numbers.y.to_bytes(32, "big"),
        }
        attested = bytes(16) + len(self.id).to_bytes(2, "big") + self.id + cbor2.dumps(cose)
        data = self._data(0x45, attested)  # present, verified, with the new key
        client = self._client("webauthn.create", options["challenge"])
        return {
            "id": _b64(self.id),
            "rawId": _b64(self.id),
            "type": "public-key",
            "response": {
                "clientDataJSON": _b64(client),
                "attestationObject": _b64(
                    cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data})
                ),
            },
        }

    def signed(self, options: dict[str, Any]) -> dict[str, Any]:
        data = self._data(0x05)
        client = self._client("webauthn.get", options["challenge"])
        signature = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {
            "id": _b64(self.id),
            "rawId": _b64(self.id),
            "type": "public-key",
            "response": {
                "clientDataJSON": _b64(client),
                "authenticatorData": _b64(data),
                "signature": _b64(signature),
            },
        }


def _visitor(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=ORIGIN)


async def _sign_in(visitor: httpx.AsyncClient, device: Device) -> httpx.Response:
    options = (await visitor.post("/api/auth/passkeys/login/options", headers=HEAD)).json()
    assert "allowCredentials" not in options or options["allowCredentials"] == []
    return await visitor.post(
        "/api/auth/passkeys/login", json={"credential": device.signed(options)}, headers=HEAD
    )


@pytest.mark.db
async def test_a_passkey_signs_in(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    name = (await owner.get("/api/auth/me")).json()["username"]
    device = Device()

    options = (await owner.post("/api/auth/passkeys/new/options", headers=HEAD)).json()
    assert options["rp"]["id"] == "testserver" and options["user"]["name"] == name
    assert options["authenticatorSelection"]["residentKey"] == "required"
    kept = await owner.post(
        "/api/auth/passkeys/new",
        json={"credential": device.made(options), "name": "My laptop"},
        headers=HEAD,
    )
    assert kept.status_code == 200, kept.text
    listed = (await owner.get("/api/auth/passkeys")).json()
    assert [(k["name"], k["host"], k["last_used_at"]) for k in listed] == [
        ("My laptop", "testserver", None)
    ]
    # An answer is to one challenge, once: the same one again is refused.
    again = await owner.post(
        "/api/auth/passkeys/new", json={"credential": device.made(options)}, headers=HEAD
    )
    assert again.status_code == 400

    async with _visitor(app) as later:
        signed = await _sign_in(later, device)
        assert signed.status_code == 200, signed.text
        assert (await later.get("/api/auth/me")).json()["username"] == name
    assert (await owner.get("/api/auth/passkeys")).json()[0]["last_used_at"] is not None

    async with _visitor(app) as stranger:
        # A passkey nobody has kept, one made for another site, and an answer to another try.
        assert (await _sign_in(stranger, Device())).status_code == 401
        elsewhere = Device(origin="https://evil.example", host="evil.example")
        elsewhere.key, elsewhere.id = device.key, device.id
        assert (await _sign_in(stranger, elsewhere)).status_code == 401
        options = (await stranger.post("/api/auth/passkeys/login/options", headers=HEAD)).json()
        stale = device.signed({**options, "challenge": _b64(os.urandom(32))})
        refused = await stranger.post(
            "/api/auth/passkeys/login", json={"credential": stale}, headers=HEAD
        )
        assert refused.status_code == 401
        assert (await stranger.get("/api/auth/me")).status_code == 401

    # Taken away, it no longer signs in; and nobody takes away someone else's.
    friend, _ = await sign_in(app, plex, "friend-token")
    await friend.delete(f"/api/auth/passkeys/{listed[0]['id']}", headers=HEAD)
    assert len((await owner.get("/api/auth/passkeys")).json()) == 1
    gone = await owner.delete(f"/api/auth/passkeys/{listed[0]['id']}", headers=HEAD)
    assert gone.status_code == 204
    async with _visitor(app) as after:
        assert (await _sign_in(after, device)).status_code == 401
