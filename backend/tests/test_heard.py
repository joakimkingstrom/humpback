"""Heard so far: each song once, whatever versions it has; played anywhere counts."""

from __future__ import annotations

from fastapi import FastAPI
from sqlalchemy import text

from plekstender.db import get_sessionmaker
from plekstender.history import heard
from plekstender.history.heard import share
from tests.fakes import FakePlex
from tests.test_sync import owner_with_library


def test_the_share() -> None:
    assert share(0, 0) == 0
    assert share(1, 3) == 33
    assert share(99, 100) == 99
    assert share(100, 100) == 100


async def test_heard_so_far(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/library/heard"
    before = (await owner.get(url)).json()
    # Six tracks, but Karma Police twice (an original and a remaster): five songs.
    assert before["songs"] == 5
    assert 0 < before["heard"] < 5
    assert before["share"] == 100 * before["heard"] // 5
    # Every track played (in the history, say): all heard.
    async with get_sessionmaker()() as db:
        await db.execute(text("UPDATE user_item_state SET listens = 1 WHERE item_type = 'track'"))
        await db.commit()
    # (The numbers move slowly and take a look at every track to work out: each person's are
    # kept an hour. Asked again at once, they're as they were.)
    assert (await owner.get(url)).json() == before
    heard.forget()
    after = (await owner.get(url)).json()
    assert (after["heard"], after["songs"], after["share"]) == (5, 5, 100)
    # Artists and albums: heard when any of their tracks was (their own plays, as counted).
    assert before["artists"] == 3 and before["albums"] == 4
    assert 0 < before["artists_heard"] <= 3 and 0 < before["albums_heard"] <= 4
