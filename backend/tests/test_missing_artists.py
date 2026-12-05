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


async def test_hide_link_and_clear(app: FastAPI, plex: FakePlex) -> None:
    from sqlalchemy import text

    from plekstender.db import get_sessionmaker
    from plekstender.history.listen_counts import refresh_listen_counts
    from tests.fakes import CSRF

    owner, sid = await owner_with_library(app, plex)
    user_id = (await owner.get("/api/auth/me")).json()["id"]
    when = dt.datetime(2024, 5, 1, 12, tzinfo=dt.UTC)
    await add(
        user_id,
        [
            *[(when, "Muse", "Absolution", "Hysteria")] * 3,
            *[(when, "Portishead Live", "Dummy", "Glory Box")] * 4,
        ],
    )
    url = "/api/stats/missing-artists"
    got = (await owner.get(url, params={"server_id": sid})).json()
    keys = {a["name"]: a["key"] for a in got}
    assert set(keys) == {"Muse", "Portishead Live"}

    # Hidden: off the list, on the hidden list.
    choose = f"{url}/choices"
    hide = {"key": keys["Muse"], "name": "Muse", "choice": "hide"}
    assert (await owner.put(choose, json=hide, headers=CSRF)).status_code == 204
    # Linked to Portishead (101): off the list, and their listens are Portishead's.
    link = {
        "key": keys["Portishead Live"],
        "name": "Portishead Live",
        "choice": "link",
        "server_id": sid,
        "rating_key": 101,
    }
    assert (await owner.put(choose, json=link, headers=CSRF)).status_code == 204
    assert (await owner.get(url, params={"server_id": sid})).json() == []
    choices = (await owner.get(choose)).json()
    assert {(c["name"], c["hidden"], c["linked_to"], c["server_id"]) for c in choices} == {
        ("Muse", True, None, None),
        ("Portishead Live", False, "Portishead", sid),
    }
    async with get_sessionmaker()() as db:
        await refresh_listen_counts(db, user_id)
        await db.commit()
        glory_box = await db.scalar(
            text(
                "SELECT s.listens FROM user_item_state s JOIN tracks t"
                " ON t.server_id = s.server_id AND t.rating_key = s.rating_key"
                " WHERE s.user_id = :u AND t.title = 'Glory Box'"
            ),
            {"u": user_id},
        )
    assert glory_box >= 4  # (the linked name's plays of Glory Box count)

    # Someone else's server, or an artist not there: refused.
    bad = {**link, "rating_key": 999999}
    assert (await owner.put(choose, json=bad, headers=CSRF)).status_code == 404

    # Cleared: back on the list.
    for name in ("Muse", "Portishead Live"):
        clear = {"key": keys[name], "name": name, "choice": "clear"}
        assert (await owner.put(choose, json=clear, headers=CSRF)).status_code == 204
    assert len((await owner.get(url, params={"server_id": sid})).json()) == 2
