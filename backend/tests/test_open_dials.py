"""What listeners taught the dials, over the open network: a direction in a model's
numbers, used where servers with standing point about the same way
(humpback.federation.open_dials)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI

from humpback import sonic_rounds
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import NetworkDial, OpenServer, SonicImport
from humpback.federation import open_dials, open_network, signing, standing
from tests.fakes import CSRF, FakePlex
from tests.test_federation import _public
from tests.test_open_analysis import _stands
from tests.test_open_network import Other, _me, _net, _on
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library

pytestmark = pytest.mark.db

MODEL = "laion-clap/abc123/track"


def _near(base: Any, rng: Any, noise: float = 0.05) -> Any:
    return open_dials.unit(base + rng.normal(0, noise, size=len(base)))


def test_the_direction_networks_agree_on() -> None:
    rng = np.random.default_rng(1)
    base = open_dials.unit(rng.normal(size=32))
    assert open_dials.middle({"a": [base], "b": [base]}) is None  # (two networks)
    found = open_dials.middle({n: [_near(base, rng)] for n in "abc"})
    assert found is not None and found[1] == 3 and float(found[0] @ base) > 0.95
    # One pointing the other way isn't counted, and without it there aren't three.
    assert open_dials.middle({"a": [base], "b": [base], "c": [-base]}) is None
    found = open_dials.middle({"a": [base], "b": [base], "c": [-base], "d": [base]})
    assert found is not None and found[1] == 3
    # Many servers on one network count once.
    assert open_dials.middle({"a": [base] * 5, "b": [-base], "c": [-base]}) is None


def test_only_a_dial_taught_well_enough_here_is_given() -> None:
    weights = np.arange(1.0, 33.0)
    good = sonic_rounds.Dial(answers=60, decided=50, clap=(0.82, weights))
    given = open_dials.own_word(good, MODEL)
    assert given is not None and (given["model"], given["answers"]) == (MODEL, 50)
    back = open_dials._unb64(given["direction"])
    assert abs(float(np.linalg.norm(back)) - 1) < 1e-5
    assert open_dials.own_word(good, None) is None  # (no model here)
    poor = sonic_rounds.Dial(answers=60, decided=50, clap=(0.6, weights))
    assert open_dials.own_word(poor, MODEL) is None
    guessed = sonic_rounds.Dial(answers=0, decided=0, clap=(0.9, weights), guess=True)
    assert open_dials.own_word(guessed, MODEL) is None


async def test_directions_several_servers_point_alike_are_used(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    await _on()
    me = await _me()
    monkeypatch.setattr(open_dials, "model", lambda _data_dir: MODEL)
    rng = np.random.default_rng(2)
    base = open_dials.unit(rng.normal(size=32))

    def said(dial: str, vector: Any, model: str = MODEL, agreement: float = 0.8) -> list[Any]:
        return [dial, model, 40, agreement, open_dials._b64(vector)]

    one, two, three, new = Other("One"), Other("Two"), Other("Three"), Other("New")
    one.dials = [said("heavy", _near(base, rng)), said("energy", rng.normal(size=32))]
    two.dials = [said("heavy", _near(base, rng)), said("heavy", base, model="another/1/track")]
    three.dials = [
        said("heavy", _near(base, rng)),
        said("mine", base),  # (a dial of its own: means nothing here)
        said("energy", base, agreement=0.4),  # (too poor to keep)
    ]
    new.dials = [said("heavy", -base)]  # no standing: not asked
    others = (one, two, three, new)
    nets = {o.address: f"10.{n}.0.0/16" for n, o in enumerate(others)}

    async def network_of(address: str) -> str | None:
        return nets.get(address)

    monkeypatch.setattr(standing, "network_of", network_of)
    async with get_sessionmaker()() as db, _net(*others) as http:
        for other in others:
            await open_network.add(db, http, me, other.address)
        await db.commit()
    for other in (one, two, three):
        await _stands(other)

    async def takes() -> int:
        kept = 0
        async with _net(*others) as http:
            for other in others:
                async with get_sessionmaker()() as db:
                    row = await db.get(OpenServer, other.id)
                    assert row is not None
                    kept += await open_dials.take(db, http, get_settings(), me, row)
                    await db.commit()
                open_network.places = open_network.rounds.Places()
        return kept

    assert await takes() == 4  # (one's two, two's and three's heavy)
    assert await takes() == 0 and one.dials_asked == 1  # (once a week)
    assert new.dials_asked == 0
    data_dir = get_settings().data_dir
    async with get_sessionmaker()() as db:
        assert await open_dials.apply(db, data_dir) == 1
        await db.commit()
        heavy = await open_dials.direction(db, data_dir, "heavy")
        assert heavy is not None and float(heavy @ base) > 0.95
        assert await open_dials.direction(db, data_dir, "energy") is None
    seen = (await owner.get("/api/federation/analysis")).json()
    assert seen["dials_said"] == {"heavy": 3, "energy": 1}
    assert seen["dials_agreed"] == {"heavy": 3} and seen["dials_given"] == []

    # Given is only what this server's own listeners taught (kept by the dials' hourly look).
    mine = open_dials.own_word(
        sonic_rounds.Dial(answers=30, decided=25, clap=(0.9, base * 3)), MODEL
    )
    async with get_sessionmaker()() as db:
        kept = {"heavy": {"given": mine}, "energy": {"given": None}}
        db.add(SonicImport(library_id=sid, imported_at=dt.datetime.now(dt.UTC), dials=kept))
        await db.commit()
    said_ = (await owner.get("/.well-known/humpback")).json()
    asker = Other("Asker")

    async def ask() -> Any:
        body = json.dumps(
            {"name": "Asker", "address": asker.address, "key": signing.b64(_public(asker.private))}
        ).encode()
        headers = signing.sign(
            asker.private, asker.id, method="POST", path=open_dials.PATH, body=body,
            to=said_["network"]["key_id"],
        )  # fmt: skip
        open_network.places = open_network.rounds.Places()
        return await owner.post(
            open_dials.PATH, content=body, headers={**headers, "content-type": "application/json"}
        )

    assert mine is not None
    got = (await ask()).json()["items"]
    assert got == [["heavy", MODEL, 25, 0.9, mine["direction"]]]

    # A stopped server's word goes, and with it the agreement.
    async with get_sessionmaker()() as db:
        row = await db.get(OpenServer, three.id)
        assert row is not None
        await standing.stop(db, row, standing.utcnow())
        await db.commit()
        assert await db.get(NetworkDial, ("heavy", MODEL, three.id)) is None
        assert await open_dials.apply(db, data_dir) == 0
        await db.commit()
        assert await open_dials.direction(db, data_dir, "heavy") is None

    # Turned off with the sound analysis's switches.
    put = await owner.put("/api/federation/analysis", json={"give": False}, headers=CSRF)
    assert put.status_code == 200
    assert (await ask()).status_code == 404
