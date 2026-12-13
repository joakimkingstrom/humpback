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
        self.page = 10_000  # answers a page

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
            if (standing.bucket(k) == said["bucket"] or k == self.stray)
            and k > said.get("after", "")
        )  # fmt: skip
        more = mine[self.page - 1] if len(mine) > self.page else None
        mine = mine[: self.page]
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
        return httpx.Response(200, json={"pack": body, "signature": signature, "next": more})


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


async def test_a_crowd_of_new_servers_cant_shut_out_those_with_standing(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(2), "SE")
    Source(monkeypatch, truth)
    crowd = [Giver(f"Crowd{n}", dict.fromkeys(truth, "XX")) for n in range(standing.MOST_A_KEY)]
    old = Giver("Old", dict(truth))
    late = Giver("Late", dict(truth))
    _, me = await _start(app, plex, *crowd, old, late)
    await _stand(old)
    assert await _take_all(me, *crowd) == 2 * standing.MOST_A_KEY  # (every place taken)
    assert await _take_all(me, late) == 0  # (no standing: no place)
    assert await _take_all(me, old) == 2  # (standing: it takes the place of one without)
    async with get_sessionmaker()() as db:
        by_key = dict(
            (await db.execute(select(OpenClaim.key, func.count()).group_by(OpenClaim.key))).all()
        )
        assert set(by_key.values()) == {standing.MOST_A_KEY}
        held = set(await db.scalars(select(OpenClaim.key).where(OpenClaim.server == old.id)))
        assert held == set(truth)
        # And however many of the crowd say the same, nothing is agreed.
        assert await standing.agree(db) == 0


async def test_servers_with_standing_that_disagree_agree_on_nothing(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(4), "SE")
    Source(monkeypatch, truth)
    odd = sorted(truth)[0]
    honest = [Giver(f"H{n}", dict(truth)) for n in range(3)]
    liars = [Giver(f"L{n}", dict(truth) | {odd: "XX"}) for n in range(3)]
    _, me = await _start(app, plex, *honest, *liars)
    assert await _take_all(me, *honest, *liars) == 24
    nets = {g.address: f"10.{n}.0.0/16" for n, g in enumerate([*honest, *liars])}

    async def network_of(address: str) -> str | None:
        return nets.get(address)

    monkeypatch.setattr(standing, "network_of", network_of)
    await _stand(*honest, *liars)
    async with get_sessionmaker()() as db:
        # Three say one thing about `odd` and three another: neither is agreed.
        assert await standing.agree(db) == 3
        await db.commit()
        assert set(await db.scalars(select(AgreedClaim.key))) == set(truth) - {odd}
        # One server with standing saying otherwise is enough.
        for liar in liars[1:]:
            row = await db.get(OpenServer, liar.id)
            assert row is not None
            row.checked = 0
        await db.commit()
        await standing.agree(db)
        assert set(await db.scalars(select(AgreedClaim.key))) == set(truth) - {odd}


async def test_a_long_good_record_doesnt_buy_a_run_of_lies(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(12), "SE")
    Source(monkeypatch, truth)
    monkeypatch.setattr(standing, "A_DAY", 100)
    turned = Giver("Turned", dict.fromkeys(truth, "XX"))
    _, me = await _start(app, plex, turned)
    async with get_sessionmaker()() as db:
        row = await db.get(OpenServer, turned.id)
        assert row is not None
        row.checked = 1000  # (a thousand that matched, over years)
        row.ok_since = utcnow() - dt.timedelta(days=900)
        await db.commit()
    assert await _take_all(me, turned) == 12
    async with get_sessionmaker()() as db:
        done, stopped = await standing.check(db, httpx.AsyncClient(), limit=4)
        assert (done, stopped) == (4, [])  # (four wrong of 1,004: not yet)
        done, stopped = await standing.check(db, httpx.AsyncClient(), limit=4)
        assert (done, stopped) == (1, [turned.id])  # (the fifth in a fortnight)
        assert await db.scalar(select(func.count()).select_from(OpenClaim)) == 0
    row = await _server(turned)
    assert row.stopped_at is not None and row.mismatches == standing.RECENT_STOP


