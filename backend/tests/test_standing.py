"""Earned trust: answers from servers of the open network, kept apart and checked against
the source before the server counts for anything (humpback.federation.standing)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import uuid
from typing import Any

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI
from sqlalchemy import func, select

from humpback import claims
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import AgreedClaim, ArtistArea, ClaimPack, OpenClaim, OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import metadata, open_network, signing, standing
from humpback.federation.pairing import PairingError
from tests.fakes import CSRF, FakePlex
from tests.test_federation import URL, _paired, _public
from tests.test_open_network import Other, _me, _net, _on

CLAIMS = standing.CLAIMS


def _keys(count: int) -> list[str]:
    return [f"country/{uuid.UUID(int=n + 1)}" for n in range(count)]


class Giver(Other):
    """A server that answers for buckets: `says` is the country it gives for each key."""

    def __init__(self, name: str, says: dict[str, str]) -> None:
        super().__init__(name)
        self.says = says
        self.buckets: list[int] = []
        self.stray: str | None = None  # a key it slips in whatever the bucket

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path != CLAIMS:
            return super().handle(request)
        said = json.loads(request.content)
        signed = signing.read(
            method="POST", path=CLAIMS, query="", body=request.content,
            headers={k.lower(): v for k, v in request.headers.items()}, me=self.id,
        )  # fmt: skip
        signed.check(signing.unb64(said["key"]))
        self.buckets.append(said["bucket"])
        mine = sorted(
            k for k in self.says
            if standing.bucket(k) == said["bucket"] or k == self.stray
        )  # fmt: skip
        body = json.dumps(
            {
                "from": self.id,
                "made": utcnow().isoformat(),
                "claims": [
                    {"key": k, "value": {"code": self.says[k]}, "asked": claims.asked(k),
                     "fetched": utcnow().isoformat(), "raw": None}
                    for k in mine
                ],
            },
            sort_keys=True,
            separators=(",", ":"),
        )  # fmt: skip
        signature = signing.b64(self.private.sign(metadata.SIGNS + body.encode()))
        return httpx.Response(200, json={"pack": body, "signature": signature, "next": None})


class Source:
    """The source: what it says for each key, and how often it was asked."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, says: dict[str, str]) -> None:
        self.says = says
        self.asked: list[str] = []
        monkeypatch.setattr(standing, "PAUSE", 0.0)
        monkeypatch.setattr(claims, "fetch", self.fetch)

        async def wanted(db: Any, source: str = claims.FRIENDS) -> list[str]:
            have = set(await db.scalars(select(ArtistArea.key)))
            return [k for k in self.says if f"mbid:{k.split('/')[1]}" not in have]

        monkeypatch.setattr(metadata, "wanted", wanted)

    async def fetch(self, http: Any, key: str) -> tuple[dict[str, Any], str | None]:
        self.asked.append(key)
        return {"code": self.says[key]}, None


async def _take_all(me: Any, *servers: Giver) -> int:
    """Every bucket this server wants something from, asked of each server."""
    kept = 0
    rng = random.Random(1)  # noqa: S311
    async with get_sessionmaker()() as db, _net(*servers) as http:
        want = await standing.wanted(db)
        for server in servers:
            row = await db.get(OpenServer, server.id)
            assert row is not None
            for _ in want:
                kept += await standing.take(db, http, get_settings(), me, row, want, rng)
        await db.commit()
    return kept


async def _server(server: Other) -> OpenServer:
    async with get_sessionmaker()() as db:
        row = await db.get(OpenServer, server.id)
        assert row is not None
        return row


async def _start(app: FastAPI, plex: FakePlex, *servers: Giver) -> tuple[Any, Any]:
    owner, _, _ = await _paired(app, plex)
    await _on()
    me = await _me()
    async with get_sessionmaker()() as db, _net(*servers) as http:
        for server in servers:
            await open_network.add(db, http, me, server.address)
        await db.commit()
    return owner, me


