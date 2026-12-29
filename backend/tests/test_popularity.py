"""How popular tracks are, over the open network: used where servers with standing say
about the same (humpback.federation.popularity)."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from humpback import popularity_sources as sources
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import NetworkPopularity, OpenServer, Track
from humpback.federation import open_network, popularity, signing, standing
from humpback.sync.popularity import recompute_popularity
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
KIND, LB = popularity.KIND, popularity.LISTENBRAINZ
GONE = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


def test_the_middle_value_with_a_margin() -> None:
    assert popularity.middle({"a": [1000], "b": [1200]}) is None  # (two networks)
    assert popularity.middle({"a": [1000], "b": [1200], "c": [900]}) == 1000
    # One far off: not counted, and with it gone there aren't three.
    assert popularity.middle({"a": [1000], "b": [1200], "c": [90_000]}) is None
    assert popularity.middle({"a": [1000], "b": [1200], "c": [90_000], "d": [1100]}) == 1100
    # Many servers on one network count once.
    assert popularity.middle({"a": [5, 5, 5, 5], "b": [1000], "c": [1200]}) is None


async def _takes(others: tuple[Other, ...], me: Any) -> int:
    rng = random.Random(1)  # noqa: S311
    kept = 0
    async with _net(*others) as http:
        for _ in range(4):
            for other in others:
                async with get_sessionmaker()() as db:
                    row = await db.get(OpenServer, other.id)
                    assert row is not None
                    kept += await popularity.take(db, http, get_settings(), me, row, rng)
                    await db.commit()
                open_network.places = open_network.rounds.Places()
    return kept


async def _numbers(sid: int) -> dict[str, int | None]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            select(Track.mbid, Track.popularity).where(
                Track.library_id == sid, Track.mbid.in_([A, B, C])
            )
        )
        return {str(mbid): n for mbid, n in rows}


async def _listenbrainz(sid: int) -> dict[str, int | None]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            select(Track.mbid, Track.listenbrainz).where(
                Track.library_id == sid, Track.mbid.in_([A, B, C])
            )
        )
        return {str(mbid): n for mbid, n in rows}


async def test_numbers_several_servers_say_alike_are_used(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner, _mine, sid = await _library(app, plex, folder)
    await _on()
    me = await _me()
    # Three tracks with recording IDs; C has a number of its own already.
    async with get_sessionmaker()() as db:
        keys = list(
            await db.scalars(
                select(Track.item_key).where(Track.library_id == sid).order_by(Track.item_key)
            )
        )
        assert len(keys) >= 3
        for key, mbid, n in zip(keys, (A, B, C), (None, None, 777), strict=False):
            await db.execute(
                text("UPDATE tracks SET mbid = :m, popularity = :n WHERE item_key = :k"),
                {"m": mbid, "n": n, "k": key},
            )
        await db.execute(
            text("UPDATE tracks SET mbid = NULL, popularity = NULL WHERE item_key > :k"),
            {"k": keys[2]},
        )
        await db.commit()

    one, two, three, new = Other("One"), Other("Two"), Other("Three"), Other("New")
    one.popular = {A: 1000, B: 50, C: 5, GONE: 9}
    two.popular = {A: 1200, B: 60, C: 5}
    three.popular = {A: 900, B: 90_000, C: 5}  # (B: far from the others)
    # ListenBrainz's beside them: agreed on by themselves. (One doesn't say any.)
    one.listenbrainz, two.listenbrainz, three.listenbrainz = {C: 30}, {C: 33}, {C: 31, B: 4}
    new.popular = {A: 1}  # no standing: not asked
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

    # (A and B of each; not C, not the one not here. And four of ListenBrainz's.)
    assert await _takes(others, me) == 10
    assert new.popular_asked == [] and len(set(one.popular_asked)) == len(one.popular_asked)
    async with get_sessionmaker()() as db:
        kept = [(r.mbid, r.source) for r in await db.scalars(select(NetworkPopularity))]
        assert set(kept) == {(A, KIND), (B, KIND), (B, LB), (C, LB)}
        # A is agreed on (the middle value); B isn't; C keeps its own.
        assert await popularity.apply(db) == 2
        await db.commit()
        assert await popularity.apply(db) == 0
    assert await _numbers(sid) == {A: 1000, B: None, C: 777}
    assert await _listenbrainz(sid) == {A: None, B: None, C: 31}
    seen = (await owner.get("/api/federation/said")).json()
    assert seen["filled"]["popularity"] == 2

    # Given is only this server's own number: C's, never the one the network filled.
    said_ = (await owner.get("/.well-known/humpback")).json()
    asker = Other("Asker")

    async def ask(bucket: int) -> Any:
        body = json.dumps(
            {"name": "Asker", "address": asker.address,
             "key": signing.b64(_public(asker.private)), "bucket": bucket}
        ).encode()  # fmt: skip
        headers = signing.sign(
            asker.private, asker.id, method="POST", path=popularity.PATH, body=body,
            to=said_["network"]["key_id"],
        )  # fmt: skip
        open_network.places = open_network.rounds.Places()
        return await owner.post(
            popularity.PATH, content=body, headers={**headers, "content-type": "application/json"}
        )

    async def given() -> dict[str, list[Any]]:
        out: dict[str, list[Any]] = {"items": [], "listenbrainz": []}
        for b in {popularity.bucket(m) for m in (A, B, C)}:
            for listed, numbers in (await ask(b)).json().items():
                out[listed] += numbers
        return out

    assert await given() == {"items": [[C, 777]], "listenbrainz": []}

    # What this server asks ListenBrainz itself is its own word, instead of the network's; what
    # it asks Last.fm with its own key is never said.
    async with get_sessionmaker()() as db:
        track = (
            await db.scalars(select(Track).where(Track.library_id == sid, Track.mbid == C))
        ).one()
        await db.execute(
            text("UPDATE artists SET mbid = :m WHERE library_id = :s AND item_key = :k"),
            {"m": GONE, "s": sid, "k": track.artist_item_key},
        )
        await db.execute(
            text(
                "UPDATE tracks t SET artist_key = a.name_key FROM artists a WHERE t.item_key = :t "
                "AND a.item_key = t.artist_item_key AND a.library_id = t.library_id"
            ),
            {"t": track.item_key},
        )
        for source, n in (("listenbrainz", 40), ("lastfm", 5000)):
            await sources.keep(db, GONE, {track.title_norm: n}, source)
        await recompute_popularity(db, sid)
        await db.commit()
        await db.refresh(track)
        assert (track.lastfm, track.listenbrainz) == (5000, 40)
        assert await popularity.apply(db) == 0
        await db.commit()
    assert await _listenbrainz(sid) == {A: None, B: None, C: 40}
    assert await given() == {"items": [[C, 777]], "listenbrainz": [[C, 40]]}

    # It's kept up as what's agreed changes; a stopped server's numbers go.
    async with get_sessionmaker()() as db:
        await db.execute(
            text("UPDATE network_popularity SET value = 2000 WHERE mbid = :m"), {"m": A}
        )
        await db.commit()
        assert await popularity.apply(db) == 1
        await db.commit()
        row = await db.get(OpenServer, three.id)
        assert row is not None
        await standing.stop(db, row, standing.utcnow())
        await db.commit()
        assert await popularity.apply(db) == 0
    assert (await _numbers(sid))[A] == 2000

    # Turned off with the same switches as similar artists, styles and moods.
    put = await owner.put("/api/federation/said", json={"give": False, "take": False}, headers=CSRF)
    assert put.status_code == 200
    assert (await ask(1)).status_code == 404
