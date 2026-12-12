"""The network's figures: each server's signed record of itself, and adding them up
(humpback.federation.census)."""

from __future__ import annotations

import base64
import datetime as dt
import json
import random
import uuid

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import CensusRecord, OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import census, open_network, signing, standing
from tests.fakes import CSRF, FakePlex
from tests.test_federation import URL, _paired
from tests.test_open_network import Other, _me, _net, _on

pytestmark = pytest.mark.db


def _ids(start: int, count: int) -> list[str]:
    return [str(uuid.UUID(int=n)) for n in range(start, start + count)]


def test_a_figure_fit_to_show() -> None:
    # One server: its own count, exactly, whatever the sketch makes of it.
    assert census.about(107_848, 101_222, 1) == 101_222
    # Several: two digits, and never more than their counts added up.
    assert census.about(307_848, 900_000, 12) == 310_000
    assert census.about(104_900, 101_300, 2) == 100_000
    assert census.about(9_960, 9_970, 2) == 9_970
    assert census.about(42, 60, 3) == 42


def test_sketches_count_different_things_without_listing_them() -> None:
    assert census.estimate(census.sketch([])) == 0
    assert census.estimate(census.sketch(_ids(1, 10))) == 10
    one, two = census.sketch(_ids(1, 20_000)), census.sketch(_ids(10_001, 20_000))
    assert abs(census.estimate(one) - 20_000) < 20_000 * 0.08
    # Half of each is in the other: thirty thousand different between them, not forty.
    both = census.estimate(census.merge([one, two]))
    assert abs(both - 30_000) < 30_000 * 0.08
    assert census.merge([one, one]) == one and len(one) == census.REGISTERS


def _record(other: Other, tracks: list[str], **changes: object) -> dict[str, str]:
    body = json.dumps(
        {
            "from": other.id, "made": utcnow().isoformat(), "version": "9.9.9",
            "counts": {"tracks": len(tracks), "albums": 3, "artists": 2, "answers": 40},
            "sketches": {
                kind: base64.b64encode(census.sketch(tracks if kind == "tracks" else [])).decode()
                for kind in census.KINDS
            },
        } | changes,
        sort_keys=True, separators=(",", ":"),
    )  # fmt: skip
    return {
        "record": body,
        "signature": signing.b64(other.private.sign(census.SIGNS + body.encode())),
    }


async def test_records_of_servers_met_are_added_up(app: FastAPI, plex: FakePlex) -> None:
    owner, _, _ = await _paired(app, plex)
    await _on()
    me = await _me()
    one, two, sly = Other("One"), Other("Two"), Other("Sly")
    one.census = _record(one, _ids(1, 1000))
    two.census = _record(two, _ids(501, 1000))
    # Sly gives a record signed by somebody else, and it isn't kept.
    sly.census = _record(one, _ids(1, 5000))
    rng = random.Random(1)  # noqa: S311
    async with get_sessionmaker()() as db, _net(one, two, sly) as http:
        for other in (one, two, sly):
            await open_network.add(db, http, me, other.address)
        await db.commit()
        for _ in range(4):
            await open_network.round_(db, http, get_settings(), me, rng)
            for row in await db.scalars(select(OpenServer)):
                row.busy_until = None
            await db.commit()
            open_network.places = open_network.rounds.Places()
        kept = set(await db.scalars(select(CensusRecord.key_id)))
    assert kept == {one.id, two.id}
    # Nobody has standing here yet: their word about themselves isn't counted.
    seen = (await owner.get(f"{URL}/census")).json()
    # (Only this server's own six tracks are in the sum.)
    assert (seen["servers"], seen["waiting"], seen["added_up"]["tracks"]) == (1, 2, 6)
    async with get_sessionmaker()() as db:
        for row in await db.scalars(select(OpenServer).where(OpenServer.key_id.in_(kept))):
            row.checked = standing.EARN
            row.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1)
        await db.commit()
    seen = (await owner.get(f"{URL}/census")).json()
    assert seen["waiting"] == 0
    assert seen["counted"] is True and seen["servers"] == 3 and seen["known"] == 4
    assert seen["added_up"]["tracks"] == 2006 and seen["answers"] == 80
    assert abs(seen["different"]["tracks"] - 1500) < 120  # (not two thousand)
    assert seen["different"]["tracks"] % 100 == 0  # (two digits: the rest would be noise)
    assert seen["versions"]["9.9.9"] == 2 and sum(seen["versions"].values()) == 3
    assert seen["mine"]["tracks"] == 6 and seen["mine"]["stopped"] == 0

    # This server's own record goes to those that meet it, unless it's not to be counted.
    async with get_sessionmaker()() as db:
        given = await census.to_give(db, me)
        assert given is not None
        found = census.read(given["record"])
        assert found is not None and found[0].signer == me.id
        assert "name" not in given["record"] and "address" not in given["record"]
    off = await owner.put(f"{URL}/census", json={"on": False}, headers=CSRF)
    assert off.status_code == 200 and off.json()["counted"] is False
    async with get_sessionmaker()() as db:
        assert await census.to_give(db, me) is None


def test_a_record_is_read_strictly() -> None:
    other = Other("Other")
    good = _record(other, _ids(1, 10))["record"]
    assert census.read(good) is not None
    said = json.loads(good)
    for bad in (
        said | {"counts": said["counts"] | {"tracks": -1}},
        said | {"sketches": said["sketches"] | {"tracks": "AAAA"}},
        said | {"sketches": {"tracks": said["sketches"]["tracks"]}},
        said | {"made": "yesterday"},
        said | {"from": "me"},
        # (A register can't be higher than the hash has bits for: made up to inflate.)
        said | {"sketches": said["sketches"] | {
            "tracks": base64.b64encode(bytes([200]) * census.REGISTERS).decode()}},
    ):  # fmt: skip
        assert census.read(json.dumps(bad)) is None