async def test_a_bucket_of_its_own_answers_is_given_signed(app: FastAPI, plex: FakePlex) -> None:
    owner, _, _ = await _paired(app, plex)
    said = (await owner.get("/.well-known/humpback")).json()
    keys_ = _keys(40)
    async with get_sessionmaker()() as db:
        for key in keys_:
            db.add(ArtistArea(key=f"mbid:{key.split('/')[1]}", country_code="SE",
                              checked_at=utcnow()))  # fmt: skip
        await db.commit()
    other = Other("Other")
    which = standing.bucket(keys_[0])

    def ask(**more: Any) -> tuple[bytes, dict[str, str]]:
        body = json.dumps(
            {"name": "Other", "address": other.address,
             "key": signing.b64(_public(other.private)), **more}
        ).encode()  # fmt: skip
        headers = signing.sign(
            other.private, other.id, method="POST", path=CLAIMS, body=body, to=said["key_id"]
        )
        return body, {**headers, "content-type": "application/json"}

    body, headers = ask(bucket=which)
    assert (await owner.post(CLAIMS, content=body, headers=headers)).status_code == 404
    await _on()
    body, headers = ask(bucket=which)
    got = await owner.post(CLAIMS, content=body, headers=headers)
    assert got.status_code == 200
    pack = got.json()
    Ed25519PublicKey.from_public_bytes(signing.unb64(said["key"])).verify(
        signing.unb64(pack["signature"]), metadata.SIGNS + pack["pack"].encode()
    )
    given = [c["key"] for c in json.loads(pack["pack"])["claims"]]
    assert given == sorted(k for k in keys_ if standing.bucket(k) == which)
    assert pack["next"] is None
    # After a key: only what follows it.
    body, headers = ask(bucket=which, after=given[0])
    more = (await owner.post(CLAIMS, content=body, headers=headers)).json()
    assert [c["key"] for c in json.loads(more["pack"])["claims"]] == given[1:]
    body, headers = ask(bucket=256)
    assert (await owner.post(CLAIMS, content=body, headers=headers)).status_code == 400
    body, headers = ask(bucket=which)
    headers["signature"] = headers["signature"][:-6] + "AAAA=:"
    assert (await owner.post(CLAIMS, content=body, headers=headers)).status_code == 401


async def test_answers_are_kept_apart_and_checked_a_few_a_day(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(30), "SE")
    source = Source(monkeypatch, truth)
    honest = Giver("Honest", truth | {f"country/{uuid.uuid4()}": "NO"})  # (one nobody wants)
    owner, me = await _start(app, plex, honest)

    assert await _take_all(me, honest) == 30
    # Asked by the bucket, each once: which key was wanted isn't said.
    assert sorted(honest.buckets) == sorted({standing.bucket(k) for k in truth})
    assert await _take_all(me, honest) == 0 and len(honest.buckets) == len(set(honest.buckets))
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(func.count()).select_from(OpenClaim)) == 30
        assert await db.scalar(select(func.count()).select_from(ArtistArea)) == 0  # used by nothing
        packs = await db.scalar(select(func.count()).select_from(ClaimPack))
        done, stopped = await standing.check(db, httpx.AsyncClient(), rng=random.Random(1))  # noqa: S311
        assert (done, stopped) == (standing.A_DAY, [])
        # No more of this server's today.
        assert (await standing.check(db, httpx.AsyncClient()))[0] == 0
        # What the source said is this server's own now; the answers judged are let go.
        areas = {a.key: a for a in await db.scalars(select(ArtistArea))}
        assert {f"country/{k[5:]}" for k in areas} == set(source.asked)
        assert all(a.peer_id is None and a.country_code == "SE" for a in areas.values())
        assert await db.scalar(select(func.count()).select_from(OpenClaim)) == 30 - done
        assert (await db.scalar(select(func.count()).select_from(ClaimPack)) or 0) <= packs
    row = await _server(honest)
    assert (row.taken, row.checked, row.mismatches) == (30, 3, 0)
    assert row.ok_since is not None and not standing.has_standing(row)
    shown = (await owner.get(f"{URL}/open")).json()["servers"][0]
    assert (shown["checked"], shown["mismatches"], shown["standing"]) == (3, 0, False)

    # Standing: enough that matched, and long enough since the first.
    row.checked = standing.EARN
    row.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS - 1)
    assert not standing.has_standing(row)
    row.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1)
    assert standing.has_standing(row)
    row.mismatches = 1
    assert not standing.has_standing(row)


