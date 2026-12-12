"""MOAR!: another song by the artist (deep cuts to favourites) or one that sounds alike,
never one already in the queue or added in the last 30 days, and one of each song."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from humpback.player.moar import nearest_the_spot
from tests.fakes import CSRF, FakePlex
from tests.own import owner_with_own_library
from tests.test_sync import owner_with_library


def test_deep_cuts_to_favourites() -> None:
    songs = [(1, 10, None), (2, 500, None), (3, 2000, None), (4, 900, None)]
    # By popularity: 1, 2, 4, 3 (places 0, 1/3, 2/3, 1).
    assert nearest_the_spot(songs, 0)[0] == 1
    assert nearest_the_spot(songs, 1)[0] == 3
    # A favourite of yours counts as much as popularity: 1 rated 10 is mid-way.
    rated = [(1, 10, 10.0), (2, 500, None), (3, 2000, None)]
    assert nearest_the_spot(rated, 0.5)[0] == 1
    assert nearest_the_spot([], 0.5) == []
    assert len(nearest_the_spot(songs, 0.5)) == 3


@pytest.mark.db
async def test_moar_by_the_artist(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    url = f"/api/servers/{sid}/player/moar"

    async def moar(exclude: list[int] | None = None) -> Any:
        return await owner.post(
            url, json={"rating_key": 300, "exclude": exclude or []}, headers=CSRF
        )

    # Paranoid Android: Radiohead's other songs (Karma Police once, whichever version).
    first = await moar()
    assert first.status_code == 200, first.text
    second = (await moar()).json()
    picked = {first.json()["title"].split(" (")[0], second["title"].split(" (")[0]}
    assert picked == {"Karma Police", "Lucky"}
    assert second["artist"] == "Radiohead"
    # Both added lately: nothing new.
    assert (await moar()).status_code == 404
    assert (await owner.get(f"{url}/seen")).json() == {"count": 2}
    assert (await owner.delete(f"{url}/seen", headers=CSRF)).status_code == 204
    assert (await owner.get(f"{url}/seen")).json() == {"count": 0}
    # What's in the queue already isn't picked (nor another version of it).
    only = (await moar([301])).json()
    assert only["title"] == "Lucky"


@pytest.mark.db
async def test_moar_that_sounds_alike(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_own_library(app)
    me = (await owner.get("/api/auth/me")).json()
    prefs = {**me["preferences"], "player": {**me["preferences"]["player"], "moar_mode": "alike"}}
    assert (
        await owner.put("/api/auth/me/preferences", json=prefs, headers=CSRF)
    ).status_code == 200
    url = f"/api/servers/{sid}/player/moar"
    # The closest first: never the very closest (Glory Box), one of the next few.
    plex.library.nearest[300] = [304, 303, 301]
    titles = set()
    for _ in range(2):
        got = await owner.post(url, json={"rating_key": 300}, headers=CSRF)
        assert got.status_code == 200, got.text
        titles.add(got.json()["title"])
    assert titles == {"Lucky", "Karma Police"}
    # No sonic analysis for a song: by the artist instead.
    got = await owner.post(url, json={"rating_key": 303}, headers=CSRF)
    assert got.status_code == 200 and got.json()["artist"] == "Radiohead"


@pytest.mark.db
async def test_moar_that_sounds_alike_by_our_own_analysis(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    """A library Plex can't answer for (Humpback's own) goes by our analysis; here, a Plex
    library with the setting on, which takes the same way."""
    from humpback import sonic_file
    from humpback.config import get_settings
    from humpback.db import get_sessionmaker
    from tests.test_sonic_file import ON_THE_WAY, _folder, results_file

    owner, sid = await owner_with_library(app, plex)
    await _folder()
    results_file(tmp_path / "sonic.db", {k: v for k, v in ON_THE_WAY.items() if k != 305})
    async with get_sessionmaker()() as db:
        await sonic_file.read(db, tmp_path / "sonic.db", get_settings().data_dir)
    me = (await owner.get("/api/auth/me")).json()["preferences"]
    prefs = me | {"player": me["player"] | {"moar_mode": "alike", "own_ears": True}}
    assert (
        await owner.put("/api/auth/me/preferences", json=prefs, headers=CSRF)
    ).status_code == 200
    url = f"/api/servers/{sid}/player/moar"
    # Plex would say Lucky; by our own numbers only Karma Police sounds like it.
    plex.library.nearest[300] = [304, 303]
    got = await owner.post(url, json={"rating_key": 300}, headers=CSRF)
    assert got.status_code == 200 and got.json()["title"].startswith("Karma Police"), got.text
    # A track that hasn't been analysed: Plex's answer, as before.
    plex.library.nearest[305] = [304, 300]
    got = await owner.post(url, json={"rating_key": 305}, headers=CSRF)
    assert got.status_code == 200 and got.json()["rating_key"] == 300, got.text
