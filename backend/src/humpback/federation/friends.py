"""What paired servers give each other besides their libraries and metadata, a kind at a
time (KINDS). For each pairing and each kind: whether this server takes it from that one
(off until an admin turns it on), whether it gives it to that one (on until an admin turns
it off), what that server says it has, and how what it gave has checked out here.

The kinds: the sound analysis (humpback.federation.friends_analysis), and what no source
can be asked about: similar artists, styles, moods and popularity
(humpback.federation.friends_words).

What a paired server gave is kept under `giver(peer_id)`, where the open network's is
kept under the giving server's key: so it outlasts the paired server changing its key,
and can't be mistaken for anything a server of the open network gave. It's taken out
when taking is turned off, when too much of it turned out wrong, and when the pairing
ends (`forget_all`).
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import NetworkAnalysis, PeerExchange
from humpback.federation import metadata

ANALYSIS = "analysis"
SAID = "said"  # similar artists, styles, moods and popularity
KINDS = (ANALYSIS, SAID)
GIVER = "peer:"
STOP_AT = metadata.STOP_AT  # mismatches before a server can be stopped...
STOP_SHARE = metadata.STOP_SHARE  # ...when they're more than this share of what was checked
MOST_EVIDENCE = metadata.MOST_EVIDENCE


def giver(peer_id: int) -> str:
    """What a paired server's gifts are kept under."""
    return f"{GIVER}{peer_id}"


def peer_of(given_by: str) -> int | None:
    """The paired server whose gift was kept under `given_by` (None: a server of the open
    network's)."""
    if not given_by.startswith(GIVER):
        return None
    try:
        return int(given_by[len(GIVER) :])
    except ValueError:
        return None


async def state(db: AsyncSession, peer_id: int, kind: str) -> PeerExchange:
    row = await db.get(PeerExchange, (peer_id, kind))
    if row is None:
        row = PeerExchange(
            peer_id=peer_id, kind=kind, take=False, give=True, said={}, asked={}, evidence=[]
        )
        db.add(row)
        await db.flush()
    return row


async def gives(db: AsyncSession, peer_id: int, kind: str) -> bool:
    """Whether this server gives a kind to a paired server: yes, unless an admin said no."""
    row = await db.get(PeerExchange, (peer_id, kind))
    return row is None or row.give


async def taking(db: AsyncSession, kind: str) -> list[int]:
    """The paired servers more of a kind is taken from: turned on, and not stopped."""
    return list(
        await db.scalars(
            select(PeerExchange.peer_id).where(
                PeerExchange.kind == kind,
                PeerExchange.take.is_(True),
                PeerExchange.stopped_at.is_(None),
            )
        )
    )


async def trusted(db: AsyncSession, kind: str, given_by: set[str]) -> set[str]:
    """Of those gifts were kept under, the paired servers a kind is taken from now."""
    wanted = {peer for one in given_by if (peer := peer_of(one)) is not None}
    if not wanted:
        return set()
    return {
        giver(peer_id)
        for peer_id in await db.scalars(
            select(PeerExchange.peer_id).where(
                PeerExchange.kind == kind,
                PeerExchange.peer_id.in_(wanted),
                PeerExchange.take.is_(True),
                PeerExchange.stopped_at.is_(None),
            )
        )
    }


async def forget(db: AsyncSession, data_dir: Path, peer_id: int, kind: str) -> int:
    """Take out what a paired server gave of a kind. Returns how much went."""
    if kind == ANALYSIS:
        from humpback.federation import open_analysis

        return await open_analysis.forget(db, data_dir, giver(peer_id))
    if kind == SAID:
        from humpback.federation import friends_words

        return await friends_words.forget(db, peer_id)
    return 0


async def forget_all(db: AsyncSession, data_dir: Path, peer_id: int) -> None:
    """The pairing has ended: everything the server gave goes. (Its rows here go with the
    pairing.) The caller commits."""
    for kind in KINDS:
        await forget(db, data_dir, peer_id, kind)


async def set_switches(
    db: AsyncSession,
    data_dir: Path,
    peer_id: int,
    kind: str,
    *,
    take: bool | None = None,
    give: bool | None = None,
) -> PeerExchange:
    """Take a kind from a paired server (a fresh start, also after it was stopped) or not
    (what it gave is taken out), and give it to that server or not. The caller commits."""
    row = await state(db, peer_id, kind)
    if take and (not row.take or row.stopped_at is not None):
        row.take, row.stopped_at, row.problem = True, None, None
        row.checked = row.mismatches = 0
        row.asked = {}
    elif take is False:
        row.take = False
        row.taken, row.taken_at = 0, None
        row.summary = row.summary_version = None
        row.said, row.asked = {}, {}
        await forget(db, data_dir, peer_id, kind)
    if give is not None:
        row.give = give
    return row


def found_wrong(row: PeerExchange, evidence: dict[str, Any], now: dt.datetime) -> bool:
    """Something a paired server gave turned out wrong (the caller has counted it as
    checked): a mismatch against it, kept as evidence, and nothing more taken from it when
    that's too many. Returns whether it was stopped: the caller then takes out what it
    gave (`forget`)."""
    row.mismatches += 1
    row.evidence = [{**evidence, "at": now.isoformat()}, *(row.evidence or [])][:MOST_EVIDENCE]
    if row.stopped_at is not None:
        return False
    if row.mismatches >= STOP_AT and row.mismatches > row.checked * STOP_SHARE:
        row.stopped_at = now
        row.problem = (
            f"{row.mismatches} of the {row.checked} tracks checked weren't what it said they "
            "sound like. What it gave is taken out, and nothing more is taken from it."
        )
        row.summary = row.summary_version = None
        row.asked = {}
        return True
    return False


async def held(db: AsyncSession, peer_id: int, kind: str) -> int:
    """How much of what a paired server gave of a kind is in use here now."""
    if kind == ANALYSIS:
        return int(
            await db.scalar(
                select(func.count())
                .select_from(NetworkAnalysis)
                .where(NetworkAnalysis.key_id == giver(peer_id))
            )
            or 0
        )
    if kind == SAID:
        from humpback.federation import friends_words

        return await friends_words.filled(db, peer_id)
    return 0


async def overview(db: AsyncSession, peer_id: int) -> list[dict[str, Any]]:
    """Each kind with a paired server: the switches, what it says it has, what of it is in
    use here, and how it has checked out."""
    rows = {
        row.kind: row
        for row in await db.scalars(select(PeerExchange).where(PeerExchange.peer_id == peer_id))
    }
    out = []
    for kind in KINDS:
        row = rows.get(kind)
        said = (row.said or {}) if row is not None else {}
        out.append(
            {
                "kind": kind,
                "take": bool(row is not None and row.take),
                "give": row is None or row.give,
                "offered": int(said.get("count") or 0),
                "held": await held(db, peer_id, kind),
                "taken_at": row.taken_at if row is not None else None,
                "checked": row.checked if row is not None else 0,
                "mismatches": row.mismatches if row is not None else 0,
                "stopped_at": row.stopped_at if row is not None else None,
                "problem": row.problem if row is not None else None,
            }
        )
    return out
