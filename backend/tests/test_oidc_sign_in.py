"""Signing in with an OpenID Connect provider: linked from the Account page by someone
signed in, then enough by itself; the code flow with PKCE and a nonce, checked against the
provider's keys (humpback.auth.oidc, humpback.api.routes.oidc)."""

from __future__ import annotations

import base64
import hashlib
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from sqlalchemy import select

from humpback.auth import oidc
from humpback.db import get_sessionmaker
from humpback.db.instance import get_instance_value
from humpback.db.models import UserIdentity
from tests.fakes import CSRF, FakePlex, client_for
from tests.own import signed_in

ISSUER = "https://auth.example.com/application/o/humpback"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
SECRET = "s3cret/with+odd=chars"


class Provider:
    """The provider: its configuration, its keys, and the token endpoint, which checks the
    code, the client, and the PKCE verifier as a real one would."""

    def __init__(self, plex: FakePlex) -> None:
        self.codes: dict[str, dict[str, Any]] = {}  # code → who, nonce, challenge
        self.sign_with: Any = KEY
        self.claims: dict[str, Any] = {}
        r = plex.router
        r.get(f"{ISSUER}/.well-known/openid-configuration").mock(
            return_value=httpx.Response(
                200,
                json={
                    "issuer": ISSUER,
                    "authorization_endpoint": "https://auth.example.com/authorize?x=1",
                    "token_endpoint": "https://auth.example.com/token",
                    "jwks_uri": "https://auth.example.com/jwks",
                    "id_token_signing_alg_values_supported": ["RS256", "HS256"],
                    "token_endpoint_auth_methods_supported": ["client_secret_basic"],
                },
            )
        )
        public = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)
        r.get("https://auth.example.com/jwks").mock(
            return_value=httpx.Response(200, json={"keys": [{**public, "kid": "k1"}]})
        )
        r.post("https://auth.example.com/token").mock(side_effect=self._token)

    def sign_in(self, started: httpx.Response, sub: str) -> tuple[str, str]:
        """The person signs in at the provider: the code and state it sends back."""
        assert started.status_code == 303, started.text
        where = urlsplit(started.headers["location"])
        assert where.netloc == "auth.example.com" and where.path == "/authorize"
        asked = {k: v[0] for k, v in parse_qs(where.query).items()}
        assert asked["x"] == "1" and asked["response_type"] == "code"
        assert asked["client_id"] == "humpback" and asked["code_challenge_method"] == "S256"
        assert asked["redirect_uri"] == "http://testserver/api/auth/oidc/callback"
        assert set(asked["scope"].split()) == {"openid", "email", "profile"}
        code = f"code-{len(self.codes)}"
        self.codes[code] = {
            "sub": sub,
            "nonce": asked["nonce"],
            "challenge": asked["code_challenge"],
        }
        return code, asked["state"]

    def _token(self, request: httpx.Request) -> httpx.Response:
        kind, _, given = request.headers.get("authorization", "").partition(" ")
        assert kind == "Basic"
        assert base64.b64decode(given).decode() == "humpback:s3cret%2Fwith%2Bodd%3Dchars"
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        got = self.codes.pop(form["code"], None)
        verifier = hashlib.sha256(form["code_verifier"].encode()).digest()
        made = base64.urlsafe_b64encode(verifier).rstrip(b"=").decode()
        if got is None or made != got["challenge"]:
            return httpx.Response(400, json={"error": "invalid_grant"})
        now = int(time.time())
        claims = {"iss": ISSUER, "aud": "humpback", "sub": got["sub"], "nonce": got["nonce"],
                  "email": f"{got['sub']}@example.com", "iat": now, "exp": now + 300,
                  **self.claims}  # fmt: skip
        token = jwt.encode(claims, self.sign_with, algorithm="RS256", headers={"kid": "k1"})
        return httpx.Response(200, json={"id_token": token, "access_token": "x"})


async def _through(browser: httpx.AsyncClient, provider: Provider, sub: str, **start: Any) -> str:
    """Start, sign in at the provider, come back: where the browser is sent."""
    started = await browser.get("/api/auth/oidc/start", params=start)
    code, state = provider.sign_in(started, sub)
    back = await browser.get("/api/auth/oidc/callback", params={"code": code, "state": state})
    assert back.status_code == 303, back.text
    return back.headers["location"].removeprefix("http://testserver")


