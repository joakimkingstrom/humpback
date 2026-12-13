"""The network's map: cells, each server's signed record of its library's shape, and gaps
(humpback.federation.world_map)."""

from __future__ import annotations

import base64
import datetime as dt
import json
import random
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import sonic_file
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.instance import put_instance_value
from humpback.db.models import MapRecord, OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import keys, open_network, signing, standing, world_map
from tests.fakes import CSRF, FakePlex
from tests.test_federation import URL, _paired
from tests.test_open_network import Other, _me, _net, _on

CELLS = 1024


def _shares(**cells: float) -> Any:
    """A library's shape: the cells named ("c417=0.2") and the rest spread evenly."""
    shares = np.full(CELLS, (1 - sum(cells.values())) / (CELLS - len(cells)))
    for name, share in cells.items():
        shares[int(name[1:])] = share
    return shares


def _record(signer: Any, shares: Any, **changes: object) -> dict[str, str]:
    body = json.dumps(
        {
            "from": signer.id, "made": utcnow().isoformat(), "world": world_map.world().id,
            "albums": 400, "shares": base64.b64encode(world_map.pack(shares)).decode(),
        } | changes,
        sort_keys=True, separators=(",", ":"),
    )  # fmt: skip
    return {
        "record": body,
        "signature": signing.b64(signer.private.sign(world_map.SIGNS + body.encode())),
    }


def test_the_world_places_tracks_in_cells() -> None:
    here = world_map.world()
    assert here.cells == CELLS and len(here.names) == CELLS and len(here.id) == 16
    assert here.model == "laion/clap-htsat-unfused"
    assert all(here.names) and len(here.region_names) == int(here.regions.max()) + 1
    tracks = np.random.default_rng(1).normal(size=(50, 512))
    cells = here.place(tracks)
    assert cells.shape == (50,) and 0 <= cells.min() and cells.max() < CELLS
    # A track's cell doesn't depend on how loud its numbers are, or on what it's placed with.
    assert (here.place(tracks * 7) == cells).all()
    assert here.place(tracks[3:4])[0] == cells[3]
    assert here.neighbours.shape == (CELLS, world_map.NEAR)
    assert not (here.neighbours == np.arange(CELLS)[:, None]).any()


def test_shares_add_up_exactly() -> None:
    rng = np.random.default_rng(2)
    for _ in range(5):
        packed = np.frombuffer(world_map.pack(rng.random(CELLS) ** 3), dtype="<u2")
        assert int(packed.sum()) == world_map.FULL
    lone = np.zeros(CELLS)
    lone[7] = 3.0
    assert np.frombuffer(world_map.pack(lone), dtype="<u2")[7] == world_map.FULL


def test_an_album_counts_once(tmp_path: Path) -> None:
    """Ten tracks: six of one album, two of another, two with no album. Four albums' worth."""
    folder = sonic_file._folder(tmp_path)
    folder.mkdir(parents=True)
    ids = [f"a{n}" for n in range(10)] + ["not-in-the-library"]
    rng = np.random.default_rng(3)
    np.save(folder / "clap-t.npy", rng.normal(size=(len(ids), 512)).astype("<f2"))
    (folder / "clap-t.json").write_text(json.dumps(ids))
    (folder / "current.json").write_text(json.dumps({"name": "t", "kinds": {"clap": len(ids)}}))
    albums = {f"a{n}": 1 for n in range(6)} | {"a6": 2, "a7": 2, "a8": 0, "a9": 0}
    sonic_file._load.cache_clear()
    counted = world_map._counted(tmp_path, albums)
    assert counted is not None
    totals, placed, tracks = counted
    assert tracks == 10 and placed == pytest.approx(4.0) and sum(totals) == pytest.approx(4.0)
    assert len(totals) == CELLS
    assert world_map._counted(tmp_path / "nowhere", albums) is None
    sonic_file._load.cache_clear()


def test_a_record_is_read_strictly() -> None:
    other = Other("Other")
    good = _record(other, _shares(c5=0.3))["record"]
    found = world_map.read(good)
    assert found is not None and int(found[1].sum()) == world_map.FULL
    said = json.loads(good)
    short = base64.b64encode(np.full(CELLS, 1, dtype="<u2").tobytes()).decode()
    for bad in (
        said | {"albums": world_map.AT_LEAST_ALBUMS - 1},
        said | {"shares": short},  # (doesn't add up)
        said | {"shares": "AAA"},
        said | {"world": "the-one-i-made-up"},
        said | {"made": "2026-12-11T10:00:00"},  # (no time zone)
        said | {"from": "me"},
    ):
        assert world_map.read(json.dumps(bad)) is None


