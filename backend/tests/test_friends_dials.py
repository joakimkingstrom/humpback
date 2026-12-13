"""What listeners taught the dials, between paired servers (humpback.federation.
friends_dials): given as a server's own listeners taught it, signed; taken when an admin
says so, before what the open network agrees on; let go again."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI

from humpback import sonic_rounds
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.instance import put_instance_value
from humpback.db.models import SonicImport
from humpback.federation import friends_dials, open_dials, signing
from humpback.federation.signing import key_id, unb64
from tests.fakes import FakePlex
from tests.test_federation import Away
from tests.test_friends_words import URL, _kind, _switch, _taken
from tests.test_open_dials import MODEL
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_shared_libraries import _get, _pair

pytestmark = pytest.mark.db

DIALS = "dials"


class Teacher:
    """What Away's listeners taught the dials, as it gives them to the app."""

    def __init__(self, away: Away, plex: FakePlex, items: list[list[Any]]) -> None:
        self.away = away
        self.items = items
        self.asked = 0
        plex.router.get(f"{away.address}{friends_dials.PATH}").mock(side_effect=self._pack)

    def _pack(self, request: httpx.Request) -> httpx.Response:
        assert self.away.home is not None
        self.away._read(request, self.away.home)
        self.asked += 1
        pack = {
            "from": self.away.id,
            "made": dt.datetime.now(dt.UTC).isoformat(),
            "items": self.items,
        }
        body = json.dumps(pack, sort_keys=True, separators=(",", ":"))
        signature = signing.b64(self.away.private.sign(friends_dials.SIGNS + body.encode()))
        return httpx.Response(200, json={"pack": body, "signature": signature})


async def _direction(dial: str = "heavy") -> Any:
    async with get_sessionmaker()() as db:
        return await open_dials.direction(db, get_settings().data_dir, dial)


async def test_this_server_gives_what_its_listeners_taught(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    base = open_dials.unit(np.random.default_rng(3).normal(size=512))
    mine = open_dials.own_word(
        sonic_rounds.Dial(answers=30, decided=25, clap=(0.9, base * 3)), MODEL
    )
    assert mine is not None
    async with get_sessionmaker()() as db:
        kept = {"heavy": {"given": mine}, "energy": {"given": None}}
        db.add(SonicImport(library_id=sid, imported_at=dt.datetime.now(dt.UTC), dials=kept))
        await db.commit()
    away, peer = await _pair(owner, plex)
    assert away.home is not None

    got = await _get(away, friends_dials.PATH)
    assert got.status_code == 200, got.text
    answer = got.json()
    Ed25519PublicKey.from_public_bytes(away.home).verify(
        unb64(answer["signature"]), friends_dials.SIGNS + answer["pack"].encode()
    )
    pack = json.loads(answer["pack"])
    assert pack["from"] == key_id(away.home)
    assert pack["items"] == [["heavy", MODEL, 25, 0.9, mine["direction"]]]

    # Giving turned off for that server: nothing given.
    kind = await _switch(owner, peer, DIALS, give=False)
    assert (kind["give"], kind["take"]) == (False, False)
    assert (await _get(away, friends_dials.PATH)).status_code == 403


async def test_a_paired_servers_dials_come_first(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, _sid = await _library(app, plex, folder)
    monkeypatch.setattr(open_dials, "model", lambda _data_dir: MODEL)
    rng = np.random.default_rng(5)
    base = open_dials.unit(rng.normal(size=512))
    other = open_dials.unit(rng.normal(size=512))
    away, peer = await _pair(owner, plex)
    teacher = Teacher(
        away,
        plex,
        [
            ["heavy", MODEL, 40, 0.85, open_dials._b64(base)],
            ["energy", "another/1/track", 40, 0.85, open_dials._b64(other)],  # (another model)
            ["energy", MODEL, 3, 0.85, open_dials._b64(other)],  # (too few answers)
            ["loud", MODEL, 40, 0.85, open_dials._b64(other)],  # (no such dial)
        ],
    )

    # Not taken until an admin says so.
    await _taken()
    assert teacher.asked == 0 and await _direction() is None

    # Taken: what's in this server's model, said with enough answers.
    await _switch(owner, peer, DIALS, take=True)
    await _taken()
    assert teacher.asked == 1
    found = await _direction()
    assert found is not None and float(found @ base) > 0.999
    assert await _direction("energy") is None
    kind = _kind((await owner.get(URL)).json()["peers"][0], DIALS)
    assert (kind["held"], kind["offered"], kind["problem"]) == (1, 4, None)

    # Asked once a day.
    await _taken()
    assert teacher.asked == 1

    # It comes before what humpback.network agrees on.
    agreed = {"heavy": {"model": MODEL, "networks": 3, "direction": [float(x) for x in other]}}
    async with get_sessionmaker()() as db:
        await put_instance_value(db, open_dials.KEPT_KEY, agreed)
        await db.commit()
    found = await _direction()
    assert found is not None and float(found @ base) > 0.999

    # Not taken any more: the network's again.
    kind = await _switch(owner, peer, DIALS, take=False)
    assert (kind["take"], kind["held"]) == (False, 0)
    found = await _direction()
    assert found is not None and float(found @ other) > 0.999

    # Taken again, then the pairing ends: its word goes with it.
    await _switch(owner, peer, DIALS, take=True)
    await _taken()
    assert teacher.asked == 2
    found = await _direction()
    assert found is not None and float(found @ base) > 0.999
    assert (await away.ask("DELETE", "/federation/pairing")).status_code == 204
    found = await _direction()
    assert found is not None and float(found @ other) > 0.999