async def _stand(*givers: Giver) -> None:
    async with get_sessionmaker()() as db:
        for giver in givers:
            row = await db.get(OpenServer, giver.id)
            assert row is not None
            row.checked = standing.EARN
            row.ok_since = utcnow() - dt.timedelta(days=standing.EARN_DAYS + 1)
        await db.commit()


async def test_an_answer_held_widely_and_long_becomes_established(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(3), "SE")
    Source(monkeypatch, truth)
    givers = [Giver(f"G{n}", dict(truth)) for n in range(5)]
    owner, me = await _start(app, plex, *givers)
    assert await _take_all(me, *givers) == 15
    nets = {g.address: f"10.{n}.0.0/16" for n, g in enumerate(givers)}

    async def network_of(address: str) -> str | None:
        return nets.get(address)

    monkeypatch.setattr(standing, "network_of", network_of)
    await _stand(*givers)
    month = dt.timedelta(days=standing.ESTABLISH_DAYS + 1)
    async with get_sessionmaker()() as db:
        # Five networks alike, but only just heard: agreed, no more.
        assert await standing.agree(db) == 3
        await db.commit()
        assert set(await db.scalars(select(AgreedClaim.level))) == {standing.AGREED}
        # Four of the five answers held a month: still not enough.
        rows = list(await db.scalars(select(OpenClaim).order_by(OpenClaim.id)))
        for row in rows:
            if row.server != givers[4].id:
                row.got_at = utcnow() - month
        await db.commit()
        assert await standing.agree(db) == 0
        for row in rows:
            row.got_at = utcnow() - month
        await db.commit()
        assert await standing.agree(db) == 3
        await db.commit()
        assert set(await db.scalars(select(AgreedClaim.level))) == {standing.ESTABLISHED}
    # Getting the same answers again doesn't start the month over.
    async with get_sessionmaker()() as db:
        for row in await db.scalars(select(OpenServer)):
            row.asked = {}
        await db.commit()
    assert await _take_all(me, *givers) == 15
    async with get_sessionmaker()() as db:
        assert await standing.agree(db) == 0
        newest = max(row.got_at for row in await db.scalars(select(OpenClaim)))
        assert utcnow() - newest > dt.timedelta(days=standing.ESTABLISH_DAYS)
    shown = (await owner.get(f"{URL}/open")).json()
    assert (shown["agreed"], shown["established"]) == (3, 3)


async def test_a_doubt_is_checked_first_and_believed_by_nobody(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(8), "SE")
    source = Source(monkeypatch, truth)
    wrong = sorted(truth)[3]
    makers = [Giver(f"M{n}", dict(truth)) for n in range(3)]
    for maker in makers:
        maker.says[wrong] = "XX"  # (three that agree on something that isn't so)
    teller, new = Giver("Teller", {}), Giver("New", {})
    _, me = await _start(app, plex, *makers, teller, new)
    assert await _take_all(me, *makers) == 24
    nets = {g.address: f"10.{n}.0.0/16" for n, g in enumerate(makers)}

    async def network_of(address: str) -> str | None:
        return nets.get(address)

    monkeypatch.setattr(standing, "network_of", network_of)
    await _stand(*makers, teller)
    doubt = [{"key": wrong, "maker": makers[0].id}, {"key": "nonsense", "maker": "x"}]
    async with get_sessionmaker()() as db:
        assert await standing.agree(db) == 8
        # From a server without standing a doubt is nothing.
        row = await db.get(OpenServer, new.id)
        assert row is not None and await standing.doubted(db, row, doubt) == 0
        row = await db.get(OpenServer, teller.id)
        assert row is not None and await standing.doubted(db, row, doubt) == 1
        await db.commit()
        # That maker's answer counts for nothing now: two aren't enough to agree.
        assert await standing.agree(db) == 1
        assert wrong not in set(await db.scalars(select(AgreedClaim.key)))
        await db.commit()
        # And it's what this server asks the source about first.
        done, stopped = await standing.check(db, httpx.AsyncClient(), limit=1)
        assert done == 1 and stopped == [] and source.asked == [wrong]
        # The lookup judged all three; each tells of it in turn, first-hand.
        told = await standing.doubts_to_tell(db)
        assert sorted(d["maker"] for d in told) == sorted(m.id for m in makers)
        assert {d["key"] for d in told} == {wrong}
        long_after = utcnow() + dt.timedelta(days=standing.DOUBT_DAYS + 1)
        assert await standing.doubts_to_tell(db, long_after) == []
    for maker in makers:
        row = await _server(maker)
        assert (row.checked, row.mismatches) == (standing.EARN + 1, 1) and row.stopped_at is None


