"""Notifications: raised from connection statuses, once per problem, cleared when fixed."""

from __future__ import annotations

import datetime as dt
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from humpback.api.routes import statuses
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Notification, ScrobbleTarget, User
from humpback.notifications import check
from tests.fakes import CSRF, FakePlex
from tests.own import connection, owner_with_own_library, signed_in
from tests.test_sync import run_queued_syncs

pytestmark = pytest.mark.db


async def run_check() -> int:
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        return await check(db, http, get_settings())


async def test_notifications(app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "searxng_url", "http://searxng:8080")
    monkeypatch.setattr(statuses, "_searxng", None)
    searxng = plex.router.get("http://searxng:8080/healthz").mock(return_value=httpx.Response(500))
    owner, _ = await owner_with_own_library(app)  # the first user: an admin
    friend = await signed_in(app, "friend", admin=owner)
    await connection(friend)
    await run_queued_syncs()
    async with get_sessionmaker()() as db:
        owner_id = await db.scalar(select(User.id).where(User.username == "owner"))
        db.add(ScrobbleTarget(
            user_id=owner_id, kind="listenbrainz", service="koito", api_url="https://koito.example",
            token_enc="x", enabled_at=dt.datetime.now(dt.UTC), submitted_through_id=0, sent_count=0,
            paused=False, last_error="Koito answered 502.",
        ))  # fmt: skip
        await db.commit()

    assert await run_check() == 2  # Koito (the owner's) and SearXNG (the instance's)
    mine = (await owner.get("/api/notifications")).json()
    assert mine["unread"] == 2
    by_title = {n["title"]: n for n in mine["items"]}
    koito = by_title["Koito needs a look"]
    assert (koito["detail"], koito["link"], koito["instance"]) == (
        "Koito answered 502.",
        "/settings/you/account/scrobbling",
        False,
    )
    assert by_title["SearXNG (image search) isn't working"]["instance"] is True
    # Not an admin, not theirs: the friend sees none of these.
    assert (await friend.get("/api/notifications")).json() == {"items": [], "unread": 0}

    # Read; the same problem again doesn't pile up or come back unread...
    await owner.post("/api/notifications/read", json={}, headers=CSRF)
    assert await run_check() == 2
    again = (await owner.get("/api/notifications")).json()
    assert (len(again["items"]), again["unread"]) == (2, 0)
    # ...but getting worse does.
    async with get_sessionmaker()() as db:
        await db.execute(
            update(ScrobbleTarget).values(paused=True, last_error="Koito rejected the token.")
        )
        await db.commit()
    await run_check()
    worse = (await owner.get("/api/notifications")).json()
    assert worse["unread"] == 1
    assert {n["title"] for n in worse["items"]} >= {"Koito isn't working"}

    # Dismissed for one admin; hidden for every admin.
    koito_id = next(n["id"] for n in worse["items"] if n["title"].startswith("Koito"))
    searx_id = next(n["id"] for n in worse["items"] if n["title"].startswith("SearXNG"))
    assert (
        await owner.post(f"/api/notifications/{koito_id}/dismiss", headers=CSRF)
    ).status_code == 204
    assert (
        await friend.post(f"/api/notifications/{searx_id}/hide", headers=CSRF)
    ).status_code == 404
    assert (
        await owner.post(f"/api/notifications/{searx_id}/hide", headers=CSRF)
    ).status_code == 204
    assert (await owner.get("/api/notifications")).json()["items"] == []

    # Fixed: resolved by itself; it comes back (unread) if it happens again.
    searxng.mock(return_value=httpx.Response(200, text="OK"))
    monkeypatch.setattr(statuses, "_searxng", None)
    async with get_sessionmaker()() as db:
        await db.execute(update(ScrobbleTarget).values(paused=False, last_error=None))
        await db.commit()
    assert await run_check() == 0
    searxng.mock(return_value=httpx.Response(500))
    monkeypatch.setattr(statuses, "_searxng", None)
    assert await run_check() == 1
    back = (await owner.get("/api/notifications")).json()
    # SearXNG is back (hidden before, but this is a new occurrence); Koito stays dismissed.
    assert [(n["title"], n["read"], n["resolved_at"]) for n in back["items"]] == [
        ("SearXNG (image search) isn't working", False, None)
    ]
    assert back["unread"] == 1