async def test_signing_in_with_an_openid_provider(app: FastAPI, plex: FakePlex) -> None:
    oidc.forget()
    provider = Provider(plex)
    owner = await signed_in(app)
    assert (await owner.get("/api/auth/oidc")).json() == {
        "set_up": False, "name": None, "auto": False,
    }  # fmt: skip
    assert (await owner.get("/api/auth/me/identities")).json()["oidc"] is None

    # Set up by an admin: the provider is asked first, and the secret kept encrypted.
    plex.router.get("https://elsewhere.example.com/.well-known/openid-configuration").mock(
        return_value=httpx.Response(404)
    )
    bad = await owner.put(
        "/api/auth/oidc/settings",
        json={
            "issuer": "https://elsewhere.example.com",
            "client_id": "humpback",
            "client_secret": SECRET,
        },
        headers=CSRF,
    )
    assert bad.status_code == 422
    put = await owner.put(
        "/api/auth/oidc/settings",
        json={
            "issuer": ISSUER + "/",
            "client_id": "humpback",
            "client_secret": SECRET,
            "name": "Authentik",
        },
        headers=CSRF,
    )
    assert put.status_code == 200, put.text
    assert put.json() == {
        "issuer": ISSUER,
        "client_id": "humpback",
        "has_secret": True,
        "name": "Authentik",
        "auto": False,
        "from_env": False,
        "redirect_uri": "http://testserver/api/auth/oidc/callback",
    }
    async with get_sessionmaker()() as db:
        assert SECRET not in str(await get_instance_value(db, oidc.KEY))
    # (Saved again without the secret: the one kept stays.)
    again = await owner.put(
        "/api/auth/oidc/settings",
        json={"issuer": ISSUER, "client_id": "humpback", "name": "Authentik"},
        headers=CSRF,
    )
    assert again.json()["has_secret"] is True
    assert (await client_for(app).get("/api/auth/oidc")).json() == {
        "set_up": True, "name": "Authentik", "auto": False,
    }  # fmt: skip
    # Straight to the provider from the sign-in page: said to the page, kept with the rest.
    straight = await owner.put(
        "/api/auth/oidc/settings",
        json={"issuer": ISSUER, "client_id": "humpback", "name": "Authentik", "auto": True},
        headers=CSRF,
    )
    assert straight.json()["auto"] is True and straight.json()["has_secret"] is True
    assert (await client_for(app).get("/api/auth/oidc")).json()["auto"] is True

    # Not linked to anyone: the provider's sign-in gets nobody in.
    stranger = client_for(app)
    assert await _through(stranger, provider, "person-1") == "/login?oidc=unlinked"
    assert (await stranger.get("/api/auth/me")).status_code == 401

    # The owner, signed in as usual, links their account on the Account page.
    assert (await owner.get("/api/auth/me/identities")).json()["oidc"] == "Authentik"
    assert await _through(owner, provider, "person-1", link="true") == (
        "/settings/you/account?oidc=linked"
    )
    [one] = (await owner.get("/api/auth/me/identities")).json()["linked"]
    assert (one["kind"], one["name"], one["email"]) == ("oidc", "Authentik", "person-1@example.com")

    # From then on, the provider's sign-in is enough, back where they were going.
    browser = client_for(app)
    assert await _through(browser, provider, "person-1", after="/library") == "/library"
    me = await browser.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["username"] == "owner"
    # (Never off this server.)
    assert await _through(client_for(app), provider, "person-1", after="//evil.example") == "/"

    # Someone else can't link the same sign-in.
    friend = await signed_in(app, "friend", admin=owner)
    assert await _through(friend, provider, "person-1", link="true") == (
        "/settings/you/account?oidc=taken"
    )
    # Admins see who's linked, by the provider's name (the Users list's pill).
    users = (await owner.get("/api/admin/users")).json()
    assert {u["username"]: u["openid"] for u in users} == {"owner": ["Authentik"], "friend": []}

    # What doesn't check out signs nobody in.
    late = client_for(app)
    started = await late.get("/api/auth/oidc/start")
    code, _state = provider.sign_in(started, "person-1")
    wrong = await late.get("/api/auth/oidc/callback", params={"code": code, "state": "forged"})
    assert wrong.headers["location"].endswith("/login?oidc=failed")
    no_cookie = client_for(app)
    started = await client_for(app).get("/api/auth/oidc/start")
    code, state = provider.sign_in(started, "person-1")
    other = await no_cookie.get("/api/auth/oidc/callback", params={"code": code, "state": state})
    assert other.headers["location"].endswith("/login?oidc=failed")
    wrongs: list[tuple[dict[str, Any], Any]] = [
        ({}, OTHER),
        ({"aud": "someone-else"}, KEY),
        ({"nonce": "x"}, KEY),
        ({"exp": int(time.time()) - 600}, KEY),
        ({"iss": "https://x"}, KEY),
    ]
    for claims, key in wrongs:
        provider.claims, provider.sign_with = claims, key
        assert await _through(client_for(app), provider, "person-1") == "/login?oidc=failed"
    provider.claims, provider.sign_with = {}, KEY
    refused = client_for(app)
    started = await refused.get("/api/auth/oidc/start")
    _code, state = provider.sign_in(started, "person-1")
    said_no = await refused.get(
        "/api/auth/oidc/callback", params={"error": "access_denied", "state": state}
    )
    assert said_no.headers["location"].endswith("/login?oidc=failed")

    # Turned off: the button goes, and linked sign-ins stay linked for when it's back.
    off = await owner.put("/api/auth/oidc/settings", json={"issuer": None}, headers=CSRF)
    assert off.json()["issuer"] is None
    assert (await client_for(app).get("/api/auth/oidc")).json()["set_up"] is False
    gone = await client_for(app).get("/api/auth/oidc/start")
    assert gone.headers["location"].endswith("/login?oidc=off")
    async with get_sessionmaker()() as db:
        assert len(list(await db.scalars(select(UserIdentity)))) == 1