async def test_doubts_are_told_at_a_meeting(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = dict.fromkeys(_keys(4), "SE")
    Source(monkeypatch, truth)
    maker, teller = Giver("Maker", dict(truth)), Giver("Teller", {})
    _, me = await _start(app, plex, maker, teller)
    assert await _take_all(me, maker) == 4
    await _stand(teller)
    key = sorted(truth)[0]
    teller.doubts = [{"key": key, "maker": maker.id}]
    async with get_sessionmaker()() as db, _net(maker, teller) as http:
        row = await db.get(OpenServer, maker.id)
        assert row is not None
        row.busy_until = utcnow() + dt.timedelta(hours=1)  # (so it's the teller that's met)
        await db.commit()
        await open_network.round_(db, http, get_settings(), me, random.Random(1))  # noqa: S311
        doubted = set(
            await db.scalars(select(OpenClaim.key).where(OpenClaim.doubted_at.is_not(None)))
        )
    assert teller.met == 1 and doubted == {key}


async def test_the_days_budget_for_the_open_network(app: FastAPI, plex: FakePlex) -> None:
    owner, _, _ = await _paired(app, plex)
    said = (await owner.get("/.well-known/humpback")).json()
    await _on()
    async with get_sessionmaker()() as db:
        for key in _keys(40):
            db.add(ArtistArea(key=f"mbid:{key.split('/')[1]}", country_code="SE",
                              checked_at=utcnow()))  # fmt: skip
        await db.commit()
    other = Other("Other")

    async def ask() -> httpx.Response:
        open_network.places = open_network.rounds.Places()  # (a new round each time)
        body = json.dumps(
            {"name": "Other", "address": other.address,
             "key": signing.b64(_public(other.private)), "bucket": standing.bucket(_keys(1)[0])}
        ).encode()  # fmt: skip
        headers = signing.sign(
            other.private, other.id, method="POST", path=CLAIMS, body=body, to=said["key_id"]
        )
        return await owner.post(
            CLAIMS, content=body, headers={**headers, "content-type": "application/json"}
        )

    assert (await ask()).status_code == 200
    now = (await owner.get(f"{URL}/open")).json()
    assert now["mb_a_day"] == open_network.MB_A_DAY
    async with get_sessionmaker()() as db:
        assert await open_network.used_today(db) > 100
        # Yesterday's doesn't count today.
        tomorrow = utcnow() + dt.timedelta(days=1)
        assert await open_network.used_today(db, tomorrow) == 0
    # Nothing a day: asked to try later, until tomorrow.
    put = await owner.put(f"{URL}/open/budget", json={"mb_a_day": 0}, headers=CSRF)
    assert put.status_code == 200 and put.json()["mb_a_day"] == 0
    busy = await ask()
    assert busy.status_code == 429 and 1 <= int(busy.headers["retry-after"]) <= 86_400
    bad = await owner.put(f"{URL}/open/budget", json={"mb_a_day": -1}, headers=CSRF)
    assert bad.status_code == 422
    put = await owner.put(f"{URL}/open/budget", json={"mb_a_day": 5}, headers=CSRF)
    assert put.json()["mb_a_day"] == 5 and (await ask()).status_code == 200
    # Requests count too: none a day is none answered (the megabytes stay as they were).
    put = await owner.put(f"{URL}/open/budget", json={"requests_a_day": 0}, headers=CSRF)
    assert (put.json()["mb_a_day"], put.json()["requests_a_day"]) == (5, 0)
    assert put.json()["used_requests"] >= 2
    assert (await ask()).status_code == 429


async def test_a_trial_lets_private_addresses_take_part(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    assert not open_network.trial() and not open_network.can(settings)
    with pytest.raises(PairingError, match="https"):
        open_network.good_address("http://127.0.0.1:8101")
    monkeypatch.setattr(settings, "open_network_trial", True)
    assert open_network.trial() and open_network.can(settings)
    assert open_network.good_address("http://127.0.0.1:8101") == "http://127.0.0.1:8101"
    # (Its servers are all on one network: each address counts as its own.)
    assert await standing.network_of("http://127.0.0.1:8101") == "127.0.0.1:8101"
    assert await standing.network_of("http://127.0.0.1:8102") == "127.0.0.1:8102"


async def test_a_long_bucket_is_gone_on_with_at_the_next_meeting(
    app: FastAPI, plex: FakePlex, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys_: list[str] = []
    n = 0
    while len(keys_) < 5:  # (five keys of one bucket)
        n += 1
        key = f"country/{uuid.UUID(int=n)}"
        if standing.bucket(key) == 7:
            keys_.append(key)
    truth = dict.fromkeys(keys_, "SE")
    Source(monkeypatch, truth)
    monkeypatch.setattr(standing, "FOLLOWS", 2)
    giver = Giver("Giver", dict(truth))
    giver.page = 2
    _, me = await _start(app, plex, giver)
    rng = random.Random(1)  # noqa: S311

    async def meet() -> int:
        async with get_sessionmaker()() as db, _net(giver) as http:
            row = await db.get(OpenServer, giver.id)
            assert row is not None
            want = await standing.wanted(db)
            kept = await standing.take(db, http, get_settings(), me, row, want, rng)
            await db.commit()
            return kept

    # Two requests a meeting, two answers each: four now, where it stopped remembered.
    assert await meet() == 4
    row = await _server(giver)
    assert row.asked["7"]["after"] == sorted(keys_)[3]
    assert await meet() == 1
    assert isinstance((await _server(giver)).asked["7"], str)
    assert await meet() == 0 and len(giver.buckets) == 3
    assert (await _server(giver)).taken == 5


def test_a_status_for_each_server() -> None:
    now = utcnow()

    def server(**said: Any) -> OpenServer:
        return OpenServer(
            key_id="a" * 32, public_key="", address="https://a.example", name="A",
            **({"checked": 0, "mismatches": 0, "near": 0, "evidence": []} | said),
        )  # fmt: skip

    days = dt.timedelta
    assert standing.status(server(), now) == "new"
    assert standing.status(server(checked=4, ok_since=now), now) == "checking"
    earned = {"checked": standing.EARN, "ok_since": now - days(days=standing.EARN_DAYS + 1)}
    assert standing.status(server(**earned), now) == "standing"
    long = earned | {"ok_since": now - days(days=standing.EARN_DAYS + standing.LONG_DAYS)}
    assert standing.status(server(**long), now) == "long_standing"
    # A mismatch lately is a doubt, whatever its record; an old one isn't.
    lately = [{"key": "release/x", "at": (now - days(days=2)).isoformat()}]
    assert standing.status(server(**long, mismatches=1, evidence=lately), now) == "doubted"
    old = [{"key": "release/x", "at": (now - days(days=standing.RECENT_DAYS + 1)).isoformat()}]
    more = long | {"checked": standing.EARN + 1}
    assert standing.status(server(**more, mismatches=1, evidence=old), now) == "long_standing"
    assert standing.status(server(**long, stopped_at=now), now) == "stopped"
