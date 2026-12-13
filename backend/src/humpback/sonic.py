"""Sonic neighbours: for each artist on a server, the artists Plex's sonic analysis says sound
like them (Plex Pass), asked once after a Plex server's first sync (one request an artist, a
few at a time) and kept,
for Play's Islands and Hubs (with Plex's similar-artist lists, which the syncs keep)."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.models import Artist, LibraryConnection, SonicNeighbour, SonicScan
from humpback.errors import LibraryError
from humpback.plex.server import client_for, plex_only

log = logging.getLogger(__name__)

AT_ONCE = 4
NEIGHBOURS = 40
# With no sonic analysis Plex has nothing for any artist: after this many in a row with
# nothing, the scan stops (rather than asking about every artist, every week).
GIVE_UP_AFTER = 10


async def _connection(db: AsyncSession, library_id: int) -> LibraryConnection | None:
    """Whose connection to ask with: the owner's (who sees everything), else anyone's."""
    found = list(
        await db.scalars(
            select(LibraryConnection).where(LibraryConnection.library_id == library_id)
        )
    )
    found = [conn for conn in found if conn.music_section_keys]
    found.sort(key=lambda conn: not conn.is_owner)
    return found[0] if found else None


async def scan(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, library_id: int
) -> int:
    """Ask Plex for each artist's sonic neighbours on one server, and keep them. Returns how
    many links were found."""
    conn = await _connection(db, library_id)
    if conn is None:
        return 0
    client = client_for(settings, http, conn)
    keys = list(
        await db.scalars(
            select(Artist.item_key).where(
                Artist.library_id == library_id, Artist.section_key.in_(conn.music_section_keys)
            )
        )
    )
    known = set(keys)
    found: dict[int, list[int]] = {}
    sem = asyncio.Semaphore(AT_ONCE)

    async def ask(key: int) -> None:
        async with sem:
            try:
                items = await plex_only(client).nearest(key, limit=NEIGHBOURS)
            except LibraryError, httpx.HTTPError:
                items = []
        near: list[int] = []
        for item in items:
            try:
                other = int(item["ratingKey"])
            except KeyError, TypeError, ValueError:
                continue
            if item.get("type") == "artist" and other != key and other in known:
                near.append(other)
        found[key] = near

    # A first few: none with anything means the server has no sonic analysis.
    await asyncio.gather(*(ask(k) for k in keys[:GIVE_UP_AFTER]))
    if keys and not any(found.values()):
        log.info("server %s: no sonic neighbours (no sonic analysis?)", library_id)
    else:
        await asyncio.gather(*(ask(k) for k in keys[GIVE_UP_AFTER:]))
    rows = [
        {"library_id": library_id, "artist_item_key": a, "neighbour_item_key": b}
        for a, near in found.items()
        for b in dict.fromkeys(near)
    ]
    await db.execute(delete(SonicNeighbour).where(SonicNeighbour.library_id == library_id))
    for i in range(0, len(rows), 5000):
        await db.execute(insert(SonicNeighbour).values(rows[i : i + 5000]))
    now = dt.datetime.now(dt.UTC)
    await db.execute(
        insert(SonicScan)
        .values(library_id=library_id, scanned_at=now, artists=len(found), links=len(rows))
        .on_conflict_do_update(
            index_elements=[SonicScan.library_id],
            set_={"scanned_at": now, "artists": len(found), "links": len(rows)},
        )
    )
    await db.commit()
    return len(rows)
