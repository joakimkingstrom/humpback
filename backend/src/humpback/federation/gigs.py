"""Gigs shared between servers: what the people of a server chose to share, given to the
servers it meets, with nobody's name on it.

**What goes out.** Each person decides which of their gigs are shared (humpback.live.sharing),
whatever found them: the ones they added themselves, from a calendar, or from a gig
service (whose terms they're told of where they choose). The server gathers everyone's shared,
upcoming gigs into one record, each gig once, and signs it. The record says what, when and
where: not who shared it, and nothing of where anyone here lives or listens.

**How it travels.** As the network's figures do: a server that takes part in the open
network gives its record to servers that meet it, and they pass it on as it was signed
(humpback.federation.records), so it reaches the network in a few rounds and not one
meeting at a time. A record is signed again only when what's shared has changed, or once
a day, so there's nothing new to pass on meanwhile. A server whose admin has turned
sharing off signs a record with no gigs in it: that takes the place of the last one
wherever it had got to.

**What's believed.** A gig somebody typed in can't be checked against a source, so it is
only ever a server's word. Gigs are shown from servers that have earned standing here
(humpback.federation.standing), and from paired servers an admin chose to take them from
(humpback.federation.friends_gigs), marked as shared by another server, and each person
chooses whether to see them at all. Which gigs are near a person, and by artists they
listen to, is worked out here: nothing about that is asked of anyone.
"""

from __future__ import annotations

import binascii
import datetime as dt
import hashlib
import json
import logging
import re
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import GigRecord, LiveSharing, LiveShow, OpenServer
from humpback.db.models.base import utcnow
from humpback.federation import keys, open_network, signing, standing
from humpback.federation.keys import OurKey
from humpback.live.events import Event, Performer
from humpback.sync.parse import normalise_artist

log = logging.getLogger(__name__)

SIGNS = b"humpback-gigs:"  # what a record's signature is over, before the record
ON_KEY = "gigs.on"
OWN_KEY = "gigs.own"
EVERY = dt.timedelta(hours=1)  # how often a server looks at what its record should say
SIGNED_AGAIN = dt.timedelta(days=1)  # ...and signs it again though nothing changed
FRESH = dt.timedelta(days=7)  # a record older than this isn't shown from
MOST = 200  # gigs in a record, the soonest
BODY_AT_MOST = 150_000
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_MBID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


# --- this server's own record -----------------------------------------------------------------


async def is_on(db: AsyncSession) -> bool:
    """Whether this server gives out the gigs its people share (yes, unless its admin
    said no)."""
    kept = await get_instance_value(db, ON_KEY)
    return not (isinstance(kept, dict) and kept.get("on") is False)


async def set_on(db: AsyncSession, on: bool) -> None:
    await put_instance_value(db, ON_KEY, {"on": bool(on)})


def _id(show: LiveShow) -> str:
    """A gig's id in the record: its own for one added by hand, otherwise a hash, so
    nothing of a calendar's address or a person's rows shows."""
    if show.source == "own":
        return show.source_id[:32]
    return hashlib.sha256(f"{show.source}:{show.source_id}".encode()).hexdigest()[:32]


def _told(show: LiveShow) -> dict[str, Any]:
    acts = [
        {"name": str(p["name"])[:200]}
        | ({"mbid": p["mbid"]} if _MBID.match(str(p.get("mbid") or "")) else {})
        for p in show.performers
        if isinstance(p, dict) and p.get("name")
    ]
    told: dict[str, Any] = {
        "id": _id(show),
        "date": show.start_date.isoformat(),
        "name": show.name[:300],
        "acts": acts[:30],
    }
    optional = {
        "time": show.start_time,
        "end": show.end_date.isoformat() if show.end_date else None,
        "festival": True if show.festival else None,
        "venue": show.venue[:200] if show.venue else None,
        "city": show.city[:200] if show.city else None,
        "country": show.country,
        "lat": round(show.latitude, 4) if show.latitude is not None else None,
        "lon": round(show.longitude, 4) if show.longitude is not None else None,
        "url": link[:500] if (link := show.page_url or show.ticket_url) else None,
    }
    return told | {name: value for name, value in optional.items() if value is not None}


def _same(told: dict[str, Any]) -> tuple[str, str, str]:
    """Two people's rows are one gig when it's the same day, first act and venue."""
    first = normalise_artist(told["acts"][0]["name"]) if told["acts"] else told["name"].lower()
    return told["date"], first, (told.get("venue") or told.get("city") or "").lower()