def test_gaps_are_where_the_world_has_well_more() -> None:
    mine = _shares(c10=0.5)  # (half of this library is one kind of music)
    world = [_shares(c10=0.1, c20=0.05), _shares(c20=0.04), _shares(c20=0.06, c30=0.2)]
    found = world_map.gaps(mine, world)
    assert [gap["cell"] for gap in found] == [20]
    gap = found[0]
    assert gap["world"] == pytest.approx(5.0, abs=0.01) and gap["mine"] < 0.1
    assert gap["name"] == world_map.world().names[20] and gap["region"]
    assert 0 <= gap["x"] <= 1 and 0 <= gap["y"] <= 1
    # Cell 30 is one server's word: the middle value isn't moved by it.
    # Two servers are no world to compare with.
    assert world_map.gaps(mine, world[:2]) == []
    # One that lies can't make a gap, however many albums it says it has there.
    liar = _shares(c40=0.9)
    assert [g["cell"] for g in world_map.gaps(mine, [*world, liar])] == [20]
    # What this library has its share of is no gap.
    assert world_map.gaps(_shares(c20=0.05), world) == []


@pytest.mark.db
async def test_shapes_of_servers_met_make_the_map(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, _, _ = await _paired(app, plex)
    await _on()
    me = await _me()
    one, two, three, sly = Other("One"), Other("Two"), Other("Three"), Other("Sly")
    one.map = _record(one, _shares(c10=0.1, c20=0.05))
    two.map = _record(two, _shares(c20=0.04))
    three.map = _record(three, _shares(c20=0.06))
    sly.map = _record(one, _shares(c40=0.9))  # (signed by somebody else: not kept)
    rng = random.Random(1)  # noqa: S311
    async with get_sessionmaker()() as db, _net(one, two, three, sly) as http:
        for other in (one, two, three, sly):
            await open_network.add(db, http, me, other.address)
        await db.commit()
        for _ in range(6):
            await open_network.round_(db, http, get_settings(), me, rng)
            for row in await db.scalars(select(OpenServer)):
                row.busy_until = None
            await db.commit()
            open_network.places = open_network.rounds.Places()
        kept = set(await db.scalars(select(MapRecord.key_id)))
    assert kept == {one.id, two.id, three.id}

    # This library hasn't been analysed: it has no shape, so nothing is given and no gaps.
    seen = (await owner.get(f"{URL}/map")).json()
    assert seen["enough_here"] is False and seen["gaps"] == [] and seen["waiting"] == 3
    async with get_sessionmaker()() as db:
        assert await world_map.to_give(db, me) is None

    # With a shape of its own, and the others having earned standing, the gaps show.
    mine = _record(me, _shares(c10=0.5))
    async with get_sessionmaker()() as db:
        await put_instance_value(
            db, keys.slot(world_map.OWN_KEY, me),
            mine | {"from": me.id, "made": utcnow().isoformat(), "albums": 400, "tracks": 4000},
        )  # fmt: skip
        await db.commit()
    seen = (await owner.get(f"{URL}/map")).json()
    assert seen["enough_here"] is True and seen["servers"] == 0 and seen["gaps"] == []
    async with get_sessionmaker()() as db:
        for row in await db.scalars(select(OpenServer).where(OpenServer.key_id.in_(kept))):
            row.checked = standing.EARN
            row.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1)
        await db.commit()
    seen = (await owner.get(f"{URL}/map")).json()
    assert (seen["servers"], seen["waiting"], seen["albums"]) == (3, 0, 400)
    assert [gap["cell"] for gap in seen["gaps"]] == [20]

    # What goes to servers that meet this one: shares, and nothing of what the library holds.
    async with get_sessionmaker()() as db:
        given = await world_map.to_give(db, me)
        assert given is not None and set(json.loads(given["record"])) == {
            "from", "made", "world", "albums", "shares",
        }  # fmt: skip
    off = await owner.put(f"{URL}/map", json={"on": False}, headers=CSRF)
    assert off.status_code == 200 and off.json()["shared"] is False
    assert off.json()["gaps"]  # (gaps are still worked out here)
    async with get_sessionmaker()() as db:
        assert await world_map.to_give(db, me) is None
