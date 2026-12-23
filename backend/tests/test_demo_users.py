"""A shared demo account (DEMO_USERS): anyone can use it, but nobody can change how it signs in,
so nobody can lock the others out (deploy/demo/)."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from humpback.config import get_settings
from tests.fakes import CSRF
from tests.own import PASSWORD, signed_in

pytestmark = pytest.mark.db

REFUSED = "That can't be changed on the demo account."


async def test_nobody_can_change_how_a_demo_account_signs_in(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await signed_in(app)
    demo = await signed_in(app, "demo", admin=admin)
    monkeypatch.setattr(get_settings(), "demo_users", " Demo , apple")

    changes = [
        demo.put(
            "/api/auth/me/password", json={"current": PASSWORD, "new": PASSWORD + "!"}, headers=CSRF
        ),
        demo.delete("/api/auth/sessions/someone-else", headers=CSRF),
        demo.delete("/api/auth/me/picture", headers=CSRF),
        demo.post("/api/auth/passkeys/new/options", headers=CSRF),
        demo.delete("/api/auth/passkeys/1", headers=CSRF),
        demo.post(
            "/api/api-tokens", json={"name": "Mine", "areas": {"library": "read"}}, headers=CSRF
        ),
        demo.delete("/api/api-tokens/1", headers=CSRF),
        demo.post("/api/app-passwords", json={"name": "Mine"}, headers=CSRF),
        demo.delete("/api/app-passwords/1", headers=CSRF),
        demo.delete("/api/scrobblers/1", headers=CSRF),
        demo.get("/api/scrobblers/lastfm/connect"),
    ]
    for change in changes:
        answer = await change
        assert answer.status_code == 403, answer.request.url
        assert answer.json()["detail"] == REFUSED

    # Everything else is as usual: its preferences, say.
    me = (await demo.get("/api/auth/me")).json()
    kept = await demo.put("/api/auth/me/preferences", json=me["preferences"], headers=CSRF)
    assert kept.status_code == 200, kept.text


async def test_other_accounts_change_theirs_as_usual(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = await signed_in(app)
    monkeypatch.setattr(get_settings(), "demo_users", "demo")
    changed = await admin.put(
        "/api/auth/me/password", json={"current": PASSWORD, "new": PASSWORD + "!"}, headers=CSRF
    )
    assert changed.status_code == 200, changed.text
    made = await admin.post(
        "/api/api-tokens", json={"name": "Mine", "areas": {"library": "read"}}, headers=CSRF
    )
    assert made.status_code == 201, made.text


async def test_no_demo_accounts_unless_named(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
    admin = await signed_in(app)
    demo = await signed_in(app, "demo", admin=admin)
    monkeypatch.setattr(get_settings(), "demo_users", "")
    made = await demo.post(
        "/api/api-tokens", json={"name": "Mine", "areas": {"library": "read"}}, headers=CSRF
    )
    assert made.status_code == 201, made.text
