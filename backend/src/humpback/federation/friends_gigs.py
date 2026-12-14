"""Gigs between paired servers: the record of the gigs a server's people chose to share
with other servers, as it signs it for the open network (humpback.federation.gigs), given
to a paired server that asks. On the open network a record is shown from servers that
have earned standing; between paired servers, from those an admin chose to take it from.

- **Giving** (to each paired server, until an admin turns it off for that one): the
  server's own record, made as for the open network (each person's choice of what they
  share, and the admin's of whether anything is), signed as it is there. Asking names
  nothing, so there's no summary.
- **Taking** (off until an admin turns it on for a paired server): every hour, kept on the
  pairing's state when it's signed with that server's key and reads as a record, and
  newer than the one held.
- **Using it**: shown as the open network's records are (humpback.federation.gigs.events),
  to the people here who choose to see gigs other servers shared, by artists they listen
  to and near them, worked out here.
- **Let go** when taking is turned off or the pairing ends.

A gig somebody typed in can't be checked, so it's only ever that server's word, and a
record isn't passed on from here.
"""

from __future__ import annotations

import binascii
import datetime as dt
import logging
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Peer, PeerExchange
from humpback.db.models.base import utcnow
from humpback.federation import friends, gigs, metadata, signing
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

PATH = "/federation/gigs"


class NotGiven(Exception):
    """This server gives that one nothing of this (an admin turned it off)."""


# --- giving -----------------------------------------------------------------------------------


async def give(db: AsyncSession, me: OurKey, asker: Peer) -> dict[str, str]:
    """This server's own record, as signed for the open network (made again when it's due).
    NotGiven: giving to that server is off. The caller commits."""
    if not await friends.gives(db, asker.id, friends.GIGS):
        raise NotGiven
    kept = await gigs.own(db, me)
    return {"record": str(kept["record"]), "signature": str(kept["signature"])}


async def exchanged(db: AsyncSession) -> bool:
    """Whether gigs go to any paired server (giving is on for it) or come from one (taking
    is)."""
    for peer_id in await db.scalars(select(Peer.id)):
        if await friends.gives(db, peer_id, friends.GIGS):
            return True
    return bool(await friends.taking(db, friends.GIGS))


# --- taking -----------------------------------------------------------------------------------


def _read(peer: Peer, given: Any, now: dt.datetime) -> tuple[str, str, dt.datetime, int]:
    """A record as a paired server gave it, once it's signed with its key and reads as one:
    the text, the signature, when it was made and how many gigs. PairingError otherwise."""
    unreadable = PairingError(f"{peer.name} gave gigs that can't be read.")
    if not isinstance(given, dict):
        raise unreadable
    body, signature = given.get("record"), given.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str):
        raise unreadable
    if len(body) > gigs.BODY_AT_MOST:
        raise unreadable
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(peer.public_key))
        public.verify(signing.unb64(signature), gigs.SIGNS + body.encode())
    except (InvalidSignature, ValueError, binascii.Error) as exc:
        raise PairingError(f"{peer.name} gave gigs it hadn't signed.") from exc
    found = gigs.read(body)
    if found is None or found[0].signer != peer.key_id:
        raise unreadable
    record, made = found
    if made > now + dt.timedelta(minutes=5):
        raise unreadable
    return body, signature, made, len(record.gigs)


async def take(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, peer: Peer) -> int:
    """Ask a paired server for its record, and keep it when it's newer than the one held.
    Returns how many gigs a new one has (0: none, or nothing new). A problem is kept on
    the pairing's state. Commits."""
    row = await friends.state(db, peer.id, friends.GIGS)
    if not row.take or row.stopped_at is not None:
        return 0
    peer_id, name = peer.id, peer.name
    now = utcnow()
    kept = 0
    try:
        body, signature, made, count = _read(peer, await metadata._ask(http, me, peer, PATH), now)
        row = await friends.state(db, peer_id, friends.GIGS)
        had = (row.said or {}).get("made")
        try:
            newer = had is None or made > dt.datetime.fromisoformat(str(had))
        except ValueError:
            newer = True
        if newer:
            row.said = {
                "count": count,
                "record": body,
                "signature": signature,
                "made": made.isoformat(),
            }
            row.taken += count
            row.taken_at = now
            kept = count
        row.problem = None
        row.to_ask, row.looked_at = 0, utcnow()
    except PairingError as exc:
        await db.rollback()
        row = await friends.state(db, peer_id, friends.GIGS)
        row.problem = str(exc)
        log.info("Gigs from %s: %s", name, exc)
    await db.commit()
    return kept


# --- using it ---------------------------------------------------------------------------------


async def records(
    db: AsyncSession, now: dt.datetime, peer_id: int | None = None
) -> list[tuple[str, Any]]:
    """The records of the paired servers gigs are taken from (or of one), made lately: (its
    key id, the record), for gigs.events."""
    query = (
        select(PeerExchange, Peer.key_id)
        .join(Peer, Peer.id == PeerExchange.peer_id)
        .where(
            PeerExchange.kind == friends.GIGS,
            PeerExchange.take.is_(True),
            PeerExchange.stopped_at.is_(None),
        )
        .order_by(PeerExchange.peer_id)
    )
    if peer_id is not None:
        query = query.where(PeerExchange.peer_id == peer_id)
    out = []
    for row, key_id in await db.execute(query):
        body = (row.said or {}).get("record")
        found = gigs.read(body) if isinstance(body, str) else None
        if found is not None and found[1] >= now - gigs.FRESH and found[0].signer == key_id:
            out.append((key_id, found[0]))
    return out


async def held(db: AsyncSession, peer_id: int) -> int:
    """How many upcoming gigs of a paired server's record are shown from here."""
    now = utcnow()
    today = now.date()
    count = 0
    for _, record in await records(db, now, peer_id):
        for gig in record.gigs:
            end = dt.date.fromisoformat(gig.end or gig.date)
            count += end >= today
    return count