async def shared(db: AsyncSession, today: dt.date) -> list[dict[str, Any]]:
    """Every gig the people here share, upcoming, each once, the soonest first."""
    from humpback.live import sharing  # (it builds on the gigs' own modules)

    chosen = {
        user_id: list(sources or [])
        for user_id, sources in (
            await db.execute(select(LiveSharing.user_id, LiveSharing.sources))
        ).all()
    }
    from humpback.live.refresh import DATATHISTLE_KEEP

    rows = await db.scalars(
        select(LiveShow)
        .where(
            LiveShow.source.in_(sharing.MAY_SHARE),
            # (A Data Thistle listing this server no longer shows isn't given out either.)
            or_(
                LiveShow.source != "datathistle",
                LiveShow.fetched_at >= utcnow() - DATATHISTLE_KEEP,
            ),
            func.coalesce(LiveShow.end_date, LiveShow.start_date) >= today,
            LiveShow.status != "cancelled",
        )
        .order_by(LiveShow.start_date, LiveShow.start_time.nulls_last(), LiveShow.id)
    )
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for show in rows:
        if not sharing.is_shared(show, chosen.get(show.user_id, [])):
            continue
        told = _told(show)
        if told["acts"]:
            out.setdefault(_same(told), told)
        if len(out) >= MOST:
            break
    return list(out.values())