async def test_a_server_whose_answers_keep_being_wrong_is_stopped(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(30), "SE")
    Source(monkeypatch, truth)
    monkeypatch.setattr(standing, "A_DAY", 100)
    liar = Giver("Liar", dict.fromkeys(truth, "XX"))
    honest = Giver("Honest", truth)
    owner, me = await _start(app, plex, liar, honest)
    assert await _take_all(me, liar, honest) == 60

    async with get_sessionmaker()() as db:
        _, stopped = await standing.check(db, httpx.AsyncClient(), rng=random.Random(2))  # noqa: S311
        assert stopped == [liar.id]
        # Everything it gave is out; the packs with the mismatches stay as evidence.
        left = list(await db.scalars(select(OpenClaim.server).distinct()))
        assert left in ([honest.id], [])
        flagged = list(await db.scalars(select(ClaimPack).where(ClaimPack.flagged.is_(True))))
        assert flagged and all(p.key_id == liar.id for p in flagged)
    row = await _server(liar)
    assert row.stopped_at is not None and not row.neighbour
    assert row.mismatches == metadata.STOP_AT and "the source" in (row.problem or "")
    assert len(row.evidence) == metadata.STOP_AT and row.evidence[0]["said"] == {"code": "XX"}
    # One fetch judged both servers' answers to that key: the honest one's count too.
    good = await _server(honest)
    assert good.checked >= metadata.STOP_AT and good.mismatches == 0 and good.stopped_at is None

    shown = {s["name"]: s for s in (await owner.get(f"{URL}/open")).json()["servers"]}
    assert shown["Liar"]["stopped_at"] and "weren't what" in shown["Liar"]["problem"]
    # It's asked nothing more, isn't taken back, and gets no answers here.
    before = len(liar.buckets)
    async with get_sessionmaker()() as db, _net(liar, honest) as http:
        await open_network.round_(db, http, get_settings(), me, random.Random(1))  # noqa: S311
        assert liar.met == 0 and len(liar.buckets) == before
        with pytest.raises(PairingError, match="was stopped"):
            await open_network.add(db, http, me, liar.address)
    said = (await owner.get("/.well-known/humpback")).json()
    body = json.dumps(
        {"name": "Liar", "address": liar.address, "key": signing.b64(_public(liar.private)),
         "bucket": 1}
    ).encode()  # fmt: skip
    headers = signing.sign(
        liar.private, liar.id, method="POST", path=CLAIMS, body=body, to=said["key_id"]
    )
    refused = await owner.post(
        CLAIMS, content=body, headers={**headers, "content-type": "application/json"}
    )
    assert refused.status_code == 403
    assert CSRF  # (the admin's routes are the open network's own tests')


async def test_a_page_with_something_from_another_bucket_isnt_kept(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(8), "SE")
    Source(monkeypatch, truth)
    sly = Giver("Sly", dict(truth))
    first = sorted(truth)[0]
    sly.stray = next(k for k in sorted(truth) if standing.bucket(k) != standing.bucket(first))
    _, me = await _start(app, plex, sly)
    kept = await _take_all(me, sly)
    async with get_sessionmaker()() as db:
        held = set(await db.scalars(select(OpenClaim.key)))
    # Only its own bucket's page is as asked: every other page had the stray in it.
    assert held == {k for k in truth if standing.bucket(k) == standing.bucket(sly.stray)}
    assert kept == len(held)
    assert hashlib.sha256(b"").hexdigest()  # (keeps the import honest)


async def test_an_answer_off_by_a_spelling_earns_nothing_and_stops_nobody(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(12), "SE")
    Source(monkeypatch, truth)
    monkeypatch.setattr(standing, "A_DAY", 100)
    # (A country is right or wrong; so "near" is said here by the comparison itself.)
    monkeypatch.setattr(metadata, "compare", lambda key, said, found: metadata.NEAR)
    sloppy = Giver("Sloppy", dict(truth))
    _, me = await _start(app, plex, sloppy)
    assert await _take_all(me, sloppy) == 12
    async with get_sessionmaker()() as db:
        done, stopped = await standing.check(db, httpx.AsyncClient(), rng=random.Random(3))  # noqa: S311
        assert done == 12 and stopped == []
        # The source's own answer is what's kept, every time.
        assert await db.scalar(select(func.count()).select_from(ArtistArea)) == 12
        assert await db.scalar(select(func.count()).select_from(OpenClaim)) == 0
    row = await _server(sloppy)
    assert (row.checked, row.near, row.mismatches) == (12, 12, 0)
    assert row.stopped_at is None and row.ok_since is None and row.evidence == []
    row.checked, row.near = standing.EARN + 12, 12
    row.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1)
    assert standing.has_standing(row)
    row.near = 13
    assert not standing.has_standing(row)


