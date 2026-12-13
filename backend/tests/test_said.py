"""Similar artists, styles and moods over the open network, used where servers with
standing say the same (humpback.federation.said)."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import NetworkFilled, Said, SimilarArtist
from humpback.federation import open_network, said, signing, standing
from tests.fakes import CSRF, FakePlex
from tests.test_federation import _public
from tests.test_open_analysis import _stands
from tests.test_open_network import Other, _me, _net, _on
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library

pytestmark = pytest.mark.db

RADIOHEAD = "a74b1b7f-71a5-4011-9441-d0b5e4122711"
PORTISHEAD = "8f6bd1e4-fbe1-4f50-aa9b-94c450ec0f11"
OK_COMPUTER = "22222222-2222-4222-8222-222222222222"
URL = "/api/federation/said"


async def _artists(sid: int) -> dict[str, int]:
    async with get_sessionmaker()() as db:
        await db.execute(
            text("UPDATE artists SET mbid = :m WHERE library_id = :s AND title = 'Portishead'"),
            {"m": PORTISHEAD, "s": sid},
        )
        await db.commit()
        rows = await db.execute(
            text("SELECT title, item_key FROM artists WHERE library_id = :s"), {"s": sid}
        )
        return dict(rows.all())  # type: ignore[arg-type]


async def _similar(sid: int, key: int) -> list[str]:
    async with get_sessionmaker()() as db:
        return list(
            await db.scalars(
                select(SimilarArtist.name)
                .where(SimilarArtist.library_id == sid, SimilarArtist.artist_item_key == key)
                .order_by(SimilarArtist.position)
            )
        )


async def _tags(sid: int, kind: str) -> list[tuple[str, str]]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            text(
                "SELECT coalesce(a.title, b.title), t.name FROM item_tags i"
                " JOIN tags t ON t.id = i.tag_id"
                " LEFT JOIN artists a"
                " ON a.library_id = i.library_id AND a.item_key = i.item_key"
                " LEFT JOIN albums b ON b.library_id = i.library_id AND b.item_key = i.item_key"
                " WHERE i.library_id = :s AND t.kind = :k ORDER BY 1, 2"
            ),
            {"s": sid, "k": kind},
        )
        return [(title, name) for title, name in rows]


async def test_names_several_servers_say_are_filled_in(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    artists = await _artists(sid)
    await _on()
    me = await _me()
    # Portishead has similar artists already (from Plex, say): never touched, and given.
    async with get_sessionmaker()() as db:
        db.add(
            SimilarArtist(
                library_id=sid, artist_item_key=artists["Portishead"], position=0, name="Tricky"
            )
        )
        await db.commit()

    one, two, three, new = Other("One"), Other("Two"), Other("Three"), Other("New")
    one.says = {
        f"similar/{RADIOHEAD}": ["Thom Yorke", "Muse", "Blur"],
        f"styles/{OK_COMPUTER}": ["Alternative Rock", "Art Rock"],
        f"similar/{PORTISHEAD}": ["Massive Attack"],
        "similar/99999999-9999-4999-8999-999999999999": ["Somebody"],  # (not here)
    }
    two.says = {
        f"similar/{RADIOHEAD}": ["thom yorke", "Blur", "Coldplay"],
        f"styles/{OK_COMPUTER}": ["Art Rock"],
        f"similar/{PORTISHEAD}": ["Massive Attack"],
    }
    three.says = {
        f"similar/{RADIOHEAD}": ["Blur", "Thom  Yorke", "Coldplay", "x" * 500],
        f"styles/{OK_COMPUTER}": ["Art Rock", "Alternative Rock"],
        f"similar/{PORTISHEAD}": ["Massive Attack"],
    }
    # A server with no standing isn't asked, whatever it would say.
    new.says = {f"similar/{RADIOHEAD}": ["Nobody"]}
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

    # Every bucket this library has a use for is asked of each, one a meeting (here the
    # meetings' part is left out: each server is asked as after a meeting, until there's
    # nothing more to ask it).
    rng = random.Random(1)  # noqa: S311
    async with _net(*others) as http:
        for other in others:
            for _ in range(10):
                async with get_sessionmaker()() as db:
                    row = await db.get(standing.OpenServer, other.id)
                    assert row is not None
                    await said.take(db, http, get_settings(), me, row, rng)
                    await db.commit()
                open_network.places = open_network.rounds.Places()
    assert new.said_asked == []
    assert len(set(one.said_asked)) == len(one.said_asked) >= 2  # (each bucket once)
    async with get_sessionmaker()() as db:
        kept = {(row.key, row.server) for row in await db.scalars(select(Said))}
    # Only what this library has a use for: not Portishead's (it has its own), not the
    # artist that isn't here.
    assert {key for key, _ in kept} == {f"similar/{RADIOHEAD}", f"styles/{OK_COMPUTER}"}
    assert len(kept) == 6

    # Two networks saying it isn't enough.
    nets[three.address] = nets[one.address]
    async with get_sessionmaker()() as db:
        assert await said.apply(db) == {"similar": 0, "styles": 0, "moods": 0}
        await db.commit()
    nets[three.address] = "10.9.0.0/16"
    async with get_sessionmaker()() as db:
        assert await said.apply(db) == {"similar": 1, "styles": 1, "moods": 0}
        await db.commit()
        assert await said.apply(db) == {"similar": 0, "styles": 0, "moods": 0}  # (as it is)
    # The names all three say (spelt as most spell them); not Muse or Coldplay.
    assert await _similar(sid, artists["Radiohead"]) == ["Thom Yorke", "Blur"]
    assert await _similar(sid, artists["Portishead"]) == ["Tricky"]
    assert await _tags(sid, "style") == [("OK Computer", "Art Rock")]
    seen = (await owner.get(URL)).json()
    assert (
        seen["filled"] == {"similar": 1, "styles": 1, "moods": 0, "popularity": 0}
        and seen["said"] == 2
    )

    # It's kept up as what's said changes: One now says Coldplay too.
    one.says[f"similar/{RADIOHEAD}"] = ["Coldplay", "Blur", "Thom Yorke"]
    async with get_sessionmaker()() as db:
        for row in await db.scalars(select(Said).where(Said.server == one.id)):
            if row.key == f"similar/{RADIOHEAD}":
                row.value = one.says[row.key]
        await db.commit()
        assert (await said.apply(db))["similar"] == 1
        await db.commit()
    assert set(await _similar(sid, artists["Radiohead"])) == {"Blur", "Thom Yorke", "Coldplay"}

    # What this server says itself is only its own word: Portishead's, not what was filled.
    said_ = (await owner.get("/.well-known/humpback")).json()
    asker = Other("Asker")

    async def ask(bucket: int) -> Any:
        body = json.dumps(
            {"name": "Asker", "address": asker.address,
             "key": signing.b64(_public(asker.private)), "bucket": bucket}
        ).encode()  # fmt: skip
        headers = signing.sign(
            asker.private, asker.id, method="POST", path=said.PATH, body=body,
            to=said_["network"]["key_id"],
        )  # fmt: skip
        open_network.places = open_network.rounds.Places()
        return await owner.post(
            said.PATH, content=body, headers={**headers, "content-type": "application/json"}
        )

    given: dict[str, list[str]] = {}
    for b in {said.bucket(f"similar/{PORTISHEAD}"), said.bucket(f"similar/{RADIOHEAD}")}:
        given.update({key: names for key, names in (await ask(b)).json()["items"]})
    assert given == {f"similar/{PORTISHEAD}": ["Tricky"]}

    # A stopped server's word goes; with two left, what was filled stays as it is.
    async with get_sessionmaker()() as db:
        row = await db.get(standing.OpenServer, three.id)
        assert row is not None
        await standing.stop(db, row, standing.utcnow())
        await db.commit()
        assert await said.apply(db) == {"similar": 0, "styles": 0, "moods": 0}
        assert len(list(await db.scalars(select(NetworkFilled)))) == 2

    # Turned off: nothing is said, nothing more taken.
    put = await owner.put(URL, json={"give": False, "take": False}, headers=CSRF)
    assert put.status_code == 200 and (put.json()["give"], put.json()["take"]) == (False, False)
    assert (await ask(1)).status_code == 404


async def test_what_this_server_says_counts_each_artist_and_album_once(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One artist may say similar artists, styles and moods: it's one artist all the same."""

    async def mine(db: Any, own: Any) -> dict[str, list[str]]:
        return {
            f"similar/{PORTISHEAD}": ["Tricky"], f"styles/{PORTISHEAD}": ["Trip Hop"],
            f"moods/{PORTISHEAD}": ["Dark"], f"styles/{RADIOHEAD}": ["Art Rock"],
        }  # fmt: skip

    class Own:
        id = 0  # (no such library: nothing filled)

    async def find(db: Any) -> Own:
        return Own()

    async def nothing(db: Any, own: Any) -> dict[str, list[int]]:
        return {}

    monkeypatch.setattr(said, "mine", mine)
    monkeypatch.setattr(said, "wanted", nothing)
    monkeypatch.setattr(said.own_library, "find", find)
    async with get_sessionmaker()() as db:
        assert (await said.overview(db))["given"] == 2
