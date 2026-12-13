"""The network's map: what kinds of music the network has much of, and which of them this
library has little of, with nobody saying what is in their library.

**The world** is one small file every server has (world/world-1.json, made by
scripts/make_world.py): a way to shrink CLAP's 512 numbers for a track to 64 numbers of 8
bits, and 1,024 **cells**, places in that space, each with a centre, a name (the narrow
genres found there), a spot on the map and a region. A server never lays out a map: it
works out which cell each of its tracks falls in, which takes a second.

**A record each.** Once a day a server that takes part makes a record: what share of its
albums falls in each cell. An album counts once however many tracks it has (each of its
tracks carries an equal part of it), so a box set doesn't weigh forty. About 3 KB, signed,
given to servers it meets. It says what kinds of music a library has much of, and nothing
of which albums. A library too small for its shape to say little isn't sent at all.

**The world's share of a cell** is the middle value across the servers with standing here
(humpback.federation.standing) and the paired servers its admin chose to take shapes from
(humpback.federation.friends_figures), not their sum: a few servers can't make a cell look full,
and one huge library doesn't drown the others. At most a thousand records are kept, which
gives the world's shares as well as a million would.

**Gaps** are cells where the world's share is well above this library's. Worked out here,
from records anyone may have; nothing about this library's gaps leaves the server.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import datetime as dt
import functools
import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import numpy as np
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library, sonic_file
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import MapRecord, OpenServer, Track, TrackAnalysis
from humpback.db.models.base import utcnow
from humpback.federation import keys, open_network, signing, standing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

SIGNS = b"humpback-map:"  # what a record's signature is over, before the record
ON_KEY = "map.on"
OWN_KEY = "map.own"
KIND = "clap"
EVERY = dt.timedelta(days=1)  # how often a server makes its record again
FRESH = dt.timedelta(days=30)  # a record older than this isn't used
KEPT = 1000  # other servers' records held, at most
FULL = 65535  # a record's shares add up to this
AT_LEAST_ALBUMS = 50  # a smaller library's shape isn't sent: it would say too much
AT_LEAST_SERVERS = 3  # fewer records than this make no world to compare with
WELL_ABOVE = 2.0  # a gap: the world's share is this many times the library's, or more
WORTH = 0.5  # ...and at least this much of an even cell's share
NEAR = 8  # a gap is near when one of its this-many nearest cells holds music here
SHOWN = 24
WORLD_FILE = Path(__file__).parent / "world" / "world-1.json"


# --- the world ----------------------------------------------------------------------------------


class World:
    """A world file, read: how to shrink a track's numbers, and the cells."""

    def __init__(self, body: str) -> None:
        told = json.loads(body)
        if told.get("format") != 1:
            raise ValueError("not a world file this can read")
        self.id = hashlib.sha256(body.strip().encode()).hexdigest()[:16]
        self.model = str(told["model"])
        dims, cells = int(told["dims"]), int(told["cells"])
        self.cells = cells

        def numbers(name: str, kind: str, *shape: int) -> Any:
            return np.frombuffer(base64.b64decode(told[name]), dtype=kind).reshape(shape)

        self.mean = numbers("mean", "<f2", -1).astype(np.float32)
        self.axes = numbers("axes", "<f2", dims, -1).astype(np.float32)
        self.low = numbers("low", "<f4", dims)
        self.high = numbers("high", "<f4", dims)
        self.centres = numbers("centres", "u1", cells, dims).astype(np.float32)
        self.where = numbers("where", "<u2", cells, 2) / 65535
        self.regions = numbers("regions", "u1", cells)
        self.names: list[str] = [str(name) for name in told["names"]]
        self.region_names: list[str] = [str(name) for name in told["region_names"]]
        if len(self.names) != cells or self.axes.shape[1] != len(self.mean):
            raise ValueError("a world file that doesn't add up")
        self._squares = (self.centres**2).sum(axis=1)

    def place(self, tracks: Any) -> Any:
        """Which cell each track falls in: rows of the model's numbers in, cell numbers out."""
        tracks = np.asarray(tracks, dtype=np.float32)
        tracks = tracks / np.maximum(np.linalg.norm(tracks, axis=1, keepdims=True), 1e-9)
        shrunk = (tracks - self.mean) @ self.axes.T
        small = np.clip(np.rint((shrunk - self.low) / (self.high - self.low) * 255), 0, 255)
        return (self._squares - 2 * small @ self.centres.T).argmin(axis=1)

    @functools.cached_property
    def neighbours(self) -> Any:
        """Each cell's nearest cells, itself left out."""
        between = (
            self._squares[:, None] + self._squares[None, :] - 2 * self.centres @ self.centres.T
        )
        np.fill_diagonal(between, np.inf)
        return np.argsort(between, axis=1)[:, :NEAR]


