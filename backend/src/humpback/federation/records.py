"""Signed records, passed from server to server: the network's figures, its map and the
gigs people share.

Each of those is one record a server, signed with that server's key (humpback.federation
.census, .world_map, .gigs). If a server gave its record only to the servers that meet it,
a record would reach the network one meeting at a time. So a server also **passes on** the
records it holds of others, exactly as they were signed: after one round two servers have
a new record, then four, then eight.

**The exchange.** After a meeting, the asking server asks what the other holds
(`POST /federation/open/records`): a list of whose records, of which kind, made when.
It then asks for the ones it lacks or holds an older one of, a set number a meeting, and
the answer is no bigger than a set size; what's left comes at a later meeting, from this
neighbour or another.

**What's passed on.** A server's own records, and those of servers that have earned
standing with it (humpback.federation.standing): what it would itself count or show. A
server it only knows of is never vouched for this way.

**What's taken.** Records of servers this one knows, signed with the key it knows them
by: a server passing a record on can't change it, and can't make one up. Taking a record
is not believing it: it's counted or shown only once its server has standing here, as
before. Census records also carry their server's key, so a neighbour with standing here
can pass on one of a server never met: listing it vouches for it, and the figures count
it once enough servers with standing here do (humpback.federation.census).

**Letting go.** A neighbour that no longer lists a record of its own has stopped giving
it: what was held of it goes. A record that reached this server by way of others is held
until a newer one replaces it or it goes stale.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from types import ModuleType
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.models import CensusHeard, CensusRecord, GigRecord, MapRecord, OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import census, gigs, open_network, signing, standing, world_map
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

PATH = "/federation/open/records"
KINDS: dict[str, tuple[ModuleType, Any]] = {
    "census": (census, CensusRecord),
    "map": (world_map, MapRecord),
    "gigs": (gigs, GigRecord),
}
# A record that came by way of others is asked for again only when the one listed is this
# much newer (the figures are made again every hour and barely change).
NEWER_BY = {
    "census": dt.timedelta(hours=12),
    "map": dt.timedelta(0),
    "gigs": dt.timedelta(0),
}
LISTED = 500  # records of one kind in a list, at most
A_MEETING = 40  # records asked for at one meeting
ANSWER_AT_MOST = 600_000  # bytes of records in one answer (one record always goes)
LIST_AT_MOST = 200_000  # what's read of a list
READ_AT_MOST = 1_000_000  # ...and of an answer with records
FOLLOWS = 2  # the list, and the records: part of the meeting's exchange


class _Asks(BaseModel):
    model_config = ConfigDict(extra="ignore")
    want: list[tuple[str, str]] | None = Field(default=None, max_length=A_MEETING)


def _made(body: str) -> dt.datetime | None:
    try:
        made = dt.datetime.fromisoformat(str(json.loads(body)["made"]))
    except ValueError, KeyError, TypeError:
        return None
    return made if made.tzinfo is not None else None


async def held(
    db: AsyncSession, me: OurKey, now: dt.datetime | None = None
) -> dict[str, dict[str, tuple[dt.datetime, dict[str, str]]]]:
    """What this server gives out, by kind and by whose it is: its own records first, then
    those of servers with standing here, the newest first, `LISTED` of a kind."""
    now = now or utcnow()
    trusted = {
        s.key_id for s in await db.scalars(select(OpenServer)) if standing.has_standing(s, now)
    }
    out: dict[str, dict[str, tuple[dt.datetime, dict[str, str]]]] = {}
    for kind, (module, model) in KINDS.items():
        mine: dict[str, tuple[dt.datetime, dict[str, str]]] = {}
        own = await module.to_give(db, me)
        if own is not None and (made := _made(own["record"])) is not None:
            mine[me.id] = (made, own)
        if trusted:
            rows = await db.scalars(
                select(model)
                .where(model.key_id.in_(trusted), model.made_at >= now - module.FRESH)
                .order_by(model.made_at.desc(), model.key_id)
                .limit(LISTED - len(mine))
            )
            for row in rows:
                mine[row.key_id] = (row.made_at, {"record": row.body, "signature": row.signature})
        out[kind] = mine
    return out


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
    """A server of the open network asks what records this one holds, or for some of them.
    BadSignature, Busy (no place this round, or the day's budget is spent), Stopped, or
    ValueError (not such a request). The caller commits (what was given, against the
    budget)."""
    signer, said = await open_network.asker(
        db, me, method=method, path=path, query=query, body=body, headers=headers
    )
    try:
        asks = _Asks.model_validate(said)
    except ValidationError as exc:
        raise ValueError("not a request for records") from exc
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    room, until = await open_network.left_for(db, row)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    places = open_network.places
    if not places.follow(signer, FOLLOWS, at, "records") and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    mine = await held(db, me)
    if asks.want is None:
        out: dict[str, Any] = {
            "held": {
                kind: [[key_id, made.isoformat()] for key_id, (made, _) in of_kind.items()]
                for kind, of_kind in mine.items()
            }
        }
        await open_network.spend(db, len(json.dumps(out)))
        return out
    given: list[dict[str, str]] = []
    size = 0
    for kind, key_id in asks.want:
        found = mine.get(kind, {}).get(key_id)
        if found is None:
            continue
        one = {"kind": kind, "from": key_id, **found[1]}
        weight = len(one["record"]) + len(one["signature"])
        if given and size + weight > ANSWER_AT_MOST:
            break
        given.append(one)
        size += weight
    await open_network.spend(db, size)
    return {"records": given}


# --- asking -------------------------------------------------------------------------------------


class _Held(BaseModel):
    model_config = ConfigDict(extra="ignore")
    held: dict[str, list[tuple[str, str]]]


class _Given(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: str
    signer: str = Field(alias="from", pattern=open_network.KEY_ID.pattern)
    record: str
    signature: str = Field(max_length=200)


class _Records(BaseModel):
    model_config = ConfigDict(extra="ignore")
    records: list[_Given] = Field(max_length=A_MEETING)


async def _post(
    http: httpx.AsyncClient,
    settings: Settings,
    us: dict[str, str],
    me: OurKey,
    server: OpenServer,
    said: dict[str, Any],
    at_most: int,
) -> bytes | None:
    body = json.dumps({**us, **said}).encode()
    headers = signing.sign(me.private, me.id, method="POST", path=PATH, body=body, to=server.key_id)
    try:
        got = await http.post(
            f"{server.address}{PATH}",
            content=body,
            headers={**headers, "content-type": "application/json"},
        )
    except httpx.HTTPError:
        return None
    if got.status_code != 200 or len(got.content) > at_most:
        return None
    return got.content


async def exchange(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    server: OpenServer,
) -> int:
    """After meeting a neighbour: ask what records it holds, and for those this server
    lacks or holds an older one of. Returns how many were kept. The caller commits."""
    if server.stopped_at is not None:
        return 0
    us = await open_network.us(db, settings, me)
    listed = await _post(http, settings, us, me, server, {}, LIST_AT_MOST)
    if listed is None:
        return 0
    try:
        theirs = _Held.model_validate_json(listed).held
    except ValidationError:
        return 0
    now = utcnow()
    every = {s.key_id: s for s in await db.scalars(select(OpenServer))}
    known = {key_id: s for key_id, s in every.items() if s.stopped_at is None}
    # A neighbour with standing here vouches for the census records it lists, and may pass
    # on those of servers this one has never met (never one known and stopped here).
    vouches = standing.has_standing(server, now)
    if vouches:
        census_listed = [k for k, _ in theirs.get("census", [])[:LISTED] if k != me.id]
        await census.vouch(db, server, census_listed, now)
    # (how much it matters, kind, whose)
    wanted: list[tuple[float, str, str]] = []
    for kind, (module, model) in KINDS.items():
        entries = theirs.get(kind, [])[:LISTED]
        have = {
            row.key_id: row.made_at
            for row in await db.scalars(select(model))
        }  # fmt: skip
        if kind == "census":
            for row in await db.scalars(select(CensusHeard)):
                have.setdefault(row.key_id, row.made_at)
        if server.key_id not in {key_id for key_id, _ in entries}:
            # It no longer gives a record of its own: what was held of it goes.
            if (gone := await db.get(model, server.key_id)) is not None:
                await db.delete(gone)
        for key_id, said in entries:
            heard = kind == "census" and vouches and key_id not in every
            if key_id == me.id or (key_id not in known and not heard):
                continue
            try:
                made = dt.datetime.fromisoformat(said)
            except ValueError:
                continue
            if made.tzinfo is None or made > now + dt.timedelta(minutes=5):
                continue
            if made < now - module.FRESH:
                continue
            mine = have.get(key_id)
            own = key_id == server.key_id
            if mine is not None and made <= mine + (dt.timedelta(0) if own else NEWER_BY[kind]):
                continue
            # The neighbour's own first, then ones this server has none of, then the stalest.
            behind = (made - mine).total_seconds() if mine is not None else float("inf")
            first = 0.0 if own else 1.0 if mine is None else 2.0 - min(behind, 1e9) / 1e10
            wanted.append((first, kind, key_id))
    if not wanted:
        return 0
    ask = [(kind, key_id) for _, kind, key_id in sorted(wanted)[:A_MEETING]]
    answer = await _post(http, settings, us, me, server, {"want": ask}, READ_AT_MOST)
    if answer is None:
        return 0
    try:
        given = _Records.model_validate_json(answer).records
    except ValidationError:
        return 0
    kept = 0
    asked = set(ask)
    for one in given:
        if (one.kind, one.signer) not in asked:
            continue  # (not what was asked for)
        asked.discard((one.kind, one.signer))
        module = KINDS[one.kind][0]
        given_one = {"record": one.record, "signature": one.signature}
        if one.signer not in known:
            # (A server never met: checked against the key its record carries.)
            if one.kind == "census" and await census.take_heard(db, one.signer, given_one):
                kept += 1
            continue
        # (Checked there against the key this server knows that server by.)
        if await module.take(db, known[one.signer], given_one):
            kept += 1
    await db.flush()
    return kept
