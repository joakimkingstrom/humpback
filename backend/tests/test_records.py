"""Signed records passed from server to server (humpback.federation.records)."""

from __future__ import annotations

import datetime as dt
import json
import random
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import CensusRecord, GigRecord, OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import open_network, records, signing, standing
from tests.fakes import FakePlex
from tests.test_census import _ids
from tests.test_census import _record as _figures
from tests.test_federation import _paired, _public
from tests.test_gig_sharing import _gig
from tests.test_gig_sharing import _record as _gigs
from tests.test_open_network import Other, _me, _net, _on

pytestmark = pytest.mark.db


async def _round(http: Any, me: Any) -> dict[str, int]:
    async with get_sessionmaker()() as db:
        out = await open_network.round_(db, http, get_settings(), me, random.Random(1))  # noqa: S311
        for row in await db.scalars(select(OpenServer)):
            row.busy_until = None
        await db.commit()
    open_network.places = open_network.rounds.Places()
    return out


async def _held(model: Any) -> dict[str, dt.datetime]:
    async with get_sessionmaker()() as db:
        return {row.key_id: row.made_at for row in await db.scalars(select(model))}


async def test_a_record_reaches_this_server_by_way_of_another(app: FastAPI, plex: FakePlex) -> None:
    await _paired(app, plex)
    await _on()
    me = await _me()
    one, far, stranger = Other("One"), Other("Far"), Other("Stranger")
    one.gigs = _gigs(one, [_gig(1, "Radiohead")])
    # One passes on what it holds of Far (whom this server knows, and never meets) and of
    # Stranger (whom it doesn't know).
    one.passes = [
        ("gigs", _gigs(far, [_gig(2, "Portishead")])),
        ("census", _figures(far, _ids(1, 100))),
        ("gigs", _gigs(stranger, [_gig(3, "Somebody")])),
        # (Far's name on it, but not Far's key: asked for, not kept.)
        ("map", {"record": json.dumps({"from": far.id, "made": utcnow().isoformat()}),
                 "signature": signing.b64(one.private.sign(b"humpback-map:x"))}),
    ]  # fmt: skip
    async with get_sessionmaker()() as db, _net(one, far) as http:
        await open_network.add(db, http, me, one.address)
        await open_network.add(db, http, me, far.address, neighbour=False)
        await db.commit()
    async with _net(one) as http:  # (Far can't be reached: only One is ever asked)
        out = await _round(http, me)
        assert out["records"] == 3
        assert set(await _held(GigRecord)) == {one.id, far.id}
        assert set(await _held(CensusRecord)) == {far.id}
        assert ["gigs", stranger.id] not in one.wanted
        assert ["map", far.id] in one.wanted
        # One's own first.
        assert one.wanted[0] == ["gigs", one.id]

        # Nothing newer: only the made-up one is asked for again.
        asked = len(one.wanted)
        assert (await _round(http, me))["records"] == 0
        assert one.wanted[asked:] == [["map", far.id]]

        # Far shares another gig; One has its new record, and this server gets it there.
        before = (await _held(GigRecord))[far.id]
        newer = (utcnow() + dt.timedelta(seconds=30)).isoformat()
        one.passes[0] = ("gigs", _gigs(far, [_gig(2, "Portishead"), _gig(4, "Low")], made=newer))
        assert (await _round(http, me))["records"] == 1
        assert (await _held(GigRecord))[far.id] > before
        # The figures are made again every hour: one a little newer isn't worth asking for.
        one.passes[1] = ("census", _figures(far, _ids(1, 100), made=newer))
        assert (await _round(http, me))["records"] == 0

        # One no longer gives a record of its own: what was held of it goes. Far's stays.
        one.gigs = None
        await _round(http, me)
        assert set(await _held(GigRecord)) == {far.id}


async def test_this_server_passes_on_what_it_would_show(app: FastAPI, plex: FakePlex) -> None:
    owner, _, _ = await _paired(app, plex)
    said = (await owner.get("/.well-known/humpback")).json()
    me = await _me()
    asker, trusted, new = Other("Asker"), Other("Trusted"), Other("New")

    def ask(**more: Any) -> tuple[bytes, dict[str, str]]:
        body = json.dumps(
            {"name": "Asker", "address": asker.address,
             "key": signing.b64(_public(asker.private)), **more}
        ).encode()  # fmt: skip
        headers = signing.sign(
            asker.private, asker.id, method="POST", path=records.PATH, body=body,
            to=said["key_id"],
        )  # fmt: skip
        return body, {**headers, "content-type": "application/json"}

    body, headers = ask()
    assert (await owner.post(records.PATH, content=body, headers=headers)).status_code == 404
    await _on()
    async with get_sessionmaker()() as db, _net(trusted, new) as http:
        for other in (trusted, new):
            row = await open_network.add(db, http, me, other.address, neighbour=False)
            await db.flush()
            for kind, given in (
                ("gigs", _gigs(other, [_gig(1, "Radiohead")])),
                ("census", _figures(other, _ids(1, 10))),
            ):
                assert await records.KINDS[kind][0].take(db, row, given)
        earned = await db.get(OpenServer, trusted.id)
        assert earned is not None
        earned.checked = standing.EARN
        earned.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1)
        for module, _ in records.KINDS.values():
            if module is not records.world_map:
                await module.own(db, me)
        await db.commit()

    # The list: this server's own, and Trusted's. Not New's: it hasn't earned it here.
    body, headers = ask()
    got = await owner.post(records.PATH, content=body, headers=headers)
    assert got.status_code == 200
    held = got.json()["held"]
    assert [whose for whose, _ in held["gigs"]] == [me.id, trusted.id]
    assert [whose for whose, _ in held["census"]] == [me.id, trusted.id]
    assert held["map"] == []

    # Some of them: as they were signed. One not held isn't in the answer.
    body, headers = ask(want=[["gigs", trusted.id], ["gigs", new.id], ["census", me.id]])
    given = (await owner.post(records.PATH, content=body, headers=headers)).json()["records"]
    assert [(one["kind"], one["from"]) for one in given] == [
        ("gigs", trusted.id), ("census", me.id),
    ]  # fmt: skip
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    Ed25519PublicKey.from_public_bytes(_public(trusted.private)).verify(
        signing.unb64(given[0]["signature"]), b"humpback-gigs:" + given[0]["record"].encode()
    )
    async with get_sessionmaker()() as db:
        assert await open_network.used_today(db) > len(given[0]["record"])

    # A place this round, and the list and the records that follow from it; more waits.
    body, headers = ask()
    assert (await owner.post(records.PATH, content=body, headers=headers)).status_code == 200
    body, headers = ask()
    assert (await owner.post(records.PATH, content=body, headers=headers)).status_code == 429
    open_network.places = open_network.rounds.Places()
    body, headers = ask(want=[["gigs"]])
    assert (await owner.post(records.PATH, content=body, headers=headers)).status_code == 400
    body, headers = ask()
    headers["signature"] = headers["signature"][:-6] + "AAAA=:"
    assert (await owner.post(records.PATH, content=body, headers=headers)).status_code == 401
