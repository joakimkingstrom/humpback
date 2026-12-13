"""Proof that a server lies, from two packs it signed giving different answers to one
lookup (humpback.federation.proofs)."""

from __future__ import annotations

import datetime as dt
import json
import random
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from humpback import claims
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import ClaimPack, OpenClaim, OpenProof, OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import metadata, open_network, proofs, signing, standing
from tests.fakes import FakePlex
from tests.test_federation import _public
from tests.test_open_network import Other, _net
from tests.test_standing import Giver, Source, _keys, _server, _stand, _start, _take_all

pytestmark = pytest.mark.db

WHEN = "2026-12-01T10:00:00+00:00"


def _pack(maker: Other, says: dict[str, str], fetched: str = WHEN) -> tuple[str, str]:
    """A pack signed by `maker`: its text and signature."""
    body = json.dumps(
        {
            "from": maker.id, "made": utcnow().isoformat(),
            "claims": [
                {"key": k, "value": {"code": v}, "asked": claims.asked(k), "fetched": fetched,
                 "raw": None}
                for k, v in sorted(says.items())
            ],
        },
        sort_keys=True, separators=(",", ":"),
    )  # fmt: skip
    return body, signing.b64(maker.private.sign(metadata.SIGNS + body.encode()))


class Fixed(Giver):
    """A server whose answers carry one `fetched`, as a server that looked them up once."""

    def __init__(self, name: str, says: dict[str, str]) -> None:
        super().__init__(name, says)
        self.fetched = WHEN

    def handle(self, request: httpx.Request) -> httpx.Response:
        got = super().handle(request)
        if request.url.path != standing.CLAIMS:
            return got
        answer = json.loads(got.content)
        pack = json.loads(answer["pack"])
        for claim in pack["claims"]:
            claim["fetched"] = self.fetched
        body = json.dumps(pack, sort_keys=True, separators=(",", ":"))
        signature = signing.b64(self.private.sign(metadata.SIGNS + body.encode()))
        return httpx.Response(200, json={**answer, "pack": body, "signature": signature})


