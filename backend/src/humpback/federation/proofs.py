"""Proof that a server of the open network lies, from two packs it signed.

A server gives answers it looked up at the source itself, each with when it asked
(`fetched`), in packs it signs (humpback.federation.standing). One lookup has one answer.
So two packs signed by one server that give **different answers to the same key at the
same `fetched`** are proof that it lied to someone: no lookup is needed, and anyone with the
two packs and the server's key can check it.

**Where proofs are found.**

- Here, when a server gives this one an answer it already holds from it, for the same
  lookup, but different.
- From a doubt (standing.doubts_to_tell): a doubt names the pack the wrong answer came in.
  A server that holds an answer of the same server's to the same key, from another pack,
  asks the teller for that pack and compares.
- From a proof another server tells of: it names the two packs, which are asked for and
  checked here, the same way.

**What a proof does.** The server is stopped at once, whatever its record or standing (it
is no longer a matter of how many answers were wrong), and both packs are kept, so the
proof can be told on.

**Told on.** Unlike a doubt, a proof needs no trust in whoever tells it: the answer to a
meeting names a few (`proofs`), and the packs are given by `POST /federation/open/packs`,
only packs that are evidence or part of a proof.

What "different" means is the checks' own: answers off by a spelling, an accent or a date's
exactness are no proof (metadata.compare).
"""

from __future__ import annotations

import binascii
import datetime as dt
import hashlib
import json
import logging
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import claims
from humpback.config import Settings
from humpback.db.models import ClaimPack, OpenClaim, OpenProof, OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import metadata, open_network, signing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

PATH = "/federation/open/packs"
TELL = 5  # proofs told at a meeting, the newest
TELL_DAYS = 30
WANT = 4  # packs asked for at a meeting (two proofs' worth)
FOLLOWS = 1  # the request for packs: part of the meeting's exchange
PACK_AT_MOST = 8_000_000
READ_AT_MOST = 16_000_000  # (an answer with packs: the open network's are far smaller)
PROVED = "It signed two different answers to one lookup of the source: proof that it lies."
HASH = r"^[0-9a-f]{64}$"


