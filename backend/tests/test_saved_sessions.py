"""Sessions saved for later (Play): saved, listed newest first, forgotten after a week or
when resumed, and only ever the account's own."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from plekstender.db import get_sessionmaker
from plekstender.db.models import SavedSession
from tests.fakes import CSRF, FakePlex
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db


def _session(n: int) -> dict[str, Any]:
    return {
        "label": f"Library radio {n}",
        "source": {"kind": "station", "station": "/library/sections/3/stations/1"},
        "queue_id": 900 + n,
        "item_id": 7,
        "position": 81.5,
        "songs": [
            {"rating_key": 300, "title": "Airbag", "artist": "Radiohead", "thumb": "/t/1"},
            {"rating_key": 301, "title": "Paranoid Android", "artist": "Radiohead"},
        ],
    }


async def test_sessions(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/sessions"
    assert (await owner.get(base)).json() == []

    first = await owner.post(base, json=_session(1), headers=CSRF)
    assert first.status_code == 201, first.text
    saved = first.json()
    assert saved["songs"][1] == {
        "rating_key": 301,
        "title": "Paranoid Android",
        "artist": "Radiohead",
        "thumb": None,
    }
    assert saved["source"]["kind"] == "station"
    made = dt.datetime.fromisoformat(saved["created_at"])
    assert dt.datetime.fromisoformat(saved["expires_at"]) - made == dt.timedelta(days=7)

    await owner.post(base, json=_session(2), headers=CSRF)
    listed = (await owner.get(base)).json()
    assert [s["label"] for s in listed] == ["Library radio 2", "Library radio 1"]

    # A week old: gone.
    async with get_sessionmaker()() as db:
        await db.execute(
            update(SavedSession)
            .where(SavedSession.id == saved["id"])
            .values(created_at=dt.datetime.now(dt.UTC) - dt.timedelta(days=8))
        )
        await db.commit()
    assert [s["label"] for s in (await owner.get(base)).json()] == ["Library radio 2"]

    # Resumed (forgotten).
    other = listed[0]["id"]
    assert (await owner.delete(f"{base}/{other}", headers=CSRF)).status_code == 204
    assert (await owner.delete(f"{base}/{other}", headers=CSRF)).status_code == 404
    assert (await owner.get(base)).json() == []

    # Another server (or someone else's): not found.
    assert (await owner.get("/api/servers/99999/player/sessions")).status_code == 404


async def test_only_the_newest_are_kept(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/sessions"
    for n in range(22):
        assert (await owner.post(base, json=_session(n), headers=CSRF)).status_code == 201
    listed = (await owner.get(base)).json()
    assert len(listed) == 20
    assert listed[0]["label"] == "Library radio 21"
    assert listed[-1]["label"] == "Library radio 2"


async def test_a_session_needs_its_song(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    body = {**_session(1), "songs": []}
    resp = await owner.post(f"/api/servers/{sid}/player/sessions", json=body, headers=CSRF)
    assert resp.status_code == 422


async def test_a_session_keeps_its_station(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/sessions"
    station = {
        "id": None,
        "name": "Your library, tuned",
        "spec": {"source": {"kind": "library"}, "dj": "arc"},
        "rules": {"queue": "next", "skip": False, "back": False},
        "played": [300, 301],
        "elapsed_s": 1800,
    }
    body = {**_session(1), "source": None, "station": station}
    made = await owner.post(base, json=body, headers=CSRF)
    assert made.status_code == 201, made.text
    kept = (await owner.get(base)).json()[0]["station"]
    assert kept["name"] == "Your library, tuned" and kept["played"] == [300, 301]
    assert kept["spec"]["dj"] == "arc" and kept["rules"]["skip"] is False
    assert kept["elapsed_s"] == 1800
    # Without one, none.
    await owner.post(base, json=_session(2), headers=CSRF)
    assert (await owner.get(base)).json()[0]["station"] is None