async def make(db: AsyncSession, me: OurKey, now: dt.datetime | None = None) -> dict[str, Any]:
    """Make this server's record, sign it and keep it. The caller commits."""
    now = now or utcnow()
    gigs = await shared(db, now.date()) if await is_on(db) else []
    # The same as the one kept, and that one made lately: it stands (other servers hold
    # it already, and would only be given it again).
    had = await get_instance_value(db, keys.slot(OWN_KEY, me))
    if isinstance(had, dict) and had.get("from") == me.id and isinstance(had.get("record"), str):
        try:
            same = json.loads(had["record"]).get("gigs") == gigs
            recent = now - dt.datetime.fromisoformat(str(had.get("made"))) < SIGNED_AGAIN
        except ValueError:
            same = recent = False
        if same and recent:
            had = {**had, "looked": now.isoformat()}
            await put_instance_value(db, keys.slot(OWN_KEY, me), had)
            return had
    body = json.dumps(
        {"from": me.id, "made": now.isoformat(), "gigs": gigs},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    kept = {
        "record": body,
        "signature": signing.b64(me.private.sign(SIGNS + body.encode())),
        "made": now.isoformat(),
        "looked": now.isoformat(),
        "from": me.id,
        "gigs": len(gigs),
    }
    await put_instance_value(db, keys.slot(OWN_KEY, me), kept)
    return kept


async def own(db: AsyncSession, me: OurKey, now: dt.datetime | None = None) -> dict[str, Any]:
    """This server's record: the one kept, looked at again when that was an hour ago, it
    was made with another key, or somebody changed what they share (`changed`)."""
    now = now or utcnow()
    kept = await get_instance_value(db, keys.slot(OWN_KEY, me))
    if isinstance(kept, dict) and kept.get("from") == me.id and isinstance(kept.get("record"), str):
        try:
            looked = dt.datetime.fromisoformat(str(kept.get("looked", kept.get("made"))))
            if now - looked < EVERY:
                return kept
        except ValueError:
            pass
    return await make(db, me, now)


async def changed(db: AsyncSession) -> None:
    """Somebody here changed what they share (or the admin, whether anything is): the
    record is looked at again at the next round (both keys' records)."""
    for name in keys.slots(OWN_KEY):
        kept = await get_instance_value(db, name)
        await put_instance_value(db, name, {**kept, "looked": ""} if isinstance(kept, dict) else {})


async def to_give(db: AsyncSession, me: OurKey) -> dict[str, str] | None:
    """What a server that meets this one is given: the record as last made (the worker
    makes it, each round: `own`). With sharing turned off that's a record with no gigs."""
    kept = await get_instance_value(db, keys.slot(OWN_KEY, me))
    if not isinstance(kept, dict) or kept.get("from") != me.id:
        return None
    if not isinstance(kept.get("record"), str):
        return None
    return {"record": kept["record"], "signature": str(kept.get("signature"))}


# --- other servers' records -------------------------------------------------------------------


class _Act(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    name: str = Field(min_length=1, max_length=200)
    mbid: str | None = Field(default=None, pattern=_MBID.pattern)


class _Gig(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    id: str = Field(pattern=r"^[0-9a-f]{8,32}$")
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    name: str = Field(min_length=1, max_length=300)
    acts: list[_Act] = Field(min_length=1, max_length=30)
    time: str | None = Field(default=None, pattern=_TIME.pattern)
    end: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    festival: bool = False
    venue: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    url: str | None = Field(default=None, max_length=500, pattern=r"^https?://\S+$")


class _Record(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    signer: str = Field(alias="from", pattern=r"^[0-9a-f]{32}$")
    made: str = Field(max_length=40)
    gigs: list[_Gig] = Field(max_length=MOST)


def read(body: str) -> tuple[_Record, dt.datetime] | None:
    """A record's text, read strictly: None when it isn't one."""
    try:
        record = _Record.model_validate_json(body)
        made = dt.datetime.fromisoformat(record.made)
        for gig in record.gigs:
            dt.date.fromisoformat(gig.date)
            if gig.end:
                dt.date.fromisoformat(gig.end)
    except ValidationError, ValueError:
        return None
    if made.tzinfo is None:
        return None
    return record, made


async def take(db: AsyncSession, server: OpenServer, given: Any) -> bool:
    """Keep a server's record, given by it or passed on by another, when it's signed with
    its key and reads as one. The caller commits."""
    row = await db.get(GigRecord, server.key_id)
    if not isinstance(given, dict):
        return False
    body, signature = given.get("record"), given.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > BODY_AT_MOST:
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
    made = found[1]
    if made > now + dt.timedelta(minutes=5):
        return False
    if row is None:
        db.add(
            GigRecord(
                key_id=server.key_id, body=body, signature=signature, made_at=made,
                received_at=now,
            )
        )  # fmt: skip
    elif made > row.made_at:
        row.body, row.signature, row.made_at, row.received_at = body, signature, made, now
    return True


async def _held(db: AsyncSession, now: dt.datetime) -> tuple[list[tuple[str, _Record]], int]:
    """The records to show from (paired servers they're taken from, and servers with
    standing here, lately), and how many more are held of servers without it."""
    servers = list(await db.scalars(select(OpenServer)))
    trusted = {s.key_id for s in servers if standing.has_standing(s, now)}
    records, waiting = [], 0
    for row in await db.scalars(
        select(GigRecord).where(GigRecord.made_at >= now - FRESH).order_by(GigRecord.key_id)
    ):
        if (found := read(row.body)) is None:
            continue
        if row.key_id in trusted:
            records.append((row.key_id, found[0]))
        else:
            waiting += 1
    from humpback.federation import friends_gigs  # (built on this)

    paired = await friends_gigs.records(db, now)
    asked = {key_id for key_id, _ in paired}
    asked |= await open_network.also_met(db, asked)
    return [*paired, *((key, record) for key, record in records if key not in asked)], waiting


async def events(db: AsyncSession, now: dt.datetime | None = None) -> list[Event]:
    """The upcoming gigs other servers shared, as the gig sources' events are: for
    matching against a person's artists and place (humpback.live.refresh)."""
    now = now or utcnow()
    today = now.date()
    out: dict[tuple[str, str, str], Event] = {}
    for key_id, record in (await _held(db, now))[0]:
        for gig in record.gigs:
            start = dt.date.fromisoformat(gig.date)
            end = dt.date.fromisoformat(gig.end) if gig.end else None
            if (end or start) < today:
                continue
            same = (
                gig.date,
                normalise_artist(gig.acts[0].name),
                (gig.venue or gig.city or "").lower(),
            )
            out.setdefault(
                same,
                Event(
                    id=f"{key_id[:16]}:{gig.id}",
                    name=gig.name,
                    festival=gig.festival,
                    start_date=start,
                    start_time=gig.time,
                    end_date=end,
                    status="scheduled",
                    venue=gig.venue,
                    city=gig.city,
                    region=None,
                    country=gig.country,
                    latitude=gig.lat,
                    longitude=gig.lon,
                    ticket_url=None,
                    seller=None,
                    page_url=gig.url,
                    performers=[
                        Performer(name=act.name, headliner=position == 0, mbid=act.mbid)
                        for position, act in enumerate(gig.acts)
                    ],
                ),
            )  # fmt: skip
    return list(out.values())


async def overview(db: AsyncSession, me: OurKey) -> dict[str, Any]:
    """Gig sharing as this server's admin sees it."""
    now = utcnow()
    mine = await own(db, me, now)
    records, waiting = await _held(db, now)
    people = await db.scalar(
        select(func.count())
        .select_from(LiveSharing)
        .where(func.jsonb_array_length(LiveSharing.sources) > 0)
    )
    return {
        "on": await is_on(db),
        "given": int(mine.get("gigs") or 0),
        "people": int(people or 0),
        "servers": len(records),
        "held": sum(len(record.gigs) for _, record in records),
        "waiting": waiting,
    }
