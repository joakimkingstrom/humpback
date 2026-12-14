"""What listeners have taught the dials, between paired servers: the direction of each of
the two dials everyone has in the analysis' numbers (CLAP's), as the open network passes
it on (humpback.federation.open_dials). There it's used only where servers on several
unrelated networks point about the same way; between paired servers it's one server's
word, taken because an admin chose to.

- **Giving** (to each paired server, until an admin turns it off for that one): the
  directions this server's own listeners taught, once a dial agrees well enough with
  answers it wasn't taught with (open_dials.own_word), in a pack it signs (`SIGNS`).
  Asking names nothing, so there's no summary.
- **Taking** (off until an admin turns it on for a paired server): once a day, kept on
  the pairing's state, and only directions in this server's model.
- **Using it**: as the network's direction is used (a start for a dial with few answers
  here, and one more way to try for one with more, used only while nothing taught here
  does better), and before it. Several paired servers: the mean of their directions.
- **Taken out** when taking is turned off or the pairing ends: the dials go by what's
  left at their next update.

Nothing can show a direction wrong (the dial's own answers only say how well it does), so
nothing is checked, and nothing goes further than one step.
"""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import sonic_rounds
from humpback.db.models import Peer, PeerExchange
from humpback.db.models.base import utcnow
from humpback.federation import friends, metadata, open_dials
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

SIGNS = b"humpback-dials:"  # what a pack's signature is over, before the pack
PATH = "/federation/dials"
AGAIN = dt.timedelta(days=1)  # before a paired server is asked again


class NotGiven(Exception):
    """This server gives that one nothing of this (an admin turned it off)."""


# --- giving -----------------------------------------------------------------------------------


async def pack(db: AsyncSession, me: OurKey, asker: Peer) -> dict[str, Any]:
    """A signed pack of what this server's own listeners taught the dials. NotGiven: giving
    to that server is off."""
    if not await friends.gives(db, asker.id, friends.DIALS):
        raise NotGiven
    return friends.signed_pack(me, SIGNS, await open_dials._own(db))


# --- taking -----------------------------------------------------------------------------------


class _PackIn(friends.PackIn):
    items: list[list[Any]] = Field(max_length=len(sonic_rounds.DIALS) * 4)  # type: ignore[assignment]


def read(items: list[Any], ours: str) -> dict[str, dict[str, Any]]:
    """A paired server's directions, read strictly: the dials everyone has, in this server's
    model, said with enough answers and agreement, as unit vectors."""
    out: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, (list, tuple)) or len(item) != 5:
            continue
        dial, model, answers, agreement, encoded = item
        if dial not in sonic_rounds.DIALS or dial in out or model != ours:
            continue
        if not isinstance(answers, int) or isinstance(answers, bool):
            continue
        if not isinstance(agreement, (int, float)) or isinstance(agreement, bool):
            continue
        if not sonic_rounds.LEAST <= answers <= 10**7 or not open_dials.TAKE_FROM <= agreement <= 1:
            continue
        try:
            found = open_dials._unb64(str(encoded))
        except ValueError:
            continue
        low, high = open_dials.DIMS
        direction = open_dials.unit(found) if low <= len(found) <= high else None
        if direction is None:
            continue
        out[dial] = {
            "model": model,
            "answers": answers,
            "agreement": round(float(agreement), 4),
            "direction": [round(float(x), 6) for x in direction],
        }
    return out


async def take(
    db: AsyncSession, http: httpx.AsyncClient, data_dir: Path, me: OurKey, peer: Peer
) -> int:
    """Ask a paired server, once a day, what its listeners taught the dials, and keep what's
    in this server's model. Returns how many dials it gave a direction for. A problem is
    kept on the pairing's state. Commits."""
    row = await friends.state(db, peer.id, friends.DIALS)
    ours = open_dials.model(data_dir)
    if not row.take or row.stopped_at is not None or ours is None:
        return 0
    now = utcnow()
    try:
        if dt.datetime.fromisoformat(str((row.asked or {})["d"])) > now - AGAIN:
            return 0
    except KeyError, ValueError:
        pass
    peer_id, name = peer.id, peer.name
    kept = 0
    try:
        answer = await metadata._ask(http, me, peer, PATH)
        given = friends.read_pack(peer, answer, SIGNS, _PackIn)
        found = read(given.items, ours)
        row = await friends.state(db, peer_id, friends.DIALS)
        if found != (row.said or {}).get("dials"):
            row.taken += len(found)
            row.taken_at = now
        row.said = {"count": len(given.items), "dials": found}
        row.problem = None
        row.to_ask, row.looked_at = 0, utcnow()
        kept = len(found)
    except PairingError as exc:
        await db.rollback()
        row = await friends.state(db, peer_id, friends.DIALS)
        row.problem = str(exc)
        log.info("Dials from %s: %s", name, exc)
    row.asked = {"d": now.isoformat()}  # (asked again tomorrow)
    await db.commit()
    return kept


# --- using it ---------------------------------------------------------------------------------


async def _taken(db: AsyncSession, peer_id: int | None = None) -> list[PeerExchange]:
    query = select(PeerExchange).where(
        PeerExchange.kind == friends.DIALS,
        PeerExchange.take.is_(True),
        PeerExchange.stopped_at.is_(None),
    )
    if peer_id is not None:
        query = query.where(PeerExchange.peer_id == peer_id)
    return list(await db.scalars(query.order_by(PeerExchange.peer_id)))


async def direction(db: AsyncSession, data_dir: Path, dial: str) -> Any | None:
    """The direction paired servers give for a dial, in this server's model (several: the
    mean of theirs); None when none does."""
    ours = open_dials.model(data_dir)
    if ours is None or dial not in sonic_rounds.DIALS:
        return None
    found: list[Any] = []
    for row in await _taken(db):
        one = ((row.said or {}).get("dials") or {}).get(dial)
        if isinstance(one, dict) and one.get("model") == ours:
            vector = open_dials.unit(one.get("direction") or [])
            if vector is not None and (not found or len(vector) == len(found[0])):
                found.append(vector)
    return open_dials.unit(np.mean(found, axis=0)) if found else None


async def held(db: AsyncSession, peer_id: int) -> int:
    """How many dials a paired server gave a direction for (in this server's model, when it
    was taken)."""
    rows = await _taken(db, peer_id)
    dials = ((rows[0].said or {}).get("dials") or {}) if rows else {}
    return sum(1 for one in dials.values() if isinstance(one, dict))
