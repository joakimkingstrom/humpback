"""How sources rate albums, over the open network: used where servers with standing say
about the same (humpback.federation.album_ratings)."""

from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import Album, AlbumRating, NetworkAlbumRating, OpenServer
from humpback.federation import album_ratings, open_network, signing, standing
from tests.fakes import CSRF, FakePlex
from tests.test_federation import _public
from tests.test_open_analysis import _stands
from tests.test_open_network import Other, _me, _net, _on
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library

pytestmark = pytest.mark.db

A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
C = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
GONE = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
CB, DG = "critiquebrainz", "discogs"
PAGE = f"https://critiquebrainz.org/release-group/{A}"


def test_the_middle_rating_with_a_margin() -> None:
    def said(*ratings: float) -> dict[str, list[tuple[float, int, str | None]]]:
        return {f"n{i}": [(r, 10 + i, PAGE)] for i, r in enumerate(ratings)}

    assert album_ratings.middle(said(8.0, 8.2)) is None  # (two networks)
    assert album_ratings.middle(said(8.0, 8.2, 7.8)) == (8.0, 11, PAGE)
    # One far off isn't counted, and without it there aren't three.
    assert album_ratings.middle(said(8.0, 8.2, 3.0)) is None
    assert album_ratings.middle(said(8.0, 8.2, 3.0, 8.4)) == (8.2, 11, PAGE)
    # A page only when the agreeing networks give it.
    mixed = said(8.0, 8.2, 7.8)
    mixed["n0"] = [(8.0, 10, None)]
    assert album_ratings.middle(mixed) == (8.0, 11, None)


async def _takes(others: tuple[Other, ...], me: Any) -> int:
    rng = random.Random(1)  # noqa: S311
    kept = 0
    async with _net(*others) as http:
        for _ in range(4):
            for other in others:
                async with get_sessionmaker()() as db:
                    row = await db.get(OpenServer, other.id)
                    assert row is not None
                    kept += await album_ratings.take(db, http, get_settings(), me, row, rng)
                    await db.commit()
                open_network.places = open_network.rounds.Places()
    return kept


async def _ratings() -> dict[tuple[str, str], tuple[float | None, bool]]:
    async with get_sessionmaker()() as db:
        return {
            (r.mbid, r.source): (r.rating, r.network) for r in await db.scalars(select(AlbumRating))
        }


async def test_ratings_several_servers_say_alike_are_used(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    await _on()
    me = await _me()
    # Three albums with MusicBrainz IDs; C was looked up here already.
    async with get_sessionmaker()() as db:
        keys = list(
            await db.scalars(
                select(Album.item_key).where(Album.library_id == sid).order_by(Album.item_key)
            )
        )
        assert len(keys) >= 3
        for key, mbid in zip(keys, (A, B, C), strict=False):
            await db.execute(
                text("UPDATE albums SET mbid = :m WHERE library_id = :s AND item_key = :k"),
                {"m": mbid, "s": sid, "k": key},
            )
        await db.execute(
            insert(AlbumRating).values(
                mbid=C, source=CB, rating=6.0, votes=4, url=None,
                checked_at=dt.datetime.now(dt.UTC), error=None,
            )
        )  # fmt: skip
        await db.commit()

    one, two, three, new = Other("One"), Other("Two"), Other("Three"), Other("New")
    one.rates = [[A, CB, 8.0, 10, PAGE], [B, DG, 7.0, 40, None], [C, CB, 9.0, 3, None],
                 [GONE, CB, 5.0, 1, None]]  # fmt: skip
    two.rates = [[A, CB, 8.2, 12, PAGE], [B, DG, 7.2, 41, None], [C, CB, 9.0, 3, None]]
    three.rates = [
        [A, CB, 7.8, 11, PAGE],
        [B, DG, 2.0, 2, "https://elsewhere.example/b"],  # (B: far from the others)
        [C, CB, 9.0, 3, None],
    ]
    new.rates = [[A, CB, 1.0, 1, None]]  # no standing: not asked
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

    assert await _takes(others, me) == 9  # (A, B and C of each; not the album not here)
    assert new.rates_asked == []
    async with get_sessionmaker()() as db:
        pages = {r.url for r in await db.scalars(select(NetworkAlbumRating))}
        assert "https://elsewhere.example/b" not in pages  # (only a source's own pages)
        # A is agreed on; B isn't; C keeps what was looked up here.
        assert await album_ratings.apply(db) == 1
        await db.commit()
        assert await album_ratings.apply(db) == 0
    found = await _ratings()
    assert found[(A, CB)] == (8.0, True) and found[(C, CB)] == (6.0, False)
    assert (B, DG) not in found
    seen = (await owner.get("/api/federation/texts")).json()
    assert seen["ratings"] == 1

    # Given is only what this server looked up itself: C's, never the network's A.
    said_ = (await owner.get("/.well-known/humpback")).json()
    asker = Other("Asker")

    async def ask(bucket: int) -> Any:
        body = json.dumps(
            {"name": "Asker", "address": asker.address,
             "key": signing.b64(_public(asker.private)), "bucket": bucket}
        ).encode()  # fmt: skip
        headers = signing.sign(
            asker.private, asker.id, method="POST", path=album_ratings.PATH, body=body,
            to=said_["network"]["key_id"],
        )  # fmt: skip
        open_network.places = open_network.rounds.Places()
        return await owner.post(
            album_ratings.PATH,
            content=body,
            headers={**headers, "content-type": "application/json"},
        )

    given: list[Any] = []
    for b in {album_ratings.bucket(A), album_ratings.bucket(C)}:
        given += (await ask(b)).json()["items"]
    assert given == [[C, CB, 6.0, 4, None]]

    # A stopped server's ratings go, and with them what's no longer agreed.
    async with get_sessionmaker()() as db:
        row = await db.get(OpenServer, three.id)
        assert row is not None
        await standing.stop(db, row, standing.utcnow())
        await db.commit()
    assert (A, CB) not in await _ratings()

    # Turned off with the same switches as texts.
    put = await owner.put(
        "/api/federation/texts", json={"give": False, "take": False}, headers=CSRF
    )
    assert put.status_code == 200
    assert (await ask(1)).status_code == 404