@functools.cache
def world() -> World:
    return World(WORLD_FILE.read_text())


# --- this server's own record -----------------------------------------------------------------


async def is_on(db: AsyncSession) -> bool:
    """Whether this server gives the shape of its library (yes, unless its admin said no)."""
    kept = await get_instance_value(db, ON_KEY)
    return not (isinstance(kept, dict) and kept.get("on") is False)


async def set_on(db: AsyncSession, on: bool) -> None:
    await put_instance_value(db, ON_KEY, {"on": bool(on)})


def _counted(data_dir: Path, albums: dict[str, int]) -> tuple[list[float], float, int] | None:
    """Each cell's weight in albums, how many albums that is, and how many tracks were
    placed. (In a thread: it reads the numbers from disk.)"""
    current = sonic_file._current(data_dir)
    if not current or KIND not in current.get("kinds", {}):
        return None
    try:
        ids, _, matrix = sonic_file._load(str(sonic_file._folder(data_dir)), current["name"], KIND)
    except OSError, ValueError:
        return None
    here = world()
    rows = [i for i, audio_id in enumerate(ids) if audio_id in albums]
    if not rows or matrix.shape[1] != len(here.mean):
        return None
    cells = np.empty(len(rows), dtype=np.int64)
    for start in range(0, len(rows), 20_000):
        block = rows[start : start + 20_000]
        cells[start : start + len(block)] = here.place(matrix[block])
    # An album's tracks share its one count; a track with no album (0) counts as one.
    of = np.array([albums[ids[i]] for i in rows], dtype=np.int64)
    _, which, sizes = np.unique(of, return_inverse=True, return_counts=True)
    weights = np.where(of == 0, 1.0, 1.0 / sizes[which])
    totals = np.bincount(cells, weights=weights, minlength=here.cells)
    return [float(v) for v in totals], float(weights.sum()), len(rows)


async def _library(db: AsyncSession) -> int | None:
    """The library whose shape is given: Humpback's own where it has been analysed,
    otherwise the one that has."""
    own = await own_library.find(db)
    counts = dict(
        (
            await db.execute(
                select(TrackAnalysis.library_id, func.count()).group_by(TrackAnalysis.library_id)
            )
        ).all()
    )
    if own is not None and counts.get(own.id):
        return own.id
    return max(counts, key=lambda library_id: counts[library_id]) if counts else None


def pack(shares: Any) -> bytes:
    """Shares as a record holds them: 16-bit numbers that add up to FULL, exactly."""
    shares = np.asarray(shares, dtype=np.float64)
    scaled = shares / shares.sum() * FULL
    whole = np.floor(scaled).astype(np.int64)
    # (What rounding down left over goes to the cells that lost most by it.)
    short = FULL - int(whole.sum())
    whole[np.argsort(-(scaled - whole), kind="stable")[:short]] += 1
    return bytes(whole.astype("<u2").tobytes())


