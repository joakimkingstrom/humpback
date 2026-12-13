"""Which of fanart.tv's pictures people chose for artists, over the open network: counted
for what's popular (humpback.federation.open_pictures)."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import artist_art
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import OpenPicture
from humpback.federation import friends_pictures, open_network, open_pictures, signing, standing
from tests.fakes import CSRF, FakePlex
from tests.test_federation import _public
from tests.test_friends_pictures import ELSEWHERE, _chosen_here, _counts
from tests.test_open_analysis import _stands
from tests.test_open_network import Other, _me, _net, _on
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library
from tests.test_said import PORTISHEAD, RADIOHEAD, _artists

pytestmark = pytest.mark.db

URL = "/api/federation/pictures"


async def _take(others: tuple[Other, ...], me: Any) -> None:
    rng = random.Random(1)  # noqa: S311
    async with _net(*others) as http:
        for other in others:
            for _ in range(4):
                async with get_sessionmaker()() as db:
                    row = await db.get(standing.OpenServer, other.id)
                    assert row is not None
                    await open_pictures.take(db, http, get_settings(), me, row, rng)
                    await db.commit()
                open_network.places = open_network.rounds.Places()


async def _recount() -> None:
    async with get_sessionmaker()() as db:
        await friends_pictures.recount(db, get_settings())
        await db.commit()


async def test_choices_of_servers_with_standing_are_counted(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    await _artists(sid)
    for left in artist_art.folder(get_settings()).glob("*"):
        if left.is_file():
            left.unlink()
    await _on()
    me = await _me()
    view = {"spot": 0.3, "zoom": 1.5, "across": 0.4}
    one, two, new = Other("One"), Other("Two"), Other("New")
    one.chose = {
        f"pictures/{RADIOHEAD}": {"background": {"id": "21", "view": view}, "logo": {"id": "12"}},
        f"pictures/{PORTISHEAD}": {"background": "upload"},  # (not fanart.tv's: nothing)
        f"pictures/{ELSEWHERE}": {"logo": {"id": "5"}},  # (not an artist here)
    }
    two.chose = {f"pictures/{RADIOHEAD}": {"background": {"id": "21", "view": view}}}
    new.chose = {f"pictures/{RADIOHEAD}": {"logo": {"id": "99"}}}  # (no standing)
    others = (one, two, new)
    nets = {o.address: f"10.{n}.0.0/16" for n, o in enumerate(others)}

    async def network_of(address: str) -> str | None:
        return nets.get(address)

    monkeypatch.setattr(standing, "network_of", network_of)
    async with get_sessionmaker()() as db, _net(*others) as http:
        for other in others:
            await open_network.add(db, http, me, other.address)
        await db.commit()
    for other in (one, two):
        await _stands(other)

    await _take(others, me)
    assert new.chose_asked == []
    assert len(one.chose_asked) == len(set(one.chose_asked)) >= 1
    async with get_sessionmaker()() as db:
        kept = {(r.mbid, r.server) for r in await db.scalars(select(OpenPicture))}
    assert kept == {(RADIOHEAD, one.id), (RADIOHEAD, two.id)}

    # Counted: each server once.
    await _recount()
    assert await _counts() == {
        (RADIOHEAD, "background", "21", 2, json.dumps(view, sort_keys=True)),
        (RADIOHEAD, "logo", "12", 1, "null"),
    }
    seen = (await owner.get(URL)).json()
    assert seen == {"give": True, "take": True, "given": 0, "artists": 1, "servers": 2}

    # Taking turned off: not counted any more.
    got = await owner.put(URL, json={"take": False}, headers=CSRF)
    assert got.status_code == 200, got.text
    assert got.json()["take"] is False
    await _recount()
    assert await _counts() == set()
    await owner.put(URL, json={"take": True}, headers=CSRF)

    # Given: only what was chosen here from fanart.tv (an upload stays here).
    _chosen_here(PORTISHEAD, "logo", "33")
    _chosen_here(RADIOHEAD, "background", "upload")
    known = (await owner.get("/.well-known/humpback")).json()
    asker = Other("Asker")

    async def ask(bucket: int) -> Any:
        body = json.dumps(
            {"name": "Asker", "address": asker.address,
             "key": signing.b64(_public(asker.private)), "bucket": bucket}
        ).encode()  # fmt: skip
        headers = signing.sign(
            asker.private, asker.id, method="POST", path=open_pictures.PATH, body=body,
            to=known["network"]["key_id"],
        )  # fmt: skip
        open_network.places = open_network.rounds.Places()
        headers["content-type"] = "application/json"
        return await owner.post(open_pictures.PATH, content=body, headers=headers)

    given: dict[str, Any] = {}
    for key in (f"pictures/{PORTISHEAD}", f"pictures/{RADIOHEAD}"):
        got = await ask(friends_pictures.bucket(key))
        assert got.status_code == 200, got.text
        given.update(dict(got.json()["items"]))
    assert given == {f"pictures/{PORTISHEAD}": {"logo": {"id": "33"}}}

    # Giving turned off: nothing.
    await owner.put(URL, json={"give": False}, headers=CSRF)
    got = await ask(friends_pictures.bucket(f"pictures/{PORTISHEAD}"))
    assert got.status_code != 200
