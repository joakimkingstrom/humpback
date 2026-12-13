"""The network's figures and its map, between paired servers (humpback.federation.
friends_figures): each server's records of itself, signed as for the open network; taken
when an admin says so, added up and compared with; let go again."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI

from humpback.federation import census, friends_figures
from humpback.federation.signing import key_id, unb64
from tests.fakes import CSRF, FakePlex
from tests.test_census import _ids
from tests.test_census import _record as _counts
from tests.test_friends_words import URL, _kind, _switch, _taken
from tests.test_open_network import Other
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_shared_libraries import _get, _pair
from tests.test_world_map import _record as _shape
from tests.test_world_map import _shares

pytestmark = pytest.mark.db

FIGURES = "figures"


async def test_this_server_gives_its_records(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, _sid = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    assert away.home is not None

    got = await _get(away, friends_figures.PATH)
    assert got.status_code == 200, got.text
    given = got.json()
    # Its counts, signed as for humpback.network; no shape: the library isn't analysed.
    assert given["map"] is None
    Ed25519PublicKey.from_public_bytes(away.home).verify(
        unb64(given["census"]["signature"]), census.SIGNS + given["census"]["record"].encode()
    )
    record = json.loads(given["census"]["record"])
    assert record["from"] == key_id(away.home) and record["counts"]["tracks"] > 0

    # Not counted: none of it goes out.
    put = await owner.put(f"{URL}/census", json={"on": False}, headers=CSRF)
    assert put.status_code == 200
    assert (await _get(away, friends_figures.PATH)).json() == {"census": None, "map": None}

    # Giving turned off for that server: nothing given.
    kind = await _switch(owner, peer, FIGURES, give=False)
    assert (kind["give"], kind["take"]) == (False, False)
    assert (await _get(away, friends_figures.PATH)).status_code == 403


async def test_a_paired_servers_figures_are_added_up(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, _sid = await _library(app, plex, folder)
    away, peer = await _pair(owner, plex)
    given = {"census": _counts(away, _ids(1, 500)), "map": _shape(away, _shares(c10=0.1))}
    asked: list[int] = []

    def give(request: httpx.Request) -> httpx.Response:
        assert away.home is not None
        away._read(request, away.home)
        asked.append(1)
        return httpx.Response(200, json=given)

    plex.router.get(f"{away.address}{friends_figures.PATH}").mock(side_effect=give)

    async def seen() -> tuple[int, int, int, int]:
        figures = (await owner.get(f"{URL}/census")).json()
        shapes = (await owner.get(f"{URL}/map")).json()
        return figures["servers"], figures["paired"], shapes["servers"], shapes["paired"]

    mine = (await owner.get(f"{URL}/census")).json()["added_up"]["tracks"]

    # Not taken until an admin says so.
    await _taken()
    assert asked == [] and await seen() == (1, 0, 0, 0)

    # Taken: its counts added up with this server's, its shape compared with.
    await _switch(owner, peer, FIGURES, take=True)
    await _taken()
    assert await seen() == (2, 1, 1, 1)
    figures = (await owner.get(f"{URL}/census")).json()
    assert figures["added_up"]["tracks"] == mine + 500
    assert figures["known"] == 2
    kind = _kind((await owner.get(URL)).json()["peers"][0], FIGURES)
    assert (kind["held"], kind["offered"], kind["problem"]) == (2, 2, None)

    # Records somebody else signed aren't kept: those held stand.
    given["census"] = _counts(Other("Sly"), _ids(1, 5))
    await _taken()
    kind = _kind((await owner.get(URL)).json()["peers"][0], FIGURES)
    assert kind["problem"] == "Away gave figures it hadn't signed."
    assert await seen() == (2, 1, 1, 1)

    # Not taken any more: only this server's own.
    given["census"] = _counts(away, _ids(1, 500))
    kind = await _switch(owner, peer, FIGURES, take=False)
    assert (kind["take"], kind["held"]) == (False, 0)
    assert await seen() == (1, 0, 0, 0)

    # Taken again, then the pairing ends: its records go with it.
    await _switch(owner, peer, FIGURES, take=True)
    await _taken()
    assert await seen() == (2, 1, 1, 1)
    assert (await away.ask("DELETE", "/federation/pairing")).status_code == 204
    assert await seen() == (1, 0, 0, 0)
