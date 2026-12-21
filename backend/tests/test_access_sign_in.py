"""Signing in with Cloudflare Access's token: checked against the team's keys, and only for
someone who linked it to their account (humpback.auth.access, humpback.auth.identities)."""

from __future__ import annotations

import time
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI

from humpback.auth import access
from humpback.db import get_sessionmaker
from humpback.db.models import UserIdentity
from tests.fakes import CSRF, FakePlex, client_for
from tests.own import signed_in

TEAM = "https://myteam.cloudflareaccess.com"
AUD = "0123456789abcdef"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _jwks() -> dict[str, Any]:
    public = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)
    return {"keys": [{**public, "kid": "k1", "alg": "RS256", "use": "sig"}]}


def token(sub: str = "person-1", *, key: Any = KEY, **more: Any) -> str:
    now = int(time.time())
    claims = {"iss": TEAM, "aud": [AUD], "sub": sub, "email": f"{sub}@example.com",
              "iat": now, "exp": now + 600, **more}  # fmt: skip
    return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k1"})


def through(app: FastAPI, made: str) -> httpx.AsyncClient:
    """A browser that came through Access: no session of its own, Access's token on each
    request."""
    client = client_for(app)
    client.headers[access.HEADER] = made
    return client


async def test_signing_in_through_cloudflare_access(app: FastAPI, plex: FakePlex) -> None:
    access.keys.clear()
    certs = plex.router.get(f"{TEAM}/cdn-cgi/access/certs").mock(
        return_value=httpx.Response(200, json=_jwks())
    )
    owner = await signed_in(app)

    # Not set up: the token means nothing.
    assert (await through(app, token()).get("/api/auth/me")).status_code == 401
    assert (await through(app, token()).get("/api/auth/access")).json() == {
        "set_up": False, "email": None,
    }  # fmt: skip

    bad = await owner.put(
        "/api/auth/access/settings", json={"team": "myteam", "aud": ""}, headers=CSRF
    )
    assert bad.status_code == 422
    owner.headers[access.HEADER] = token()
    put = await owner.put(
        "/api/auth/access/settings", json={"team": "myteam", "aud": AUD}, headers=CSRF
    )
    assert put.status_code == 200, put.text
    assert put.json() == {
        "team": TEAM,
        "aud": AUD,
        "from_env": False,
        "here": "person-1@example.com",
    }

    # Set up, but linked to nobody: still signing in.
    assert (await through(app, token()).get("/api/auth/me")).status_code == 401
    assert (await through(app, token()).get("/api/auth/access")).json()["email"] is None

    # Linked by the owner, from a page that came through Access.
    offer = (await owner.get("/api/auth/me/identities")).json()
    assert offer["access"] == "person-1@example.com" and offer["linked"] == []
    linked = await owner.post("/api/auth/me/identities/access", headers=CSRF)
    assert linked.status_code == 200, linked.text
    [one] = linked.json()["linked"]
    assert (one["kind"], one["email"]) == ("access", "person-1@example.com")
    assert linked.json()["access"] is None

    # Now Access's sign-in is enough.
    browser = through(app, token())
    me = await browser.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["username"] == "owner"
    assert browser.cookies.get("humpback_session")
    assert (await through(app, token()).get("/api/auth/access")).json()["email"] == (
        "person-1@example.com"
    )
    # ...but not a token Access didn't sign, for another application, or expired.
    for wrong in (
        token(key=OTHER),
        token(aud=["another-app"]),
        token(exp=int(time.time()) - 120),
        token(iss="https://someone.cloudflareaccess.com"),
        "not a token",
    ):
        assert (await through(app, wrong).get("/api/auth/me")).status_code == 401
    assert certs.call_count <= 3  # (kept, and asked again only for keys it hadn't seen)

    # Signed out: not signed straight back in, until asked.
    await browser.post("/api/auth/logout", headers=CSRF)
    assert (await browser.get("/api/auth/me")).status_code == 401
    assert (await browser.post("/api/auth/access/sign-in", headers=CSRF)).status_code == 204
    assert (await browser.get("/api/auth/me")).status_code == 200

    # Someone else can't link the same sign-in; unlinked, it signs nobody in.
    friend = await signed_in(app, "friend", admin=owner)
    friend.headers[access.HEADER] = token()
    taken = await friend.post("/api/auth/me/identities/access", headers=CSRF)
    assert taken.status_code == 409
    assert (
        await friend.delete(f"/api/auth/me/identities/{one['id']}", headers=CSRF)
    ).status_code == 404
    gone = await owner.delete(f"/api/auth/me/identities/{one['id']}", headers=CSRF)
    assert gone.json()["linked"] == []
    assert (await through(app, token()).get("/api/auth/me")).status_code == 401


async def test_a_sign_in_through_the_teams_own_openid_provider_counts_as_accesss(
    app: FastAPI, plex: FakePlex
) -> None:
    """Linked through Access for SaaS (the team's own OpenID provider), with the same email:
    the same person, so Access isn't offered again, and its token is enough."""
    access.keys.clear()
    plex.router.get(f"{TEAM}/cdn-cgi/access/certs").mock(
        return_value=httpx.Response(200, json=_jwks())
    )
    owner = await signed_in(app)
    owner.headers[access.HEADER] = token()
    put = await owner.put(
        "/api/auth/access/settings", json={"team": "myteam", "aud": AUD}, headers=CSRF
    )
    assert put.status_code == 200, put.text
    me = (await owner.get("/api/auth/me")).json()
    async with get_sessionmaker()() as db:
        for issuer, email in (
            (f"{TEAM}/cdn-cgi/access/sso/oidc/abc123", "Person-1@example.com"),
            ("https://auth.example.com", "person-2@example.com"),  # (another provider)
        ):
            db.add(UserIdentity(user_id=me["id"], issuer=issuer, subject="x", email=email))
        await db.commit()

    assert (await owner.get("/api/auth/me/identities")).json()["access"] is None
    browser = through(app, token())
    signed = await browser.get("/api/auth/me")
    assert signed.status_code == 200 and signed.json()["username"] == "owner"
    assert (await through(app, token()).get("/api/auth/access")).json()["email"] == (
        "person-1@example.com"
    )

    # Another provider's sign-in, or another email, isn't Access's.
    owner.headers[access.HEADER] = token("person-2")
    assert (await owner.get("/api/auth/me/identities")).json()["access"] == ("person-2@example.com")
    assert (await through(app, token("person-2")).get("/api/auth/me")).status_code == 401