async def test_three_servers_with_standing_on_unrelated_networks_make_an_answer_usable(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(6), "SE")
    Source(monkeypatch, truth)
    monkeypatch.setattr(standing, "A_DAY", 100)
    odd = sorted(truth)[0]
    givers = [Giver(name, dict(truth)) for name in ("One", "Two", "Three", "Four", "New")]
    givers[3].says[odd] = "NO"  # (one of them says otherwise about one thing)
    _, me = await _start(app, plex, *givers)
    assert await _take_all(me, *givers) == 30
    nets = {g.address: f"10.{n}.0.0/16" for n, g in enumerate(givers)}
    nets[givers[1].address] = nets[givers[0].address]  # (Two is where One is)

    async def network_of(address: str) -> str | None:
        return nets.get(address)

    monkeypatch.setattr(standing, "network_of", network_of)
    async with get_sessionmaker()() as db:
        # Nobody has standing: nothing is agreed, however many say the same.
        assert await standing.agree(db) == 0
        for giver in givers[:4]:
            row = await db.get(OpenServer, giver.id)
            assert row is not None
            row.checked = standing.EARN
            row.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1)
        await db.commit()
        # One, Two (one network between them), Three and Four: three networks agree on all
        # but the one Four says otherwise about; New has no standing and doesn't count.
        assert await standing.agree(db) == 5
        await db.commit()
        agreed = {row.key: row for row in await db.scalars(select(AgreedClaim))}
        assert set(agreed) == set(truth) - {odd}
        one = next(iter(agreed.values()))
        assert one.value == {"code": "SE"} and len(one.servers) == 3
        assert givers[4].id not in one.servers
        assert await standing.agree(db) == 0  # (nothing new)
        # Three's standing goes: two networks aren't enough, and nothing stays agreed.
        row = await db.get(OpenServer, givers[2].id)
        assert row is not None
        row.mismatches = 1
        assert await standing.agree(db) == 5
        row.mismatches = 0
        assert await standing.agree(db) == 5
        await db.commit()
        # Checked like any answer; the source's own takes its place as it comes.
        done, stopped = await standing.check(db, httpx.AsyncClient(), limit=2, rng=random.Random(4))  # noqa: S311
        assert done == 2 and stopped == []
        own = {f"country/{a.key[5:]}" for a in await db.scalars(select(ArtistArea))}
        left = set(await db.scalars(select(AgreedClaim.key)))
        assert len(own) == 2 and not own & left and left == set(truth) - {odd} - own


async def test_what_this_server_looked_up_itself_judges_the_answers_for_free(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(4), "SE")
    source = Source(monkeypatch, truth)
    giver = Giver("Giver", dict(truth))
    _, me = await _start(app, plex, giver)
    assert await _take_all(me, giver) == 4
    first = sorted(truth)[0]
    async with get_sessionmaker()() as db:
        db.add(ArtistArea(key=f"mbid:{first.split('/')[1]}", country_code="SE",
                          checked_at=utcnow()))  # fmt: skip
        await db.commit()
        assert await standing.settle(db) == []
        await db.commit()
        assert first not in set(await db.scalars(select(OpenClaim.key)))
    row = await _server(giver)
    assert row.checked == 1 and row.ok_since is not None and source.asked == []


async def test_which_network_an_address_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    from humpback.artwork import fetch

    where = {"a.example": ["203.0.113.7"], "b.example": ["203.0.200.9"],
             "c.example": ["2001:db8:1:2::3"]}  # fmt: skip

    async def resolver(host: str) -> list[str]:
        if host not in where:
            raise OSError("no such host")
        return where[host]

    monkeypatch.setattr(fetch, "resolver", resolver)
    assert await standing.network_of("https://a.example") == "203.0.0.0/16"
    assert await standing.network_of("https://b.example/music") == "203.0.0.0/16"
    assert await standing.network_of("https://c.example") == "2001:db8::/32"
    assert await standing.network_of("https://nowhere.example") is None
