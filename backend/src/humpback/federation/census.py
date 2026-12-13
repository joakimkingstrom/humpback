"""The network's figures, with no centre to count them: how many servers there are, and how
many different tracks, albums and artists they hold between them.

**A record each.** A server that takes part in the open network, and hasn't said it would
sooner not be counted, makes a small record of itself once an hour and signs it: its
version, how many tracks, albums and artists its library has, how many answers it has
looked up, and three **sketches**. It gives the record to servers that meet it.

**Different tracks without lists.** Adding up every server's track count would count one
track a thousand times. A sketch (a HyperLogLog: 1,024 small numbers made from the hashes
of the library's MusicBrainz IDs) can be merged with other servers' sketches to estimate how
many different things there are between them, to within a few per cent. It can't be turned
back into a list, and nobody learns what's in anyone's library.

**As seen from here.** A server adds up its own record and those of servers that have
earned standing with it (humpback.federation.standing): weeks of answers that checked out;
and those of paired servers its admin chose to take them from
(humpback.federation.friends_figures).
A record is only a server's word about itself, so a burst of new servers, or one with a
sketch made up to look like a million tracks, counts for nothing until then.

**Vouched for.** Records are passed on (humpback.federation.records), and a server passes
on only its own and those of servers with standing with it: passing one on vouches for
it. A record of a server this one hasn't checked itself, one it knows or one it has never
met (the record carries its key), counts once `VOUCHES` servers with standing here, on
unrelated networks (standing.unrelated), have passed it on within `FRESH`. A server never
met is only counted that way: it isn't asked anything. Two servers
may show somewhat different totals, and a server that has just joined sees only itself
and how many records are waiting.

Counts only: no names, no addresses, nothing of what a library holds.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import json
import logging
import math
from collections.abc import Iterable
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import __version__, own_library
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import (
    AgreedClaim,
    Album,
    Artist,
    ArtistArea,
    CensusHeard,
    CensusRecord,
    CensusVouch,
    Claim,
    OpenServer,
    Track,
)
from humpback.db.models.base import utcnow
from humpback.federation import keys, open_network, signing, standing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

SIGNS = b"humpback-census:"  # what a record's signature is over, before the record
ON_KEY = "census.on"
OWN_KEY = "census.own"
BITS = 10  # a sketch has 2**BITS registers: about 3% out, either way
REGISTERS = 1 << BITS
EVERY = dt.timedelta(hours=1)  # how often a server makes its record again
FRESH = dt.timedelta(days=30)  # a record older than this isn't counted
KINDS = ("tracks", "albums", "artists")
VOUCHES = standing.AGREE  # servers with standing here, on unrelated networks, vouching
MOST_HEARD = 5_000  # records of servers never met, kept


# --- sketches ------------------------------------------------------------------------------


def sketch(values: Iterable[str]) -> bytes:
    """A HyperLogLog of the values: one byte a register."""
    registers = bytearray(REGISTERS)
    for value in values:
        number = int.from_bytes(hashlib.sha256(value.encode()).digest()[:8], "big")
        place = number >> (64 - BITS)
        rest = number & ((1 << (64 - BITS)) - 1)
        rank = (64 - BITS) - rest.bit_length() + 1
        registers[place] = max(registers[place], rank)
    return bytes(registers)


def merge(sketches: Iterable[bytes]) -> bytes:
    out = bytearray(REGISTERS)
    for one in sketches:
        if len(one) == REGISTERS:
            out = bytearray(max(a, b) for a, b in zip(out, one, strict=True))
    return bytes(out)


def estimate(registers: bytes) -> int:
    """About how many different values went into a sketch."""
    m = float(REGISTERS)
    total = sum(2.0**-r for r in registers)
    raw = (0.7213 / (1 + 1.079 / m)) * m * m / total
    zeros = registers.count(0)
    if raw <= 2.5 * m and zeros:
        return round(m * math.log(m / zeros))
    return round(raw)


def about(estimated: int, added_up: int, servers: int) -> int:
    """A figure fit to show. One server's own count is exact: there's nothing to estimate.
    Between several, a sketch is a few per cent out, so only its first two digits mean
    anything (310,000, not 307,848), and it's never more than the servers' counts added up."""
    if servers <= 1:
        return added_up
    least = min(estimated, added_up)
    if least < 100:
        return least
    step = int(10 ** (len(str(least)) - 2))
    return min(added_up, round(least / step) * step)


# --- this server's own record -----------------------------------------------------------------


async def is_on(db: AsyncSession) -> bool:
    """Whether this server is counted (yes, unless its admin said no)."""
    kept = await get_instance_value(db, ON_KEY)
    return not (isinstance(kept, dict) and kept.get("on") is False)


async def set_on(db: AsyncSession, on: bool) -> None:
    await put_instance_value(db, ON_KEY, {"on": bool(on)})


async def _ids(db: AsyncSession, model: Any, library_id: int) -> list[str]:
    return [
        mbid
        for mbid in await db.scalars(
            select(model.mbid)
            .where(
                model.library_id == library_id,
                model.section_key == own_library.SECTION,
                model.mbid.is_not(None),
            )
            .group_by(model.mbid)
        )
        if mbid
    ]


async def _count(db: AsyncSession, model: Any, library_id: int) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(model)
            .where(model.library_id == library_id, model.section_key == own_library.SECTION)
        )
        or 0
    )


async def make(db: AsyncSession, me: OurKey, now: dt.datetime | None = None) -> dict[str, str]:
    """Make this server's record, sign it and keep it. The caller commits."""
    now = now or utcnow()
    own = await own_library.find(db)
    counts = dict.fromkeys(KINDS, 0)
    sketches = {kind: sketch([]) for kind in KINDS}
    if own is not None:
        for kind, model in (("tracks", Track), ("albums", Album), ("artists", Artist)):
            counts[kind] = await _count(db, model, own.id)
            sketches[kind] = sketch(await _ids(db, model, own.id))
    answers = (
        await db.scalar(select(func.count()).select_from(Claim).where(Claim.peer_id.is_(None))) or 0
    ) + (
        await db.scalar(
            select(func.count()).select_from(ArtistArea).where(ArtistArea.peer_id.is_(None))
        )
        or 0
    )
    # What it has analysed and by which models, for servers looking for an analysis
    # (humpback.federation.open_analysis): left out when it gives none.
    from humpback.config import get_settings
    from humpback.federation import open_analysis

    offer = await open_analysis.on_offer(db, get_settings().data_dir)
    body = json.dumps(
        {
            "from": me.id,
            "key": signing.b64(me.public),
            "made": now.isoformat(),
            "version": __version__,
            "counts": counts | {"answers": answers},
            "sketches": {k: base64.b64encode(v).decode() for k, v in sketches.items()},
            **({"analysis": offer} if offer else {}),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    kept = {
        "record": body,
        "signature": signing.b64(me.private.sign(SIGNS + body.encode())),
        "made": now.isoformat(),
    }
    await put_instance_value(db, keys.slot(OWN_KEY, me), kept)
    return kept


async def own(db: AsyncSession, me: OurKey, now: dt.datetime | None = None) -> dict[str, str]:
    """This server's record: the one kept, made again when it's an hour old (or was made
    with another key)."""
    now = now or utcnow()
    kept = await get_instance_value(db, keys.slot(OWN_KEY, me))
    if isinstance(kept, dict) and isinstance(kept.get("record"), str):
        try:
            made = dt.datetime.fromisoformat(str(kept.get("made")))
            if now - made < EVERY and json.loads(kept["record"]).get("from") == me.id:
                return {k: str(kept[k]) for k in ("record", "signature", "made")}
        except ValueError:
            pass
    return await make(db, me, now)


async def to_give(db: AsyncSession, me: OurKey) -> dict[str, str] | None:
    """What a server that meets this one is given: its record as last made (the worker
    makes it, each round: `own`), unless it isn't counted."""
    if not await is_on(db):
        return None
    kept = await get_instance_value(db, keys.slot(OWN_KEY, me))
    if not isinstance(kept, dict) or not isinstance(kept.get("record"), str):
        return None
    try:
        if json.loads(kept["record"]).get("from") != me.id:
            return None
    except ValueError:
        return None
    return {"record": kept["record"], "signature": str(kept.get("signature"))}


# --- other servers' records -------------------------------------------------------------------


class _Counts(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    tracks: int = Field(ge=0, le=100_000_000)
    albums: int = Field(ge=0, le=100_000_000)
    artists: int = Field(ge=0, le=100_000_000)
    answers: int = Field(ge=0, le=1_000_000_000)


class _Record(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    signer: str = Field(alias="from", pattern=r"^[0-9a-f]{32}$")
    key: str | None = Field(default=None, max_length=64)  # (before 13 Dec 2026, none)
    made: str = Field(max_length=40)
    version: str = Field(max_length=40)
    counts: _Counts
    sketches: dict[str, str]


def read(body: str) -> tuple[_Record, dict[str, bytes], dt.datetime] | None:
    """A record's text, read strictly: None when it isn't one."""
    try:
        record = _Record.model_validate_json(body)
        made = dt.datetime.fromisoformat(record.made)
        sketches = {kind: base64.b64decode(record.sketches[kind], validate=True) for kind in KINDS}
    except ValidationError, ValueError, KeyError, binascii.Error:
        return None
    if made.tzinfo is None or any(len(s) != REGISTERS for s in sketches.values()):
        return None
    if any(max(s) > 64 - BITS + 1 for s in sketches.values()):
        return None
    return record, sketches, made


def _checked(
    public_key: str, key_id: str, given: Any
) -> tuple[str, str, tuple[_Record, dict[str, bytes], dt.datetime]] | None:
    """A record given as `{"record", "signature"}`, when it's signed with this key, reads as
    one, is the record of `key_id` and wasn't made in the future: its text, signature and
    what it says."""
    if not isinstance(given, dict):
        return None
    body, signature = given.get("record"), given.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > 20_000:
        return None
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(public_key))
        public.verify(signing.unb64(signature), SIGNS + body.encode())
    except InvalidSignature, ValueError, binascii.Error:
        return None
    found = read(body)
    if found is None or found[0].signer != key_id:
        return None
    if found[2] > utcnow() + dt.timedelta(minutes=5):
        return None
    return body, signature, found


async def take(db: AsyncSession, server: OpenServer, given: Any) -> bool:
    """Keep the record a server gave of itself at a meeting, when it's signed with its key
    and reads as one. The caller commits."""
    checked = _checked(server.public_key, server.key_id, given)
    if checked is None:
        return False
    body, signature, (_, _, made) = checked
    now = utcnow()
    row = await db.get(CensusRecord, server.key_id)
    if row is None:
        db.add(
            CensusRecord(
                key_id=server.key_id, body=body, signature=signature, made_at=made,
                received_at=now,
            )
        )  # fmt: skip
    elif made > row.made_at:
        row.body, row.signature, row.made_at, row.received_at = body, signature, made, now
    return True


async def take_heard(db: AsyncSession, key_id: str, given: Any) -> bool:
    """Keep the record of a server never met, passed on by a neighbour: signed with the key
    it carries, which must be the one its key id is made from. The caller commits."""
    if not isinstance(given, dict) or not isinstance(given.get("record"), str):
        return False
    try:
        key = json.loads(given["record"]).get("key")
        if not isinstance(key, str) or signing.key_id(signing.unb64(key)) != key_id:
            return False
    except ValueError, AttributeError, binascii.Error:
        return False
    checked = _checked(key, key_id, given)
    if checked is None:
        return False
    body, signature, (_, _, made) = checked
    now = utcnow()
    row = await db.get(CensusHeard, key_id)
    if row is None:
        held = await db.scalar(select(func.count()).select_from(CensusHeard)) or 0
        if held >= MOST_HEARD:
            # (Full: the stalest goes, unless this one is staler still.)
            stalest = await db.scalar(select(CensusHeard).order_by(CensusHeard.made_at).limit(1))
            if stalest is None or stalest.made_at >= made:
                return False
            await db.delete(stalest)
        db.add(
            CensusHeard(
                key_id=key_id, body=body, signature=signature, made_at=made, received_at=now
            )
        )
    elif made > row.made_at:
        row.body, row.signature, row.made_at, row.received_at = body, signature, made, now
    return True


async def vouch(
    db: AsyncSession, by: OpenServer, key_ids: Iterable[str], now: dt.datetime | None = None
) -> None:
    """A server with standing here listed these servers' census records: it vouches for
    them. The caller commits."""
    from sqlalchemy.dialects.postgresql import insert

    now = now or utcnow()
    rows = [{"key_id": k, "by": by.key_id, "seen_at": now} for k in set(key_ids) if k != by.key_id]
    if not rows:
        return
    stmt = insert(CensusVouch).values(rows)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["key_id", "by"], set_={"seen_at": stmt.excluded.seen_at}
        )
    )


async def vouched(db: AsyncSession, servers: list[OpenServer], now: dt.datetime) -> set[str]:
    """The servers whose records `VOUCHES` servers with standing here, on unrelated
    networks, have passed on within `FRESH`."""
    trusted = [s for s in servers if standing.has_standing(s, now)]
    if len(trusted) < VOUCHES:
        return set()
    group = await standing.unrelated(trusted)
    by: dict[str, set[str]] = {}
    for vouch_row in await db.scalars(
        select(CensusVouch).where(
            CensusVouch.by.in_(list(group)), CensusVouch.seen_at >= now - FRESH
        )
    ):
        if (g := group.get(vouch_row.by)) is not None:
            by.setdefault(vouch_row.key_id, set()).add(g)
    return {key_id for key_id, groups in by.items() if len(groups) >= VOUCHES}


# --- adding it up ------------------------------------------------------------------------------


async def overview(db: AsyncSession, me: OurKey) -> dict[str, Any]:
    """The network as this server sees it: itself, the servers it has met, and the paired
    servers it takes figures from."""
    from humpback.federation import friends_figures  # (built on this)

    now = utcnow()
    mine = read((await own(db, me, now))["record"])
    assert mine is not None
    paired = await friends_figures.records(db, now, "census")
    asked = {key_id for key_id, _ in paired}
    asked |= await open_network.also_met(db, asked)
    records = [mine, *(found for _, found in paired)]
    servers = list(await db.scalars(select(OpenServer)))
    trusted = {s.key_id for s in servers if standing.has_standing(s, now)}
    stopped = {s.key_id for s in servers if s.stopped_at is not None}
    known = {s.key_id for s in servers}
    vouched_for = await vouched(db, servers, now) - stopped - {me.id}
    waiting = through_others = 0
    for row in await db.scalars(
        select(CensusRecord)
        .where(CensusRecord.made_at >= now - FRESH)
        .order_by(CensusRecord.key_id)
    ):
        if row.key_id in asked or (found := read(row.body)) is None:
            continue
        if row.key_id in trusted:
            records.append(found)
        elif row.key_id in vouched_for:
            records.append(found)
            through_others += 1
        else:
            waiting += 1  # (its word about itself counts once it has standing here)
    # Servers never met: only once vouched for (a record of one since met is above).
    for heard in await db.scalars(
        select(CensusHeard).where(CensusHeard.made_at >= now - FRESH).order_by(CensusHeard.key_id)
    ):
        if heard.key_id in known or heard.key_id in asked or (found := read(heard.body)) is None:
            continue
        if heard.key_id in vouched_for:
            records.append(found)
            through_others += 1
        else:
            waiting += 1
    versions: dict[str, int] = {}
    for record, _, _ in records:
        versions[record.version] = versions.get(record.version, 0) + 1
    levels = dict(
        (
            await db.execute(select(AgreedClaim.level, func.count()).group_by(AgreedClaim.level))
        ).all()
    )
    added_up = {
        kind: sum(getattr(record.counts, kind) for record, _, _ in records) for kind in KINDS
    }
    return {
        "counted": await is_on(db),
        "servers": len(records),
        "paired": len(paired),
        "waiting": waiting,
        "vouched": through_others,
        "known": len(servers) + 1 + len(asked - {s.key_id for s in servers}),
        "versions": dict(sorted(versions.items(), key=lambda v: (-v[1], v[0]))),
        "different": {
            kind: about(
                estimate(merge(sketches[kind] for _, sketches, _ in records)),
                added_up[kind],
                len(records),
            )
            for kind in KINDS
        },
        "added_up": added_up,
        "answers": sum(record.counts.answers for record, _, _ in records),
        "mine": {
            "tracks": mine[0].counts.tracks,
            "albums": mine[0].counts.albums,
            "artists": mine[0].counts.artists,
            "answers": mine[0].counts.answers,
            "taken": sum(s.taken for s in servers),
            "checked": sum(s.checked for s in servers),
            "mismatches": sum(s.mismatches for s in servers),
            "with_standing": sum(1 for s in servers if standing.has_standing(s, now)),
            "stopped": sum(1 for s in servers if s.stopped_at is not None),
            "agreed": sum(levels.values()),
            "established": levels.get(standing.ESTABLISHED, 0),
            "given_mb": round(await open_network.used_today(db, now) / 1_000_000, 1),
        },
    }
