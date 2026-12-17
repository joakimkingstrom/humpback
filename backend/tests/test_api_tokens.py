"""API tokens: a person's scripts sign in with one, and it reaches only the areas chosen."""

from __future__ import annotations

import datetime as dt

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import update

from humpback import api_tokens
from humpback.db import get_sessionmaker
from humpback.db.models import ApiToken
from tests.fakes import CSRF, client_for
from tests.own import signed_in

pytestmark = pytest.mark.db


async def _token(
    client: httpx.AsyncClient, areas: dict[str, str], **more: object
) -> tuple[int, str]:
    made = await client.post(
        "/api/api-tokens", json={"name": "My script", "areas": areas, **more}, headers=CSRF
    )
    assert made.status_code == 201, made.text
    return made.json()["id"], made.json()["token"]


def _with(app: FastAPI, token: str) -> httpx.AsyncClient:
    """A script's client: the token alone, no cookie, no CSRF header."""
    client = client_for(app)
    client.headers["Authorization"] = f"Bearer {token}"
    return client


async def test_a_token_reaches_only_the_areas_chosen(app: FastAPI) -> None:
    owner = await signed_in(app)
    _, token = await _token(owner, {"library": "read", "history": "write"})
    script = _with(app, token)

    assert (await script.get("/api/notifications")).status_code == 200
    refused = await script.post("/api/notifications/read", json={})
    assert refused.status_code == 403
    assert refused.json()["detail"] == "This token can't change the library."
    assert (await script.get("/api/achievements")).status_code == 200
    gigs = await script.get("/api/gigs")
    assert gigs.status_code == 403
    assert gigs.json()["detail"] == "This token can't read gigs."


async def test_changing_needs_write_and_no_csrf_header(app: FastAPI) -> None:
    owner = await signed_in(app)
    _, token = await _token(owner, {"library": "write"})
    script = _with(app, token)
    # (Sent with no X-Humpback header: a token isn't a browser's cookie.)
    assert (await script.post("/api/notifications/read", json={})).status_code == 204


async def test_signing_in_and_the_accounts_ways_in_never_take_a_token(app: FastAPI) -> None:
    owner = await signed_in(app)
    _, token = await _token(owner, {name: "write" for name in api_tokens.AREAS})
    script = _with(app, token)
    for path in ("/api/auth/me", "/api/api-tokens", "/api/app-passwords"):
        got = await script.get(path)
        assert got.status_code == 403, path
        assert got.json()["detail"] == "API tokens can't be used for this."


async def test_the_token_alone_counts_not_a_cookie_beside_it(app: FastAPI) -> None:
    owner = await signed_in(app)
    _, token = await _token(owner, {"library": "read"})
    # The owner's own client, cookie and all, with the token: the token's areas.
    got = await owner.get("/api/achievements", headers={"Authorization": f"Bearer {token}"})
    assert got.status_code == 403


async def test_a_wrong_expired_or_removed_token_isnt_valid(app: FastAPI) -> None:
    owner = await signed_in(app)
    assert (await _with(app, "hb_nonsense").get("/api/notifications")).status_code == 401

    old_id, old = await _token(owner, {"library": "read"}, expires_in_days=30)
    async with get_sessionmaker()() as db:
        then = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=1)
        await db.execute(update(ApiToken).where(ApiToken.id == old_id).values(expires_at=then))
        await db.commit()
    assert (await _with(app, old).get("/api/notifications")).status_code == 401

    gone_id, gone = await _token(owner, {"library": "read"})
    assert (await _with(app, gone).get("/api/notifications")).status_code == 200
    removed = await owner.delete(f"/api/api-tokens/{gone_id}", headers=CSRF)
    assert removed.status_code == 204
    assert (await _with(app, gone).get("/api/notifications")).status_code == 401


async def test_listed_without_the_token_and_used_noted(app: FastAPI) -> None:
    owner = await signed_in(app)
    _, token = await _token(owner, {"library": "read"}, expires_in_days=None)
    await _with(app, token).get("/api/notifications")
    listed = (await owner.get("/api/api-tokens")).json()
    assert len(listed) == 1
    assert listed[0]["token"] is None  # (shown once, when it's made)
    assert listed[0]["shown"] == token[:9]
    assert listed[0]["areas"] == {"library": "read"}
    assert listed[0]["expires_at"] is None
    assert listed[0]["last_used_at"] is not None


async def test_only_admins_give_a_token_the_servers_settings(app: FastAPI) -> None:
    owner = await signed_in(app)
    friend = await signed_in(app, "friend", admin=owner)

    _, admins = await _token(owner, {"admin": "read"})
    assert (await _with(app, admins).get("/api/admin/users")).status_code == 200

    # Someone else asking for it gets a token without it; asking for nothing else, none.
    left = await friend.post(
        "/api/api-tokens", json={"name": "x", "areas": {"admin": "write"}}, headers=CSRF
    )
    assert left.status_code == 422
    _, theirs = await _token(friend, {"admin": "write", "library": "read"})
    listed = (await friend.get("/api/api-tokens")).json()
    assert listed[0]["areas"] == {"library": "read"}
    assert (await _with(app, theirs).get("/api/admin/users")).status_code == 403
    # And another person's token isn't theirs to remove.
    other = (await owner.get("/api/api-tokens")).json()[0]["id"]
    await friend.delete(f"/api/api-tokens/{other}", headers=CSRF)
    assert len((await owner.get("/api/api-tokens")).json()) == 1


async def test_a_token_lasts_90_days_unless_chosen(app: FastAPI) -> None:
    owner = await signed_in(app)
    await _token(owner, {"library": "read"})
    made = (await owner.get("/api/api-tokens")).json()[0]
    days = dt.datetime.fromisoformat(made["expires_at"]) - dt.datetime.fromisoformat(
        made["created_at"]
    )
    assert round(days.total_seconds() / 86400) == 90


def test_every_route_has_an_area_or_is_never_for_a_token(app_routes: list[str]) -> None:
    """A route added later must be given an area (or None) in api_tokens.RULES."""
    missing = []
    for path in app_routes:
        try:
            api_tokens.area_of(path)
        except api_tokens.NoRule:
            missing.append(path)
    assert not missing, missing


def test_areas_are_found_by_the_path_as_declared() -> None:
    assert api_tokens.area_of("/api/libraries/{library_id}/files/albums") == "files"
    assert api_tokens.area_of("/api/libraries/{library_id}/library/albums") == "library"
    assert api_tokens.area_of("/api/libraries") == "library"
    assert api_tokens.area_of("/api/sonic/analyser") == "admin"
    assert api_tokens.area_of("/api/s/{token}") is None
    with pytest.raises(api_tokens.NoRule):
        api_tokens.area_of("/api/something-new")


@pytest.fixture
def app_routes() -> list[str]:
    from humpback.api.app import create_app

    paths = create_app().openapi()["paths"]
    found = [p for p in paths if p.startswith("/api")]
    assert len(found) > 300
    return found
