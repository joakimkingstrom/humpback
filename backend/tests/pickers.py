"""What the DJs pick, asked for directly: a station's next tracks, a DJ's tracks after one that
started, and MOAR!'s. The queue's DJs (humpback.player.queue_djs) ask the same, as a queue
plays; test_queue_djs sees to that, and these see to what they pick."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.api.schemas import GuestDj, PlayerSettings, StationSpec
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import LibraryConnection, User
from humpback.player import guest_dj, moar, radio
from humpback.player.own_ears import OwnEars
from humpback.plex.server import AnyClient, client_for
from humpback.security.crypto import token_cipher


@dataclass
class _Asking:
    db: AsyncSession
    client: AnyClient
    conn: LibraryConnection
    user_id: int
    prefs: PlayerSettings

    @property
    def own(self) -> OwnEars:
        return OwnEars(self.db, get_settings().data_dir, self.conn.library_id, self.user_id)

    @property
    def bridge(self) -> tuple[int, int]:
        return self.prefs.bridge_min, self.prefs.bridge_max


@asynccontextmanager
async def _asking(who: httpx.AsyncClient, sid: int) -> AsyncIterator[_Asking]:
    """What the DJs pick with, for the person signed in on `who`, in library `sid`."""
    user_id = (await who.get("/api/auth/me")).json()["id"]
    settings = get_settings()
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        user = await db.get_one(User, user_id)
        conn = await db.scalar(
            select(LibraryConnection).where(
                LibraryConnection.library_id == sid, LibraryConnection.user_id == user_id
            )
        )
        assert conn is not None, f"No connection to library {sid}"
        prefs = PlayerSettings.model_validate((user.preferences or {}).get("player") or {})
        client = client_for(settings, http, conn, token_cipher(settings))
        yield _Asking(db, client, conn, user_id, prefs)
        await db.commit()


async def station(
    who: httpx.AsyncClient,
    sid: int,
    spec: dict[str, Any],
    history: Sequence[int] = (),
    count: int = 5,
    elapsed_s: int = 0,
) -> list[dict[str, Any]]:
    """A station's next tracks, going on from what it has played (the last, the one to go on
    from); a DJ's bridge among them."""
    async with _asking(who, sid) as a:
        songs = await radio.next_songs(
            a.db,
            a.client,
            a.conn,
            a.user_id,
            StationSpec.model_validate(spec),
            list(history),
            count,
            elapsed_s,
            bridge=a.bridge,
            own=a.own,
        )
    return [s.model_dump() for s in songs]


async def dj(
    who: httpx.AsyncClient,
    sid: int,
    name: GuestDj,
    after: int,
    next: int | None = None,
    avoid: Sequence[int] = (),
    spec: dict[str, Any] | None = None,
) -> guest_dj.DjAnswer:
    """A DJ's tracks to go right after `after` (one of yours that just started), on the way
    to `next`, leaving out what's in the queue (`avoid`). `spec`: the radio it plays along with."""
    async with _asking(who, sid) as a:
        rules = None
        if spec is not None:
            on = StationSpec.model_validate(spec)
            rules = await radio.rules_for_djs(a.db, a.conn, a.user_id, on)
        return await guest_dj.guest_songs(
            a.db,
            a.client,
            a.conn,
            a.user_id,
            name,
            after,
            next,
            avoid,
            bridge=a.bridge,
            own=a.own,
            rules=rules,
        )


async def moar_pick(
    who: httpx.AsyncClient, sid: int, playing: int, exclude: Sequence[int] = ()
) -> moar.Pick | None:
    """What MOAR! adds after `playing` (remembered), by the person's MOAR! settings, leaving
    out what's in the queue."""
    async with _asking(who, sid) as a:
        return await moar.pick(
            a.db,
            a.client,
            a.conn,
            a.user_id,
            playing,
            a.prefs.moar_mode,
            a.prefs.moar_pick,
            set(exclude),
            own=a.own,
        )
