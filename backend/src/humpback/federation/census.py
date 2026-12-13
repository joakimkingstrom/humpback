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
sketch made up to look like a million tracks, counts for nothing until then. Two servers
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
    CensusRecord,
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


async def take(db: AsyncSession, server: OpenServer, given: Any) -> bool:
    """Keep the record a server gave of itself at a meeting, when it's signed with its key
    and reads as one. The caller commits."""
    if not isinstance(given, dict):
        return False
    body, signature = given.get("record"), given.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > 20_000:
        return False
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(server.public_key))
        public.verify(signing.unb64(signature), SIGNS + body.encode())
    except InvalidSignature, ValueError, binascii.Error:
        return False
    found = read(body)
    now = utcnow()
    if found is None or found[0].signer != server.key_id:
        return False
    made = found[2]
    if made > now + dt.timedelta(minutes=5):
        return False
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
    waiting = 0
    for row in await db.scalars(
        select(CensusRecord)
        .where(CensusRecord.made_at >= now - FRESH)
        .order_by(CensusRecord.key_id)
    ):
        if row.key_id in asked or (found := read(row.body)) is None:
            continue
        if row.key_id in trusted:
            records.append(found)
        else:
            waiting += 1  # (its word about itself counts once it has standing here)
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