class _Proof(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str = Field(pattern=claims.KEY.pattern)
    maker: str = Field(pattern=open_network.KEY_ID.pattern)
    packs: tuple[str, str]


class _Doubt(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str = Field(pattern=claims.KEY.pattern)
    maker: str = Field(pattern=open_network.KEY_ID.pattern)
    pack: str | None = Field(default=None, pattern=HASH)


class _Wants(BaseModel):
    model_config = ConfigDict(extra="ignore")
    want: list[str] = Field(max_length=WANT)


class _Given(BaseModel):
    model_config = ConfigDict(extra="ignore")
    pack: str = Field(max_length=PACK_AT_MOST)
    signature: str = Field(max_length=200)


class _Packs(BaseModel):
    model_config = ConfigDict(extra="ignore")
    packs: list[_Given] = Field(max_length=WANT)


def name(body: str) -> str:
    """A pack's name: the SHA-256 of its text."""
    return hashlib.sha256(body.encode()).hexdigest()


def answer_in(maker: OpenServer, body: str, signature: str, key: str) -> metadata._ClaimIn | None:
    """The answer to `key` in a pack `maker` signed: None when it isn't signed by it, doesn't
    read as a pack of its, or has no answer to that key."""
    if len(body) > PACK_AT_MOST:
        return None
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(maker.public_key))
        public.verify(signing.unb64(signature), metadata.SIGNS + body.encode())
        read = metadata._PackIn.model_validate_json(body)
    except InvalidSignature, ValueError, binascii.Error, ValidationError:
        return None
    if read.signer != maker.key_id:
        return None
    return next((c for c in read.claims if c.key == key), None)


def _when(claim: metadata._ClaimIn) -> dt.datetime | None:
    try:
        at = dt.datetime.fromisoformat(claim.fetched)
    except ValueError:
        return None
    return at if at.tzinfo is not None else None


def contradicts(key: str, one: metadata._ClaimIn, other: metadata._ClaimIn) -> bool:
    """Whether two answers to `key` are one lookup answered two ways: asked at the same
    address at the same time, and different (not merely off by a spelling)."""
    if one.key != key or other.key != key or one.asked != other.asked:
        return False
    at, other_at = _when(one), _when(other)
    if at is None or at != other_at:
        return False
    try:
        said, also = metadata.clean(key, one.value), metadata.clean(key, other.value)
    except ValueError:
        return False
    return metadata.compare(key, said, also) == metadata.DIFFERENT


async def keep_pack(db: AsyncSession, maker: OpenServer, body: str, signature: str) -> str:
    """Keep a pack as evidence (flagged, so it isn't let go): its name."""
    named = name(body)
    stmt = insert(ClaimPack).values(
        hash=named, peer_id=None, peer_name=maker.name, key_id=maker.key_id,
        public_key=maker.public_key, signature=signature, body=body, claims=0, flagged=True,
    )  # fmt: skip
    await db.execute(stmt.on_conflict_do_update(index_elements=["hash"], set_={"flagged": True}))
    return named


async def proven(
    db: AsyncSession,
    maker: OpenServer,
    key: str,
    packs: tuple[str, str],
    now: dt.datetime | None = None,
    heard_from: str | None = None,
) -> bool:
    """A server proved to lie about `key` by two packs it signed (both kept): it's stopped,
    and the proof kept to be told on. False when it was already proved about that key."""
    from humpback.federation import standing  # (built on this)

    now = now or utcnow()
    held = await db.scalar(
        select(OpenProof.id).where(OpenProof.maker == maker.key_id, OpenProof.key == key)
    )
    if held is not None:
        return False
    first, second = sorted(packs)
    db.add(
        OpenProof(
            maker=maker.key_id, key=key, pack_a=first, pack_b=second, found_at=now,
            heard_from=heard_from,
        )
    )  # fmt: skip
    if maker.stopped_at is None:
        await db.flush()
        await standing.stop(db, maker, now)
    maker.problem = PROVED
    log.warning("open network: %s stopped: two different answers to %s, signed", maker.name, key)
    return True


async def within(
    db: AsyncSession,
    server: OpenServer,
    body: str,
    signature: str,
    given: list[metadata._ClaimIn],
    now: dt.datetime,
) -> bool:
    """A server gave this one a pack: whether an answer in it contradicts one already held
    from it for the same lookup (then it's proved, and stopped)."""
    held = {
        row.key: row
        for row in await db.scalars(
            select(OpenClaim).where(
                OpenClaim.server == server.key_id,
                OpenClaim.key.in_([c.key for c in given]),
            )
        )
    }
    named = name(body)
    for claim in given:
        row = held.get(claim.key)
        if row is None or row.pack == named or _when(claim) != row.fetched_at:
            continue
        before = await db.get(ClaimPack, row.pack)
        if before is None:
            continue
        old = answer_in(server, before.body, before.signature, claim.key)
        if old is None or not contradicts(claim.key, old, claim):
            continue
        await keep_pack(db, server, before.body, before.signature)
        await keep_pack(db, server, body, signature)
        return await proven(db, server, claim.key, (row.pack, named), now)
    return False


async def to_tell(db: AsyncSession, now: dt.datetime | None = None) -> list[dict[str, Any]]:
    """The proofs this server holds, the newest first, for a meeting's answer."""
    now = now or utcnow()
    rows = await db.scalars(
        select(OpenProof)
        .where(OpenProof.found_at >= now - dt.timedelta(days=TELL_DAYS))
        .order_by(OpenProof.found_at.desc(), OpenProof.id.desc())
        .limit(TELL)
    )
    return [{"key": r.key, "maker": r.maker, "packs": [r.pack_a, r.pack_b]} for r in rows]


async def _givable(db: AsyncSession, hashes: list[str]) -> list[ClaimPack]:
    """Of these packs, the ones this server gives: those in a proof, or kept as evidence
    against a server of the open network."""
    if not hashes:
        return []
    in_proofs = select(OpenProof.pack_a).union(select(OpenProof.pack_b))
    evidence = {
        str(e.get("pack"))
        for server in await db.scalars(select(OpenServer).where(OpenServer.mismatches > 0))
        for e in server.evidence or []
        if isinstance(e, dict)
    }
    rows = await db.scalars(
        select(ClaimPack).where(
            ClaimPack.hash.in_(hashes),
            ClaimPack.peer_id.is_(None),
            or_(ClaimPack.hash.in_(in_proofs), ClaimPack.hash.in_(list(evidence) or [""])),
        )
    )
    return list(rows)


async def give(
    db: AsyncSession,
    me: OurKey,
    *,
    method: str,
    path: str,
    query: str,
    body: bytes,
    headers: dict[str, str],
    now: float | None = None,
) -> dict[str, Any]:
    """A server of the open network asks for packs named in a proof or a doubt this one
    told it of. BadSignature, Busy, Stopped, or ValueError (not such a request). The caller
    commits (what was given, against the budget)."""
    from humpback.federation import standing

    signer, said = await open_network.asker(
        db, me, method=method, path=path, query=query, body=body, headers=headers
    )
    try:
        wants = _Wants.model_validate(said)
    except ValidationError as exc:
        raise ValueError("not a request for packs") from exc
    if any(not isinstance(h, str) or len(h) != 64 for h in wants.want):
        raise ValueError("not a request for packs")
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    room, until = await open_network.left_for(db, row)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    places = open_network.places
    if not places.follow(signer, FOLLOWS, at, "packs") and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    found = {p.hash: p for p in await _givable(db, wants.want)}
    out = [
        {"pack": found[h].body, "signature": found[h].signature}
        for h in dict.fromkeys(wants.want)
        if h in found
    ]
    await open_network.spend(db, sum(len(p["pack"]) + len(p["signature"]) for p in out))
    return {"packs": out}


async def _ask(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    teller: OpenServer,
    hashes: list[str],
) -> dict[str, tuple[str, str]]:
    """Ask a server for packs by name: those it gave, by name (checked against the text)."""
    us = await open_network.us(db, settings, me)
    payload = json.dumps({**us, "want": hashes[:WANT]}).encode()
    headers = signing.sign(
        me.private, me.id, method="POST", path=PATH, body=payload, to=teller.key_id
    )
    try:
        got = await http.post(
            f"{teller.address}{PATH}",
            content=payload,
            headers={**headers, "content-type": "application/json"},
        )
    except httpx.HTTPError:
        return {}
    if got.status_code != 200 or len(got.content) > READ_AT_MOST:
        return {}
    try:
        given = _Packs.model_validate_json(got.content).packs
    except ValidationError:
        return {}
    return {name(p.pack): (p.pack, p.signature) for p in given if name(p.pack) in hashes}


async def heard(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    teller: OpenServer,
    doubts: list[Any],
    told: list[Any],
) -> int:
    """After a meeting: the proofs a server told of, and the doubts that may make one with an
    answer held here. The packs that settle it are asked for (`WANT` at most) and checked
    here. Returns how many servers were proved to lie. The caller commits."""
    now = utcnow()
    # (what's to be compared: the key, the maker, and a pack held here or asked for)
    cases: list[tuple[str, OpenServer, str, str]] = []
    wanted: list[str] = []

    async def maker_of(key_id: str) -> OpenServer | None:
        server = await db.get(OpenServer, key_id)
        if server is None or server.key_id in (me.id, teller.key_id):
            return None
        held = await db.scalar(select(OpenProof.id).where(OpenProof.maker == key_id))
        return None if held is not None else server

    for said in told[:TELL]:
        try:
            proof = _Proof.model_validate(said)
        except ValidationError:
            continue
        first, second = proof.packs
        if first == second or not all(len(h) == 64 for h in (first, second)):
            continue
        if (maker := await maker_of(proof.maker)) is None or len(wanted) + 2 > WANT:
            continue
        cases.append((proof.key, maker, first, second))
        wanted += [first, second]
    for said in doubts[:TELL]:
        try:
            doubt = _Doubt.model_validate(said)
        except ValidationError:
            continue
        if doubt.pack is None or len(wanted) + 1 > WANT:
            continue
        if (maker := await maker_of(doubt.maker)) is None:
            continue
        mine = await db.scalar(
            select(OpenClaim).where(OpenClaim.key == doubt.key, OpenClaim.server == maker.key_id)
        )
        if mine is None or mine.pack == doubt.pack:
            continue
        cases.append((doubt.key, maker, mine.pack, doubt.pack))
        wanted.append(doubt.pack)
    if not cases:
        return 0
    got = await _ask(db, http, settings, me, teller, wanted)
    proved = 0
    for key, maker, first, second in cases:
        if maker.stopped_at is not None and maker.problem == PROVED:
            continue
        texts = []
        for h in (first, second):
            if h in got:
                texts.append(got[h])
            elif (kept := await db.get(ClaimPack, h)) is not None:
                texts.append((kept.body, kept.signature))
        if len(texts) != 2:
            continue
        one = answer_in(maker, texts[0][0], texts[0][1], key)
        other = answer_in(maker, texts[1][0], texts[1][1], key)
        if one is None or other is None or not contradicts(key, one, other):
            continue
        names = tuple([await keep_pack(db, maker, body, sig) for body, sig in texts])
        if await proven(db, maker, key, (names[0], names[1]), now, teller.key_id):
            proved += 1
    return proved
