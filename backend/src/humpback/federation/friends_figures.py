"""The network's figures and its map, between paired servers: the records each server makes
of itself for the open network (humpback.federation.census: its counts and three
sketches; humpback.federation.world_map: what share of its albums falls in each part of
the map), given to a paired server that asks. On the open network a server's records are
used once it has standing here; between paired servers, once an admin chose to take them.

- **Giving** (to each paired server, until an admin turns it off for that one): the
  server's own records, made as for the open network, and only those its admin lets go
  out at all (being counted, giving the library's shape). Asking names nothing.
- **Taking** (off until an admin turns it on for a paired server): every hour, kept on
  the pairing's state when signed with that server's key, read as records, and newer
  than those held.
- **Using it**: added up with this server's own and those of servers with standing here
  (census.overview), and compared with on the map (world_map.overview).
- **Let go** when taking is turned off or the pairing ends.

Counts and shapes only: neither record says what a library holds.
"""

from __future__ import annotations

import binascii
import datetime as dt
import logging
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import Peer, PeerExchange
from humpback.db.models.base import utcnow
from humpback.federation import census, friends, metadata, signing, world_map
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

PATH = "/federation/figures"
# Each record: its module, and how long its text may be.
RECORDS: dict[str, tuple[ModuleType, int]] = {
    "census": (census, 20_000),
    "map": (world_map, 250_000),
}


class NotGiven(Exception):
    """This server gives that one nothing of this (an admin turned it off)."""


# --- giving -----------------------------------------------------------------------------------


async def give(
    db: AsyncSession, me: OurKey, data_dir: Path, asker: Peer
) -> dict[str, dict[str, str] | None]:
    """This server's own records, as signed for the open network (made again when due);
    None for one its admin doesn't let go out, or that it has none of. NotGiven: giving
    to that server is off. The caller commits."""
    if not await friends.gives(db, asker.id, friends.FIGURES):
        raise NotGiven
    await census.own(db, me)
    await world_map.own(db, me, data_dir)
    return {"census": await census.to_give(db, me), "map": await world_map.to_give(db, me)}


# --- taking -----------------------------------------------------------------------------------


def _read(peer: Peer, name: str, given: Any, now: dt.datetime) -> tuple[str, str, dt.datetime]:
    """One of a paired server's records, once it's signed with its key and reads as that
    record: the text, the signature, and when it was made. PairingError otherwise."""
    module, most = RECORDS[name]
    unreadable = PairingError(f"{peer.name} gave figures that can't be read.")
    if not isinstance(given, dict):
        raise unreadable
    body, signature = given.get("record"), given.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > most:
        raise unreadable
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(peer.public_key))
        public.verify(signing.unb64(signature), module.SIGNS + body.encode())
    except (InvalidSignature, ValueError, binascii.Error) as exc:
        raise PairingError(f"{peer.name} gave figures it hadn't signed.") from exc
    found = module.read(body)
    if found is None or found[0].signer != peer.key_id:
        raise unreadable
    made: dt.datetime = found[-1]
    if made > now + dt.timedelta(minutes=5):
        raise unreadable
    return body, signature, made


async def take(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, peer: Peer) -> int:
    """Ask a paired server for its records, and keep each that's newer than the one held
    (one it no longer gives goes). Returns how many new ones were kept. A problem is kept
    on the pairing's state. Commits."""
    row = await friends.state(db, peer.id, friends.FIGURES)
    if not row.take or row.stopped_at is not None:
        return 0
    peer_id, name = peer.id, peer.name
    now = utcnow()
    kept = 0
    try:
        answer = await metadata._ask(http, me, peer, PATH)
        if not isinstance(answer, dict):
            raise PairingError(f"{name} gave figures that can't be read.")
        found = {
            kind: _read(peer, kind, answer[kind], now)
            for kind in RECORDS
            if answer.get(kind) is not None
        }
        row = await friends.state(db, peer_id, friends.FIGURES)
        said: dict[str, Any] = {}
        for kind, (body, signature, made) in found.items():
            had = (row.said or {}).get(kind)
            try:
                newer = not isinstance(had, dict) or made > dt.datetime.fromisoformat(
                    str(had.get("made"))
                )
            except ValueError:
                newer = True
            if newer:
                had = {"record": body, "signature": signature, "made": made.isoformat()}
                kept += 1
            said[kind] = had
        row.said = {"count": len(said), **said}
        if kept:
            row.taken += kept
            row.taken_at = now
        row.problem = None
        row.to_ask, row.looked_at = 0, utcnow()
    except PairingError as exc:
        await db.rollback()
        row = await friends.state(db, peer_id, friends.FIGURES)
        row.problem = str(exc)
        log.info("Figures from %s: %s", name, exc)
    await db.commit()
    return kept


# --- using it ---------------------------------------------------------------------------------


async def records(
    db: AsyncSession, now: dt.datetime, kind: str, peer_id: int | None = None
) -> list[tuple[str, Any]]:
    """The paired servers' records of a kind ("census", "map") that are taken, made lately:
    (its key id, the record as its module reads it)."""
    module, _ = RECORDS[kind]
    query = (
        select(PeerExchange, Peer.key_id)
        .join(Peer, Peer.id == PeerExchange.peer_id)
        .where(
            PeerExchange.kind == friends.FIGURES,
            PeerExchange.take.is_(True),
            PeerExchange.stopped_at.is_(None),
        )
        .order_by(PeerExchange.peer_id)
    )
    if peer_id is not None:
        query = query.where(PeerExchange.peer_id == peer_id)
    out = []
    for row, key_id in await db.execute(query):
        had = (row.said or {}).get(kind)
        body = had.get("record") if isinstance(had, dict) else None
        found = module.read(body) if isinstance(body, str) else None
        if found is not None and found[-1] >= now - module.FRESH and found[0].signer == key_id:
            out.append((key_id, found))
    return out


async def held(db: AsyncSession, peer_id: int) -> int:
    """How many of a paired server's records (figures, map) are used here."""
    now = utcnow()
    return sum([len(await records(db, now, kind, peer_id)) for kind in RECORDS])
