"""Signing the desktop app in from a browser (humpback.auth.app_sign_in)."""

from __future__ import annotations

import datetime as dt
import secrets

from fastapi import FastAPI
from sqlalchemy import select, update

from humpback.auth.app_sign_in import challenge_for
from humpback.db import get_sessionmaker
from humpback.db.models import AppSignIn, Session
from tests.fakes import CSRF, client_for
from tests.own import signed_in

URL = "/api/auth/app-sign-in"


def a_secret() -> str:
    return secrets.token_urlsafe(48)


async def test_the_app_is_signed_in_with_a_code_from_the_browser(app: FastAPI) -> None:
    """Signed in in a browser, the person says yes; the app swaps the code and its secret for
    a session of its own, as the same person."""
    browser = await signed_in(app)
    secret = a_secret()
    made = await browser.post(URL, json={"challenge": challenge_for(secret)}, headers=CSRF)
    assert made.status_code == 200, made.text
    code = made.json()["code"]

    desktop = client_for(app)
    desktop.headers["user-agent"] = "Mozilla/5.0 Electron/45.6.1 HumpbackDesktop/0.1.1"
    redeemed = await desktop.post(
        f"{URL}/redeem", json={"code": code, "secret": secret}, headers=CSRF
    )
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["username"] == "owner"
    assert (await desktop.get("/api/auth/me")).json()["username"] == "owner"
    async with get_sessionmaker()() as db:
        agents = (await db.scalars(select(Session.user_agent))).all()
        assert any("HumpbackDesktop" in (a or "") for a in agents)
    # Good once.
    again = await client_for(app).post(
        f"{URL}/redeem", json={"code": code, "secret": secret}, headers=CSRF
    )
    assert again.status_code == 401


async def test_a_code_is_nothing_without_its_secret(app: FastAPI) -> None:
    """A code caught on the way is no use: the wrong secret fails, and uses the code up."""
    browser = await signed_in(app)
    secret = a_secret()
    code = (
        await browser.post(URL, json={"challenge": challenge_for(secret)}, headers=CSRF)
    ).json()["code"]
    thief = client_for(app)
    wrong = await thief.post(
        f"{URL}/redeem", json={"code": code, "secret": a_secret()}, headers=CSRF
    )
    assert wrong.status_code == 401
    assert (await thief.get("/api/auth/me")).status_code == 401
    right = await client_for(app).post(
        f"{URL}/redeem", json={"code": code, "secret": secret}, headers=CSRF
    )
    assert right.status_code == 401


async def test_a_code_runs_out(app: FastAPI) -> None:
    browser = await signed_in(app)
    secret = a_secret()
    code = (
        await browser.post(URL, json={"challenge": challenge_for(secret)}, headers=CSRF)
    ).json()["code"]
    async with get_sessionmaker()() as db:
        gone = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1)
        await db.execute(update(AppSignIn).values(expires_at=gone))
        await db.commit()
    late = await client_for(app).post(
        f"{URL}/redeem", json={"code": code, "secret": secret}, headers=CSRF
    )
    assert late.status_code == 401


async def test_only_someone_signed_in_can_say_yes(app: FastAPI) -> None:
    owner = await signed_in(app)
    stranger = client_for(app)
    challenge = challenge_for(a_secret())
    assert (
        await stranger.post(URL, json={"challenge": challenge}, headers=CSRF)
    ).status_code == 401
    browser = await signed_in(app, "second", admin=owner)
    # (Not a challenge: a SHA-256 is 43 characters.)
    bad = await browser.post(URL, json={"challenge": "short"}, headers=CSRF)
    assert bad.status_code == 422
    # And never without the header that keeps other sites out.
    assert (await browser.post(URL, json={"challenge": challenge})).status_code == 403


def test_the_challenge_is_pkces_s256() -> None:
    # (As openssl makes it: sha256, base64url, no padding.)
    secret = "dBjftJeZ4CVP-mJ0r0xR6c7EqCcPmrebKkh7a3k-gFk"
    assert challenge_for(secret) == "lOTDQhUyOJd46iaj98Fn_xiJYJ1mbH82TlfQaukEbLc"


async def test_the_iphone_app_gets_the_access_token_the_browser_came_with(app: FastAPI) -> None:
    """Behind Cloudflare Access, the iPhone app can't use Safari's cookie: asked for, the
    token this browser came through Access with goes back with the code. Only when asked."""
    browser = await signed_in(app)
    secret = a_secret()
    through = {**CSRF, "cf-access-jwt-assertion": "the.access.token"}
    asked = await browser.post(
        URL, json={"challenge": challenge_for(secret), "access": True}, headers=through
    )
    assert asked.status_code == 200, asked.text
    assert asked.json()["access"] == "the.access.token"
    not_asked = await browser.post(URL, json={"challenge": challenge_for(secret)}, headers=through)
    assert not_asked.json()["access"] is None
    around = await browser.post(
        URL, json={"challenge": challenge_for(secret), "access": True}, headers=CSRF
    )
    assert around.json()["access"] is None
