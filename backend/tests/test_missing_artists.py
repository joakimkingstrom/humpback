"""Scrobbled, not in your library: the artists the history has most listens of that the
library doesn't have (a credit with someone else counts as the first artist's)."""

from __future__ import annotations

import datetime as dt

import pytest
from fastapi import FastAPI

from tests.fakes import FakePlex
from tests.test_insights import add
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db


async def test_scrobbled_not_in_the_library(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    user_id = (await owner.get("/api/auth/me")).json()["id"]
    when = dt.datetime(2024, 5, 1, 12, tzinfo=dt.UTC)
    plays = [
        *[(when, "Muse", "Absolution", "Hysteria")] * 3,
        *[(when, "Massive Attack", "Mezzanine", "Teardrop")] * 5,
        # In the library (Radiohead), and Portishead with a guest: not missing.
        *[(when, "Radiohead", "OK Computer", "Airbag")] * 9,
        *[(when, "Portishead feat. Someone", "Dummy", "Roads")] * 7,
        (when + dt.timedelta(days=1), "Florence and the Machine", "Lungs", "Dog Days"),
    ]
    await add(user_id, plays)
    got = (await owner.get("/api/stats/missing-artists", params={"server_id": sid})).json()
    assert [(a["name"], a["listens"]) for a in got] == [
        ("Massive Attack", 5),
        ("Muse", 3),
        ("Florence and the Machine", 1),
    ]
    one = (
        await owner.get("/api/stats/missing-artists", params={"server_id": sid, "limit": 1})
    ).json()
    assert [a["name"] for a in one] == ["Massive Attack"]
