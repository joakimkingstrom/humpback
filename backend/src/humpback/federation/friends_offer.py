"""What a paired server has on offer for this one, kind by kind (humpback.federation.friends),
in numbers: for its admin to decide what to take, before taking any of it.

- **Giving** (`mine`): for each kind this server gives the asking one, how much: the
  recordings analysed, the artists it has similar artists for, the texts and ratings, the
  dials its listeners taught well enough, the upcoming gigs, the figures and library shape
  it lets go out, and the artists' pictures chosen (a header picture and a round one are
  two), and the people with an account here when that server may see who they are. None
  for a kind it doesn't give that server.
- **Taking** (`ask`): every hour, whatever is taken, kept on the pairing (`Peer.offer`).
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import round_art
from humpback.config import Settings
from humpback.db.models import Peer, User
from humpback.db.models.base import utcnow
from humpback.federation import (
    friends,
    friends_analysis,
    friends_artwork,
    friends_figures,
    friends_pictures,
    friends_texts,
    friends_words,
    gigs,
    metadata,
    open_dials,
    said,
)
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

PATH = "/federation/offer"

# Not a kind of metadata: who has an account here, shown to a paired server when its admin
# lets it see them (Peer.shows_people), so its admin can share its library by picking.
PEOPLE = "people"

OFFERED = (*friends.KINDS, PEOPLE)


def _upcoming(record: str, today: dt.date) -> int:
    found = gigs.read(record)
    if found is None:
        return 0
    return sum(1 for gig in found[0].gigs if dt.date.fromisoformat(gig.date) >= today)


async def mine(db: AsyncSession, settings: Settings, me: OurKey, asker: Peer) -> dict[str, Any]:
    """How much of each kind this server gives the asking one (None: it doesn't give it).
    The caller commits."""
    out: dict[str, int | None] = dict.fromkeys(OFFERED)
    if await friends.gives(db, asker.id, friends.ANALYSIS):
        summary = await friends_analysis.summary(db, settings.data_dir, asker, None)
        out[friends.ANALYSIS] = int(summary.get("count") or 0)
    if await friends.gives(db, asker.id, friends.SAID):
        items = await friends_words._given(db, asker)
        out[friends.SAID] = sum(1 for key in items if key.startswith(f"{said.SIMILAR}/"))
    if await friends.gives(db, asker.id, friends.TEXTS):
        out[friends.TEXTS] = len(await friends_texts._given(db, asker))
    if await friends.gives(db, asker.id, friends.DIALS):
        out[friends.DIALS] = len(await open_dials._own(db))
    if await friends.gives(db, asker.id, friends.GIGS):
        kept = await gigs.own(db, me)
        out[friends.GIGS] = _upcoming(str(kept.get("record") or ""), utcnow().date())
    if await friends.gives(db, asker.id, friends.FIGURES):
        given = await friends_figures.give(db, me, settings.data_dir, asker)
        out[friends.FIGURES] = sum(1 for record in given.values() if record)
    if await friends.gives(db, asker.id, friends.PICTURES):
        items = await friends_pictures._given(db, settings, asker)
        out[friends.PICTURES] = sum(
            int("background" in choice or "logo" in choice) + int(round_art.KIND in choice)
            for choice in items.values()
        )
    if await friends.gives(db, asker.id, friends.ARTWORK):
        out[friends.ARTWORK] = len(await friends_artwork._given(db, asker))
    if asker.shows_people:
        out[PEOPLE] = int(await db.scalar(select(func.count()).select_from(User)) or 0)
    return out


def read(answer: Any) -> dict[str, int | None]:
    """A paired server's offer, read strictly: a whole number (or None) for each kind known."""
    if not isinstance(answer, dict):
        raise ValueError("not an offer")
    out: dict[str, int | None] = {}
    for kind in OFFERED:
        if kind not in answer:
            continue
        value = answer[kind]
        if value is None or (isinstance(value, int) and not isinstance(value, bool)):
            out[kind] = None if value is None else max(0, min(value, 10**9))
    return out


async def ask(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, peer: Peer) -> bool:
    """Ask a paired server what it has on offer, and keep it on the pairing. Whether it
    answered (one from before it could say leaves what was kept). The caller commits."""
    try:
        peer.offer = read(await metadata._ask(http, me, peer, PATH))
    except (PairingError, ValueError) as exc:
        log.info("What %s has on offer: %s", peer.name, exc)
        return False
    peer.offer_at = utcnow()
    return True
