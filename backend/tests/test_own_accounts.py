"""Accounts of Humpback's own: a name and a password instead of plex.tv, and invite links."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from humpback.auth import passwords
from tests.fakes import CSRF, FakePlex
from tests.test_sync import sign_in

PASSWORD = "correct horse battery"


def _visitor(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


async def test_a_password_is_kept_as_argon2id() -> None:
    stored = await passwords.hashed(PASSWORD)
    assert stored.startswith("argon2id$65536$3$4$") and PASSWORD not in stored
    assert stored != await passwords.hashed(PASSWORD)  # (a salt of its own each time)
    assert await passwords.matches(PASSWORD, stored)
    assert not await passwords.matches("correct horse batterz", stored)
    assert not await passwords.matches(PASSWORD, None)
    assert not await passwords.matches(PASSWORD, "something else entirely")


@pytest.mark.db
async def test_the_first_account_can_be_made_without_plex(app: FastAPI, clean_db: None) -> None:
    async with _visitor(app) as first:
        assert (await first.get("/api/auth/setup")).json() == {"claimed": False}
        account = {"username": "roadie", "password": PASSWORD}
        wrong = await first.post(
            "/api/auth/setup/account",
            json={**account, "setup_code": "NOPE-NOPE-NOPE"},
            headers=CSRF,
        )
        assert wrong.status_code == 403
        made = await first.post(
            "/api/auth/setup/account",
            json={**account, "setup_code": "TEST-CODE-2468"},
            headers=CSRF,
        )
        assert made.status_code == 200, made.text
        me = (await first.get("/api/auth/me")).json()
        assert (me["username"], me["is_admin"], me["has_password"], me["plex"]) == (
            "roadie",
            True,
            True,
            False,
        )
        # Claimed: nobody makes a second "first" account.
        again = await first.post(
            "/api/auth/setup/account",
            json={"username": "other", "password": PASSWORD, "setup_code": "TEST-CODE-2468"},
            headers=CSRF,
        )
        assert again.status_code == 409
        # No plex.tv behind it: there are no Plex servers to offer (and that isn't a sign-out).
        assert (await first.get("/api/servers/available")).json() == []

    async with _visitor(app) as back:
        bad = await back.post(
            "/api/auth/login", json={"username": "roadie", "password": "wrong"}, headers=CSRF
        )
        nobody = await back.post(
            "/api/auth/login", json={"username": "nobody", "password": PASSWORD}, headers=CSRF
        )
        assert (bad.status_code, nobody.status_code) == (401, 401)
        assert bad.json() == nobody.json()
        good = await back.post(
            "/api/auth/login", json={"username": "Roadie", "password": PASSWORD}, headers=CSRF
        )
        assert good.status_code == 200, good.text
        assert (await back.get("/api/auth/me")).json()["username"] == "roadie"


@pytest.mark.db
async def test_invite_links_and_passwords(app: FastAPI, plex: FakePlex) -> None:
    admin, _ = await sign_in(app, plex, "owner-token")
    name = (await admin.get("/api/auth/me")).json()["username"]

    # An invite: shown once, good once.
    made = await admin.post("/api/admin/invites", json={"note": "For Kim"}, headers=CSRF)
    assert made.status_code == 200, made.text
    token = made.json()["token"]
    listed = (await admin.get("/api/admin/invites")).json()
    assert [(i["kind"], i["note"], i["token"]) for i in listed] == [("account", "For Kim", None)]

    async with _visitor(app) as kim:
        assert (await kim.get(f"/api/auth/invite/{token}")).json()["kind"] == "account"
        assert (await kim.get("/api/auth/invite/not-a-link")).status_code == 404
        taken = await kim.post(
            f"/api/auth/invite/{token}/account",
            json={"username": name.upper(), "password": PASSWORD},
            headers=CSRF,
        )
        assert taken.status_code == 409
        short = await kim.post(
            f"/api/auth/invite/{token}/account",
            json={"username": "kim", "password": "short"},
            headers=CSRF,
        )
        assert short.status_code == 422
        joined = await kim.post(
            f"/api/auth/invite/{token}/account",
            json={"username": "kim", "password": PASSWORD},
            headers=CSRF,
        )
        assert joined.status_code == 200, joined.text
        me = (await kim.get("/api/auth/me")).json()
        assert (me["username"], me["is_admin"], me["plex"]) == ("kim", False, False)
        assert (await kim.get("/api/admin/invites")).status_code == 403
        # Used: it doesn't work twice.
        assert (await kim.get(f"/api/auth/invite/{token}")).status_code == 404

        # Changing the password asks for the one in use.
        wrong = await kim.put(
            "/api/auth/me/password", json={"current": "nope", "new": PASSWORD + "!"}, headers=CSRF
        )
        assert wrong.status_code == 403
        changed = await kim.put(
            "/api/auth/me/password", json={"current": PASSWORD, "new": PASSWORD + "!"}, headers=CSRF
        )
        assert changed.status_code == 200, changed.text

        # Forgotten: the admin makes a reset link. It sets the password, ends the sessions
        # there were, and signs in whoever used it.
        users = (await admin.get("/api/admin/users")).json()
        kim_id = next(u["id"] for u in users if u["username"] == "kim")
        reset = await admin.post(f"/api/admin/users/{kim_id}/reset-link", headers=CSRF)
        link = reset.json()["token"]
        async with _visitor(app) as elsewhere:
            state = (await elsewhere.get(f"/api/auth/invite/{link}")).json()
            assert state == {"kind": "reset", "username": "kim"}
            done = await elsewhere.post(
                f"/api/auth/invite/{link}/password",
                json={"password": "a brand new one"},
                headers=CSRF,
            )
            assert done.status_code == 200, done.text
            assert (await elsewhere.get("/api/auth/me")).json()["username"] == "kim"
        assert (await kim.get("/api/auth/me")).status_code == 401

    # Someone who signed in with Plex can set a password too, and then use either.
    assert (await admin.get("/api/auth/me")).json()["has_password"] is False
    own = await admin.put("/api/auth/me/password", json={"new": PASSWORD}, headers=CSRF)
    assert own.status_code == 200 and own.json()["has_password"] is True
    async with _visitor(app) as later:
        signed = await later.post(
            "/api/auth/login", json={"username": name, "password": PASSWORD}, headers=CSRF
        )
        assert signed.status_code == 200 and signed.json()["plex"] is True

    # A link taken back doesn't work.
    spare = (await admin.post("/api/admin/invites", json={}, headers=CSRF)).json()
    assert (
        await admin.delete(f"/api/admin/invites/{spare['id']}", headers=CSRF)
    ).status_code == 204
    async with _visitor(app) as nobody:
        assert (await nobody.get(f"/api/auth/invite/{spare['token']}")).status_code == 404


@pytest.mark.db
async def test_a_plex_account_is_connected_to_an_account_with_a_password(
    app: FastAPI, plex: FakePlex
) -> None:
    admin, _ = await sign_in(app, plex, "owner-token")
    invite = (await admin.post("/api/admin/invites", json={}, headers=CSRF)).json()["token"]

    async with _visitor(app) as kim:
        # Only for someone signed in.
        early = await kim.post("/api/auth/plex/pin", json={"link": True}, headers=CSRF)
        assert early.status_code == 401
        await kim.post(
            f"/api/auth/invite/{invite}/account",
            json={"username": "kim", "password": PASSWORD},
            headers=CSRF,
        )
        assert (await kim.get("/api/servers/available")).json() == []

        async def connect(token: str) -> dict[str, Any]:
            started = await kim.post("/api/auth/plex/pin", json={"link": True}, headers=CSRF)
            assert started.status_code == 200, started.text
            plex.approved[plex.next_pin] = token
            return dict((await kim.post("/api/auth/plex/check", headers=CSRF)).json())

        # A Plex account that's someone else's here stays theirs.
        theirs = await connect("owner-token")
        assert theirs["status"] == "denied" and "sign in with Plex" in theirs["detail"]
        assert (await kim.get("/api/auth/me")).json()["plex"] is False

        mine = await connect("friend-token")
        assert mine["status"] == "ok", mine
        me = (await kim.get("/api/auth/me")).json()
        # Still the same account, by its own name, now with Plex's servers to connect.
        assert (me["username"], me["plex"], me["has_password"]) == ("kim", True, True)
        assert (await kim.get("/api/servers/available")).json() != []
        again = await kim.post("/api/auth/plex/pin", json={"link": True}, headers=CSRF)
        assert again.status_code == 409
