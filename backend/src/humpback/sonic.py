"""Sonic neighbours: for each artist on a server, the artists Plex's sonic analysis says sound
like them (Plex Pass), asked once a week (one request an artist, a few at a time) and kept,
for Play's Islands and Hubs (with Plex's similar-artist lists, which the syncs keep)."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.config import Settings
from plekstender.db.models import Artist, SonicNeighbour, SonicScan, UserServer
from plekstender.plex.server import client_for
from plekstender.plex.tv import PlexError

log = logging.getLogger(__name__)

EVERY = dt.timedelta(days=7)
AT_ONCE = 4
NEIGHBOURS = 40
# With no sonic analysis Plex has nothing for any artist: after this many in a row with
# nothing, the scan stops (rather than asking about every artist, every week).
GIVE_UP_AFTER = 10


async def _connection(db: AsyncSession, server_id: int) -> UserServer | None:
    """Whose connection to ask with: the owner's (who sees everything), else anyone's."""
    found = list(await db.scalars(select(UserServer).where(UserServer.server_id == server_id)))
    found = [us for us in found if us.music_section_keys]
    found.sort(key=lambda us: not us.is_owner)
    return found[0] if found else None


async def due(db: AsyncSession, now: dt.datetime) -> list[int]:
    """The servers whose artists haven't been asked about for a week (or ever)."""
    servers = {
        us.server_id
        for us in await db.scalars(select(UserServer))
        if us.music_section_keys and us.connection_kind != "own"  # (Plex's: nothing to ask)
    }
    scanned = {
        s.server_id: s.scanned_at
        for s in await db.scalars(select(SonicScan).where(SonicScan.server_id.in_(servers)))
    }
    return sorted(k for k in servers if k not in scanned or now - scanned[k] >= EVERY)


async def scan(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, server_id: int
) -> int:
    """Ask Plex for each artist's sonic neighbours on one server, and keep them. Returns how
    many links were found."""
    us = await _connection(db, server_id)
    if us is None:
        return 0
    client = client_for(settings, http, us)
    keys = list(
        await db.scalars(
            select(Artist.rating_key).where(
                Artist.server_id == server_id, Artist.section_key.in_(us.music_section_keys)
            )
        )
    )
    known = set(keys)
    found: dict[int, list[int]] = {}
    sem = asyncio.Semaphore(AT_ONCE)

    async def ask(key: int) -> None:
        async with sem:
            try:
                items = await client.nearest(key, limit=NEIGHBOURS)
            except PlexError, httpx.HTTPError:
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
        log.info("server %s: no sonic neighbours (no sonic analysis?)", server_id)
    else:
        await asyncio.gather(*(ask(k) for k in keys[GIVE_UP_AFTER:]))
    rows = [
        {"server_id": server_id, "artist_rating_key": a, "neighbour_rating_key": b}
        for a, near in found.items()
        for b in dict.fromkeys(near)
    ]
    await db.execute(delete(SonicNeighbour).where(SonicNeighbour.server_id == server_id))
    for i in range(0, len(rows), 5000):
        await db.execute(insert(SonicNeighbour).values(rows[i : i + 5000]))
    now = dt.datetime.now(dt.UTC)
    await db.execute(
        insert(SonicScan)
        .values(server_id=server_id, scanned_at=now, artists=len(found), links=len(rows))
        .on_conflict_do_update(
            index_elements=[SonicScan.server_id],
            set_={"scanned_at": now, "artists": len(found), "links": len(rows)},
        )
    )
    await db.commit()
    return len(rows)