class Teller(Other):
    """A server that tells of proofs and doubts at a meeting, and gives the packs."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.packs: dict[str, tuple[str, str]] = {}
        self.packs_asked: list[list[str]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path != proofs.PATH:
            return super().handle(request)
        want = json.loads(request.content)["want"]
        self.packs_asked.append(want)
        given = [{"pack": b, "signature": s} for h, (b, s) in self.packs.items() if h in want]
        return httpx.Response(200, json={"packs": given})

    def holds(self, *packs: tuple[str, str]) -> list[str]:
        names = []
        for body, signature in packs:
            self.packs[proofs.name(body)] = (body, signature)
            names.append(proofs.name(body))
        return names


async def _meet(me: Any, teller: Teller, *others: Other) -> None:
    """A round in which only `teller` is met (the others are busy)."""
    async with get_sessionmaker()() as db, _net(teller, *others) as http:
        for other in others:
            row = await db.get(OpenServer, other.id)
            assert row is not None
            row.busy_until = utcnow() + dt.timedelta(hours=1)
        await db.commit()
        await open_network.round_(db, http, get_settings(), me, random.Random(1))  # noqa: S311
        await db.commit()
    assert teller.met >= 1


def test_two_answers_to_one_lookup_contradict() -> None:
    maker = Other("Maker")
    key = _keys(1)[0]
    one = proofs.answer_in(_row(maker), *_pack(maker, {key: "SE"}), key)
    other = proofs.answer_in(_row(maker), *_pack(maker, {key: "GB"}), key)
    later = proofs.answer_in(
        _row(maker), *_pack(maker, {key: "GB"}, "2026-12-02T10:00:00+00:00"), key
    )
    assert one is not None and other is not None and later is not None
    assert proofs.contradicts(key, one, other)
    assert not proofs.contradicts(key, one, one)
    # Looked up again later: an honest change at the source.
    assert not proofs.contradicts(key, one, later)
    # Not signed by the maker: not its answer.
    assert proofs.answer_in(_row(maker), *_pack(Other("Else"), {key: "GB"}), key) is None


def _row(server: Other) -> OpenServer:
    return OpenServer(
        key_id=server.id, public_key=signing.b64(_public(server.private)), address=server.address,
        name=server.name,
    )  # fmt: skip


async def _again(*servers: Other) -> None:
    """Their buckets may be asked again now (not a week on)."""
    async with get_sessionmaker()() as db:
        for server in servers:
            row = await db.get(OpenServer, server.id)
            assert row is not None
            row.asked = {}
        await db.commit()


async def test_one_lookup_answered_two_ways_to_this_server_is_proof(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(4), "SE")
    Source(monkeypatch, truth)
    honest, two_faced = Giver("Honest", dict(truth)), Fixed("TwoFaced", dict(truth))
    _, me = await _start(app, plex, honest, two_faced)
    assert await _take_all(me, honest, two_faced) == 8
    key = sorted(truth)[1]
    # Looked up again, and the source said something else: no proof (a new `fetched`).
    honest.says[key] = "NO"
    await _again(honest)
    assert await _take_all(me, honest) == 4
    assert (await _server(honest)).stopped_at is None
    # The same lookup, said differently: proof. Stopped at once, with no check at all.
    two_faced.says[key] = "NO"
    await _again(two_faced)
    await _take_all(me, two_faced)
    row = await _server(two_faced)
    assert row.stopped_at is not None and row.problem == proofs.PROVED and row.checked == 0
    async with get_sessionmaker()() as db:
        proof = await db.scalar(select(OpenProof))
        assert proof is not None and (proof.maker, proof.key) == (two_faced.id, key)
        assert proof.heard_from is None
        kept = await db.scalars(
            select(ClaimPack).where(ClaimPack.hash.in_([proof.pack_a, proof.pack_b]))
        )
        assert [p.flagged for p in kept] == [True, True]
        assert await db.scalar(select(OpenClaim).where(OpenClaim.server == two_faced.id)) is None
        # Told at meetings, for others to check.
        told = await proofs.to_tell(db)
        assert told == [{"key": key, "maker": two_faced.id, "packs": [proof.pack_a, proof.pack_b]}]


async def test_a_proof_told_of_is_checked_here_and_acted_on(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(2), "SE")
    Source(monkeypatch, truth)
    maker, other_maker = Giver("Maker", dict(truth)), Giver("Other", dict(truth))
    teller = Teller("Teller")
    _, me = await _start(app, plex, maker, other_maker)
    async with get_sessionmaker()() as db, _net(teller) as http:
        await open_network.add(db, http, me, teller.address)
        await db.commit()
    key = sorted(truth)[0]
    # A made-up proof (the packs agree, or one isn't the maker's) changes nothing; a real one
    # stops the maker, though nothing it said was ever taken here.
    agree = teller.holds(_pack(other_maker, {key: "SE"}), _pack(other_maker, {key: "SE"}, WHEN))
    teller.proofs = [
        {"key": key, "maker": other_maker.id, "packs": [agree[0], agree[0]]},
        {"key": key, "maker": maker.id,
         "packs": teller.holds(_pack(maker, {key: "SE"}), _pack(teller, {key: "GB"}))},
    ]  # fmt: skip
    await _meet(me, teller, maker, other_maker)
    assert (await _server(maker)).stopped_at is None
    assert (await _server(other_maker)).stopped_at is None
    open_network.places = open_network.rounds.Places()
    other_key = sorted(truth)[1]
    packs = teller.holds(_pack(maker, {key: "SE"}), _pack(maker, {key: "GB", other_key: "SE"}))
    teller.proofs = [{"key": key, "maker": maker.id, "packs": packs}]
    await _meet(me, teller, maker, other_maker)
    row = await _server(maker)
    assert row.stopped_at is not None and row.problem == proofs.PROVED
    async with get_sessionmaker()() as db:
        proof = await db.scalar(select(OpenProof).where(OpenProof.maker == maker.id))
        assert proof is not None and proof.heard_from == teller.id
        # And passed on, as it was.
        assert len(await proofs.to_tell(db)) == 1


async def test_a_doubt_with_its_pack_can_make_a_proof(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server told one thing here and another to the teller, for the same lookup: the
    teller's doubt names its pack, and the two side by side are proof."""
    truth = dict.fromkeys(_keys(4), "SE")
    Source(monkeypatch, truth)
    maker = Fixed("Maker", dict(truth))
    teller = Teller("Teller")
    _, me = await _start(app, plex, maker)
    async with get_sessionmaker()() as db, _net(teller) as http:
        await open_network.add(db, http, me, teller.address)
        await db.commit()
    assert await _take_all(me, maker) == 4
    key = sorted(truth)[2]
    await _stand(teller)
    (told,) = teller.holds(_pack(maker, {key: "XX"}))
    teller.doubts = [{"key": key, "maker": maker.id, "pack": told}]
    await _meet(me, teller, maker)
    assert teller.packs_asked == [[told]]
    row = await _server(maker)
    assert row.stopped_at is not None and row.problem == proofs.PROVED


async def test_only_evidence_and_proofs_are_given_as_packs(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(4), "SE")
    Source(monkeypatch, truth)
    two_faced, honest = Fixed("TwoFaced", dict(truth)), Giver("Honest", dict(truth))
    owner, me = await _start(app, plex, two_faced, honest)
    await _take_all(me, two_faced, honest)
    async with get_sessionmaker()() as db:
        ordinary = await db.scalar(select(OpenClaim.pack).where(OpenClaim.server == honest.id))
    two_faced.says[sorted(truth)[0]] = "NO"
    await _again(two_faced)
    await _take_all(me, two_faced)
    async with get_sessionmaker()() as db:
        proof = await db.scalar(select(OpenProof))
        assert proof is not None and ordinary is not None
    asker = Other("Asker")

    def ask(want: list[str]) -> tuple[bytes, dict[str, str]]:
        body = json.dumps(
            {"name": "Asker", "address": asker.address,
             "key": signing.b64(_public(asker.private)), "want": want}
        ).encode()  # fmt: skip
        headers = signing.sign(
            asker.private, asker.id, method="POST", path=proofs.PATH, body=body, to=me.id
        )
        return body, {**headers, "content-type": "application/json"}

    body, headers = ask([proof.pack_a, proof.pack_b, ordinary])
    got = await owner.post(proofs.PATH, content=body, headers=headers)
    assert got.status_code == 200, got.text
    given = {proofs.name(p["pack"]) for p in got.json()["packs"]}
    assert given == {proof.pack_a, proof.pack_b}  # (not an ordinary pack)
    open_network.places = open_network.rounds.Places()
    body, headers = ask(["nonsense"])
    assert (await owner.post(proofs.PATH, content=body, headers=headers)).status_code == 400
