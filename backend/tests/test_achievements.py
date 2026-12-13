"""Achievements: unlocked from your numbers, once; celebrated once; can be turned off."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select

from humpback import achievements, kept
from humpback.db import get_sessionmaker
from humpback.db.models import GameRound, OpenServer, Peer, UserAchievement
from humpback.db.models.base import utcnow
from humpback.federation import totals
from tests.fakes import CSRF, FakePlex
from tests.own import connection, owner_with_own_library, signed_in
from tests.test_sync import run_queued_syncs

pytestmark = pytest.mark.db


async def test_achievements(app: FastAPI, plex: FakePlex) -> None:
    owner, _sid = await owner_with_own_library(app)
    me = (await owner.get("/api/auth/me")).json()

    found = (await owner.get("/api/achievements")).json()
    assert found["enabled"] is True
    by_id = {a["id"]: a for a in found["items"]}
    # The owner rated Radiohead and Paranoid Android in Plex: a first rating.
    assert by_id["one-hit-wonder"]["unlocked_at"] is not None
    assert by_id["one-hit-wonder"]["seen"] is False
    # Not yet: 3 of 100 artists, shown as progress.
    roadie = by_id["roadie"]
    assert (roadie["unlocked_at"], roadie["progress"], roadie["goal"]) == (None, 3, 100)
    assert roadie["hint"] == "100 artists in your library"
    # One of six songs rated: 16 %, so Air Guitar (10 %) too.
    assert by_id["air-guitar"]["unlocked_at"] and not by_id["stage-diver"]["unlocked_at"]

    # Ten intros right in a row.
    async with get_sessionmaker()() as db:
        db.add_all(
            [GameRound(user_id=me["id"], mode="song", correct=True, points=10, streak=i)
             for i in range(1, 11)]
        )  # fmt: skip
        await db.commit()
    # The numbers are worked out once an hour for each person: asked again at once, the game
    # isn't in them yet, though what's unlocked already is as it is.
    early = (await owner.get("/api/achievements", params={"new": True})).json()["items"]
    assert "one-hit-wonder" in {a["id"] for a in early}
    assert not {"sound-check", "brown-mms"} & {a["id"] for a in early}
    kept.forget_all()
    new = (await owner.get("/api/achievements", params={"new": True})).json()["items"]
    # Heard so far: some of the library's songs played, so Needle Drop (5 %) and Opening Act
    # (10 %) too.
    assert {a["id"] for a in new} == {
        "one-hit-wonder",
        "air-guitar",
        "sound-check",
        "brown-mms",
        "needle-drop",
        "opening-act",
    }
    # Celebrated: gone from the new ones at once (that isn't kept).
    await owner.post("/api/achievements/seen", json={"ids": [a["id"] for a in new]}, headers=CSRF)
    assert (await owner.get("/api/achievements", params={"new": True})).json()["items"] == []

    # Off for you; off for everyone (admins).
    prefs = {**me["preferences"], "achievements": False}
    await owner.put("/api/auth/me/preferences", json=prefs, headers=CSRF)
    assert (await owner.get("/api/achievements")).json() == {"enabled": False, "items": []}
    prefs["achievements"] = True
    await owner.put("/api/auth/me/preferences", json=prefs, headers=CSRF)
    friend = await signed_in(app, "friend", admin=owner)
    await connection(friend)
    await run_queued_syncs()
    assert (
        await friend.put("/api/admin/achievements", json={"enabled": False}, headers=CSRF)
    ).status_code == 403
    assert (
        await owner.put("/api/admin/achievements", json={"enabled": False}, headers=CSRF)
    ).json() == {"enabled": False}
    assert (await friend.get("/api/achievements")).json()["enabled"] is False
    assert (await owner.get("/api/admin/achievements")).json() == {"enabled": False}


async def test_the_servers_own_achievements_are_everyones(app: FastAPI, plex: FakePlex) -> None:
    owner, _sid = await owner_with_own_library(app)
    friend = await signed_in(app, "friend", admin=owner)
    await connection(friend)
    await run_queued_syncs()

    by_id = {a["id"]: a for a in (await owner.get("/api/achievements")).json()["items"]}
    assert by_id["duet"]["group"] == "network"
    assert (by_id["duet"]["unlocked_at"], by_id["duet"]["progress"]) == (None, 0)

    # The server pairs with another, meets a server of the open network, and has given a
    # thousand answers.
    async with get_sessionmaker()() as db:
        db.add(Peer(name="Other", address="https://other.example", key_id="a" * 32, public_key=""))
        db.add(OpenServer(key_id="b" * 32, public_key="", address="https://b.example", name="B"))
        await totals.add(db, totals.GIVEN, 1000)
        await totals.add(db, totals.PLAYED, 100)
        await db.commit()
    kept.forget_all()
    mine = {a["id"]: a for a in (await owner.get("/api/achievements")).json()["items"]}
    assert all(mine[i]["unlocked_at"] for i in ("duet", "first-contact", "liner-notes"))
    assert mine["borrowed-records"]["unlocked_at"]
    assert (mine["house-guest"]["unlocked_at"], mine["house-guest"]["progress"]) == (None, 100)
    assert (mine["supergroup"]["unlocked_at"], mine["supergroup"]["progress"]) == (None, 1)
    # Everyone on the server has them, from the day the server got there, and celebrates.
    theirs = (await friend.get("/api/achievements", params={"new": True})).json()["items"]
    got = {a["id"]: a for a in theirs}
    assert {"duet", "first-contact", "liner-notes"} <= set(got)
    assert got["duet"]["unlocked_at"] == mine["duet"]["unlocked_at"]

    # The pairing ends: what was reached stays reached, the number is as it is now.
    async with get_sessionmaker()() as db:
        for peer in await db.scalars(select(Peer)):
            await db.delete(peer)
        # (And someone who comes to the server long after isn't told old news.)
        await db.execute(delete(UserAchievement).where(UserAchievement.achievement == "duet"))
        kept_ = await achievements.get_instance_value(db, achievements.SERVER_KEY)
        assert isinstance(kept_, dict)
        long_ago = (utcnow() - achievements.NEWS_FOR * 3).isoformat()
        await achievements.put_instance_value(
            db, achievements.SERVER_KEY, {**kept_, "duet": long_ago}
        )
        await db.commit()
    kept.forget_all()
    later = {a["id"]: a for a in (await friend.get("/api/achievements")).json()["items"]}
    assert later["duet"]["unlocked_at"] is not None and later["duet"]["progress"] == 0
    assert later["duet"]["seen"] is True