async def make(
    db: AsyncSession, me: OurKey, data_dir: Path, now: dt.datetime | None = None
) -> dict[str, Any]:
    """Make this server's record, sign it and keep it. The caller commits."""
    now = now or utcnow()
    kept: dict[str, Any] = {"made": now.isoformat(), "from": me.id, "record": None}
    library_id = await _library(db)
    counted = None
    if library_id is not None:
        albums = {
            audio_id: int(album or 0)
            for audio_id, album in (
                await db.execute(
                    select(TrackAnalysis.audio_id, Track.album_item_key)
                    .join(
                        Track,
                        (Track.library_id == TrackAnalysis.library_id)
                        & (Track.item_key == TrackAnalysis.item_key),
                    )
                    .where(TrackAnalysis.library_id == library_id)
                )
            ).all()
        }
        counted = await asyncio.to_thread(_counted, data_dir, albums)
    if counted is not None:
        totals, albums_placed, tracks = counted
        kept |= {"albums": round(albums_placed), "tracks": tracks}
        if albums_placed >= AT_LEAST_ALBUMS:
            body = json.dumps(
                {
                    "from": me.id,
                    "made": now.isoformat(),
                    "world": world().id,
                    "albums": round(albums_placed),
                    "shares": base64.b64encode(pack(totals)).decode(),
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            kept |= {
                "record": body,
                "signature": signing.b64(me.private.sign(SIGNS + body.encode())),
            }
    await put_instance_value(db, keys.slot(OWN_KEY, me), kept)
    return kept


async def own(
    db: AsyncSession, me: OurKey, data_dir: Path, now: dt.datetime | None = None
) -> dict[str, Any]:
    """This server's record: the one kept, made again when it's a day old (or was made
    with another key, or for another world)."""
    now = now or utcnow()
    kept = await get_instance_value(db, keys.slot(OWN_KEY, me))
    if isinstance(kept, dict) and kept.get("from") == me.id:
        try:
            made = dt.datetime.fromisoformat(str(kept.get("made")))
            record = kept.get("record")
            same_world = record is None or json.loads(record).get("world") == world().id
            if now - made < EVERY and same_world:
                return kept
        except ValueError:
            pass
    return await make(db, me, data_dir, now)


async def to_give(db: AsyncSession, me: OurKey) -> dict[str, str] | None:
    """What a server that meets this one is given: its record as last made (the worker
    makes it, each round: `own`), unless its admin said no or there is none."""
    if not await is_on(db):
        return None
    kept = await get_instance_value(db, keys.slot(OWN_KEY, me))
    if not isinstance(kept, dict) or kept.get("from") != me.id:
        return None
    if not isinstance(kept.get("record"), str):
        return None
    return {"record": kept["record"], "signature": str(kept.get("signature"))}


# --- other servers' records -------------------------------------------------------------------


class _Record(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    signer: str = Field(alias="from", pattern=r"^[0-9a-f]{32}$")
    made: str = Field(max_length=40)
    world: str = Field(pattern=r"^[0-9a-f]{16}$")
    albums: int = Field(ge=AT_LEAST_ALBUMS, le=100_000_000)
    shares: str = Field(max_length=200_000)


def read(body: str) -> tuple[_Record, Any, dt.datetime] | None:
    """A record's text, read strictly: None when it isn't one. Any world's record reads;
    only this world's are used."""
    try:
        record = _Record.model_validate_json(body)
        made = dt.datetime.fromisoformat(record.made)
        raw = base64.b64decode(record.shares, validate=True)
    except ValidationError, ValueError, binascii.Error:
        return None
    if made.tzinfo is None or len(raw) % 2 or not 16 <= len(raw) // 2 <= 65536:
        return None
    shares = np.frombuffer(raw, dtype="<u2")
    if int(shares.sum()) != FULL:
        return None
    return record, shares, made


async def take(db: AsyncSession, server: OpenServer, given: Any) -> bool:
    """Keep the record a server gave of itself at a meeting, when it's signed with its key
    and reads as one. The caller commits."""
    if not isinstance(given, dict):
        return False
    body, signature = given.get("record"), given.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > 250_000:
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
    row = await db.get(MapRecord, server.key_id)
    if row is None:
        held = await db.scalar(select(func.count()).select_from(MapRecord)) or 0
        if held >= KEPT:
            # Room is made by letting go of the stalest record; if none is stale, this one
            # isn't kept. (A thousand tell the world's shares as well as all would.)
            stale = await db.scalar(
                select(MapRecord).where(MapRecord.made_at < now - FRESH).order_by(MapRecord.made_at)
            )
            if stale is None:
                return False
            await db.delete(stale)
        db.add(
            MapRecord(
                key_id=server.key_id, body=body, signature=signature, made_at=made,
                received_at=now,
            )
        )  # fmt: skip
    elif made > row.made_at:
        row.body, row.signature, row.made_at, row.received_at = body, signature, made, now
    return True


# --- gaps ---------------------------------------------------------------------------------------


def gaps(mine: Any, others: list[Any]) -> list[dict[str, Any]]:
    """The cells the world has well more of than this library, the widest gap first. `mine`
    and each of `others` are a library's shares (adding up to 1)."""
    here = world()
    if len(others) < AT_LEAST_SERVERS:
        return []
    middle = np.median(np.stack(others), axis=0)
    mine = np.asarray(mine, dtype=np.float64)
    even = 1.0 / here.cells
    is_gap = (middle >= WELL_ABOVE * mine) & (middle >= WORTH * even)
    have = mine >= even
    out = []
    for cell in sorted(np.flatnonzero(is_gap), key=lambda c: (-(middle[c] - mine[c]), c))[:SHOWN]:
        region = int(here.regions[cell])
        out.append(
            {
                "cell": int(cell),
                "name": here.names[cell],
                "region": here.region_names[region],
                "x": round(float(here.where[cell][0]), 4),
                "y": round(float(here.where[cell][1]), 4),
                "world": round(float(middle[cell]) * 100, 3),
                "mine": round(float(mine[cell]) * 100, 3),
                "near": bool(have[here.neighbours[cell]].any()),
            }
        )
    return out


async def overview(db: AsyncSession, me: OurKey, data_dir: Path) -> dict[str, Any]:
    """The map as this server sees it: its own shape against the servers with standing and
    the paired servers it takes shapes from."""
    from humpback.federation import friends_figures  # (built on this)

    now = utcnow()
    here = world()
    kept = await own(db, me, data_dir, now)
    mine = None
    if isinstance(kept.get("record"), str) and (found := read(kept["record"])) is not None:
        mine = found[1] / FULL
    paired = [
        (key_id, shape)
        for key_id, shape in await friends_figures.records(db, now, "map")
        if shape[0].world == here.id and len(shape[1]) == here.cells
    ]
    asked = {key_id for key_id, _ in paired}
    asked |= await open_network.also_met(db, asked)
    servers = list(await db.scalars(select(OpenServer)))
    trusted = {s.key_id for s in servers if standing.has_standing(s, now)}
    others, waiting = [shape[1] / FULL for _, shape in paired], 0
    for row in await db.scalars(
        select(MapRecord).where(MapRecord.made_at >= now - FRESH).order_by(MapRecord.key_id)
    ):
        if row.key_id in asked:
            continue
        found = read(row.body)
        if found is None or found[0].world != here.id or len(found[1]) != here.cells:
            continue
        if row.key_id in trusted:
            others.append(found[1] / FULL)
        else:
            waiting += 1
    return {
        "shared": await is_on(db),
        "world": here.id,
        "cells": here.cells,
        "tracks": int(kept.get("tracks") or 0),
        "albums": int(kept.get("albums") or 0),
        "enough_here": mine is not None,
        "servers": len(others),
        "paired": len(paired),
        "waiting": waiting,
        "needed": AT_LEAST_SERVERS,
        "gaps": gaps(mine, others) if mine is not None else [],
    }