async def test_a_fixed_problem_leaves_the_bell(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "searxng_url", "http://searxng:8080")
    monkeypatch.setattr(statuses, "_searxng", None)
    searxng = plex.router.get("http://searxng:8080/healthz").mock(return_value=httpx.Response(500))
    owner, _ = await owner_with_own_library(app)
    assert await run_check() == 1
    [problem] = (await owner.get("/api/notifications")).json()["items"]
    assert problem["title"] == "SearXNG (image search) isn't working"

    searxng.mock(return_value=httpx.Response(200, text="OK"))
    monkeypatch.setattr(statuses, "_searxng", None)
    assert await run_check() == 0
    assert (await owner.get("/api/notifications")).json() == {"items": [], "unread": 0}


async def test_several_of_a_type_close_together_are_one(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await owner_with_own_library(app)
    now = dt.datetime.now(dt.UTC)

    async def add(key: str, title: str, hours_ago: float, *, instance: bool = False) -> None:
        async with get_sessionmaker()() as db:
            me = await db.scalar(select(User.id).where(User.username == "owner"))
            at = now - dt.timedelta(hours=hours_ago)
            db.add(Notification(
                key=key, user_id=None if instance else me, level="info", title=title,
                detail=f"About {key}", link="/somewhere", first_at=at, updated_at=at,
            ))  # fmt: skip
            await db.commit()

    async def bell() -> dict[str, Any]:
        found: dict[str, Any] = (await owner.get("/api/notifications")).json()
        return found

    await add("new-music:1:a", "New in your library: 2 albums", 9)
    await add("new-music:1:b", "New in your library: 1 album", 4)
    await add("gigs:went:1:5", "Did you go to Radiohead?", 3)
    await add("new-music:1:old", "New in your library: 7 albums", 30)  # too long before
    await add("shared:offer:1", "Away shares a library with you", 2)
    await add("shared:offer:2", "Home shares a library with you", 2.5)  # each has its Add

    listed = await bell()
    assert [n["title"] for n in listed["items"]] == [
        "Away shares a library with you",
        "Home shares a library with you",
        "Did you go to Radiohead?",
        "New in your library",
        "New in your library: 7 albums",
    ]
    assert listed["unread"] == 5
    one = listed["items"][3]
    assert (len(one["ids"]), one["detail"]) == (2, None)
    assert one["parts"] == [
        {"title": "1 album", "detail": "About new-music:1:b"},
        {"title": "2 albums", "detail": "About new-music:1:a"},
    ]
    alone = listed["items"][2]
    assert (alone["ids"], alone["parts"]) == ([alone["id"]], [])

    # Read, then one more comes: it joins them, and they're unread again.
    await owner.post("/api/notifications/read", json={}, headers=CSRF)
    await add("new-music:1:c", "New in your library: 1 new artist", 0)
    listed = await bell()
    assert listed["unread"] == 1
    one = listed["items"][0]
    assert (one["read"], [p["title"] for p in one["parts"]]) == (
        False,
        ["1 new artist", "1 album", "2 albums"],
    )

    # Dismissed: all of them, and the next one starts again alone.
    for i in one["ids"]:
        await owner.post(f"/api/notifications/{i}/dismiss", headers=CSRF)
    await add("new-music:1:d", "New in your library: 3 albums", 0)
    titles = [n["title"] for n in (await bell())["items"]]
    assert "New in your library: 3 albums" in titles and "New in your library" not in titles

    # The instance's say how many, with each one's own part of its title.
    await add("stuck:plugin-update:x", "An update for X", 1, instance=True)
    await add("stuck:plugin-update:y", "An update for Y", 1.5, instance=True)
    update = next(n for n in (await bell())["items"] if n["title"] == "Updates for 2 plugins")
    assert (update["instance"], [p["title"] for p in update["parts"]]) == (True, ["X", "Y"])
