"""Plekstender's radio: the stations (three ready-made, given out once), and the engine's next
songs (never one already played, what's left out stays out, the bridge's songs leading the
way, the energy arc)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI

from plekstender.player.radio import arc_energy, bridge_length, evenly
from tests.fakes import CSRF, FakePlex
from tests.test_sync import owner_with_library


def test_the_arc_and_the_bridge() -> None:
    # Calmer at the start, loud after half an hour, back down a quarter of an hour later.
    assert arc_energy(0) == -1
    assert arc_energy(30 * 60) == 2
    assert arc_energy(45 * 60) == -1
    assert arc_energy(15 * 60) in (0, 1)
    # A short way between two songs: a song or two; a long way: up to five.
    assert [bridge_length(n) for n in (0, 1, 3, 8, 15, 25, 60)] == [0, 1, 1, 2, 3, 4, 5]
    assert evenly([1, 2, 3, 4, 5, 6], 2) == [2, 4]
    assert evenly([1, 2], 5) == [1, 2]
    assert evenly([], 3) == []


@pytest.mark.db
async def test_stations(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/radio/stations"
    first = (await owner.get(url)).json()
    assert [(s["ready_made"], s["name"]) for s in first] == [
        ("library", "Your library, tuned"),
        ("real", "Real radio"),
        ("rediscover", "Rediscover"),
    ]
    assert first[1]["rules"] == {"queue": "next", "skip": False, "back": False}
    assert first[2]["source"]["kind"] == "rediscover"

    # Deleted, a ready-made one stays gone.
    assert (await owner.delete(f"{url}/{first[1]['id']}", headers=CSRF)).status_code == 204
    assert len((await owner.get(url)).json()) == 2

    body: dict[str, Any] = {
        "name": "Calm, no Radiohead",
        "source": {"kind": "library"},
        "dj": "none",
        "left_out": [{"kind": "artist", "key": 100, "name": "Radiohead"}],
        "dials": {"energy": -2, "popularity": 0, "rating": 0},
        "rules": {"queue": "hidden", "skip": True, "back": False},
    }
    made = await owner.post(url, json=body, headers=CSRF)
    assert made.status_code == 201, made.text
    station = made.json()
    assert station["left_out"][0]["name"] == "Radiohead" and station["ready_made"] is None
    edited = await owner.put(f"{url}/{station['id']}", json={**body, "dj": "arc"}, headers=CSRF)
    assert edited.json()["dj"] == "arc"
    assert [s["name"] for s in (await owner.get(url)).json()][-1] == "Calm, no Radiohead"
    assert (await owner.put(f"{url}/999999", json=body, headers=CSRF)).status_code == 404


@pytest.mark.db
async def test_next_songs(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/servers/{sid}/radio/next"
    library = {"source": {"kind": "library"}, "dj": "none"}

    got = await owner.post(url, json={"station": library, "count": 3}, headers=CSRF)
    assert got.status_code == 200, got.text
    songs = [s["rating_key"] for s in got.json()["songs"]]
    assert len(songs) == 3 and len(set(songs)) == 3

    # Never one already played.
    again = await owner.post(
        url, json={"station": library, "history": songs, "count": 2}, headers=CSRF
    )
    assert not set(songs) & {s["rating_key"] for s in again.json()["songs"]}

    # What's left out stays out: no Radiohead (artist 100).
    calm = {**library, "left_out": [{"kind": "artist", "key": 100, "name": "Radiohead"}]}
    left = await owner.post(url, json={"station": calm, "count": 5}, headers=CSRF)
    artists = {s["artist"] for s in left.json()["songs"]}
    assert artists and "Radiohead" not in artists


@pytest.mark.db
async def test_the_bridge_leads_the_way(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    # Nothing sounds like Paranoid Android, so the next song comes from anywhere, and the
    # sonic path from it to that song gives the songs between.
    plex.library.nearest[300] = []
    for end in (301, 302, 303, 304, 305):  # (whichever it picks)
        plex.library.paths[(300, end)] = [300, *[k for k in (303, 304, 301) if k != end], end]
    station = {"source": {"kind": "library"}, "dj": "bridge"}
    got = await owner.post(
        f"/api/servers/{sid}/radio/next",
        json={"station": station, "history": [300], "count": 1},
        headers=CSRF,
    )
    songs = got.json()["songs"]
    assert songs[-1]["bridge"] is False  # the pick, after the songs leading to it
    assert songs[0]["bridge"] is True and len(songs) >= 2
    assert 300 not in {s["rating_key"] for s in songs}
