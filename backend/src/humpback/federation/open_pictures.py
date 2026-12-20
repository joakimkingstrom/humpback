"""Which of fanart.tv's pictures people chose for artists, over the open network: counted
for what's popular, never agreed on (a picture isn't a fact).

- **Giving** (`give`, unless an admin turns it off): one bucket at a time (the first byte
  of the SHA-256 of `pictures/<mbid>`), what this server's people chose: fanart.tv's ids,
  with the part of a header picture that showed. Only choices made here: uploads and
  pictures from the image search stay here, and nothing counted from others is given on.
- **Taking** (`take`, after meeting a server with standing here, unless turned off): one
  bucket a week of a server, kept for the artists this library has (`open_pictures`).
- **Counting** is humpback.federation.friends_pictures.recount, with paired servers'
  choices: each server once. The worst a count can do is bring forward one of fanart.tv's
  own pictures, which fanart.tv looks after.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import random
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import OpenPicture, OpenServer, Peer
from humpback.db.models.base import utcnow
from humpback.federation import friends_pictures, open_network, signing, standing
from humpback.federation.keys import OurKey

log = logging.getLogger(__name__)

PATH = "/federation/open/pictures"
SETTINGS_KEY = "open_pictures"
PAGE = 1000  # artists in an answer
MOST_AN_ARTIST = 50  # servers whose choices for one artist are kept
AGAIN_DAYS = 7  # before a bucket is asked of the same server again
READ_AT_MOST = 2_000_000


class NotGiven(Exception):
    """This server doesn't give what its people chose."""


# --- the switches ---------------------------------------------------------------------------


async def switches(db: AsyncSession) -> dict[str, bool]:
    kept = await get_instance_value(db, SETTINGS_KEY)
    kept = kept if isinstance(kept, dict) else {}
    return {"give": kept.get("give") is not False, "take": kept.get("take") is not False}


async def set_switches(db: AsyncSession, give: bool | None, take: bool | None) -> dict[str, bool]:
    now = await switches(db)
    if give is not None:
        now["give"] = give
    if take is not None:
        now["take"] = take
    await put_instance_value(db, SETTINGS_KEY, now)
    return now


# --- giving -----------------------------------------------------------------------------------


class _Asks(BaseModel):
    model_config = ConfigDict(extra="ignore")
    bucket: int = Field(ge=0, le=255)


async def give(
    db: AsyncSession,
    settings: Settings,
    me: OurKey,
    *,
    method: str,
    path: str,
    query: str,
    body: bytes,
    headers: dict[str, str],
    now: float | None = None,
) -> dict[str, Any]:
    """A server of the open network asks for a bucket of what this one's people chose.
    BadSignature, Busy, Stopped, NotGiven, or ValueError (not a bucket). The caller commits."""
    signer, said = await open_network.asker(
        db, me, method=method, path=path, query=query, body=body, headers=headers
    )
    try:
        asks = _Asks.model_validate(said)
    except ValidationError as exc:
        raise ValueError("not a bucket") from exc
    row = await db.get(OpenServer, signer)
    if row is not None and row.stopped_at is not None:
        raise standing.Stopped
    own = await own_library.find(db)
    if own is None or not (await switches(db))["give"]:
        raise NotGiven
    room, until = await open_network.left_for(db, row)
    if not room:
        raise open_network.Busy(until)
    at = now if now is not None else utcnow().timestamp()
    places = open_network.places
    if not places.follow(signer, 1, at, "pictures") and not places.take(
        signer, row is not None and row.neighbour, at
    ):
        raise open_network.Busy(places.again_in(at))
    ours = await friends_pictures.mine(db, settings, own)
    items = [
        [key, ours[key]] for key in sorted(ours) if friends_pictures.bucket(key) == asks.bucket
    ][:PAGE]
    out = {"items": items}
    await open_network.spend(db, len(json.dumps(out)))
    return out


# --- taking -----------------------------------------------------------------------------------


class _Given(BaseModel):
    model_config = ConfigDict(extra="ignore")
    items: list[tuple[str, Any]] = Field(max_length=PAGE)


async def take(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    me: OurKey,
    server: OpenServer,
    rng: random.Random,
) -> int:
    """After meeting a neighbour with standing here: ask it for one bucket of what its
    people chose, and keep it for the artists this library has. Returns how many artists'
    choices were kept. The caller commits; counting is hourly (friends_pictures.recount)."""
    now = utcnow()
    if server.stopped_at is not None or not standing.has_standing(server, now):
        return 0
    if not (await switches(db))["take"]:
        return 0
    if await db.scalar(select(Peer.id).where(Peer.key_id == server.key_id)) is not None:
        return 0  # (a paired server: counted as one, by the pairing)
    own = await own_library.find(db)
    if own is None:
        return 0
    want = await friends_pictures.wanted(db, own)
    if not want:
        return 0
    asked: dict[str, Any] = dict(server.asked or {})
    again = now - dt.timedelta(days=AGAIN_DAYS)

    def due(b: int) -> bool:
        had = asked.get(f"p{b}")
        try:
            return had is None or dt.datetime.fromisoformat(str(had)) < again
        except ValueError:
            return True

    counts: dict[int, int] = {}
    for key in want:
        counts[friends_pictures.bucket(key)] = counts.get(friends_pictures.bucket(key), 0) + 1
    open_ = [b for b in counts if due(b)]
    if not open_:
        return 0
    which = max(open_, key=lambda b: (counts[b], rng.random()))
    us = await open_network.us(db, settings, me)
    body = json.dumps({**us, "bucket": which}).encode()
    headers = signing.sign(me.private, me.id, method="POST", path=PATH, body=body, to=server.key_id)
    try:
        got = await http.post(
            f"{server.address}{PATH}",
            content=body,
            headers={**headers, "content-type": "application/json"},
        )
    except httpx.HTTPError:
        return 0
    if got.status_code in (429, 503):
        return 0  # (busy: asked again at a later meeting)
    asked[f"p{which}"] = now.isoformat()
    server.asked = asked
    if got.status_code != 200 or len(got.content) > READ_AT_MOST:
        return 0
    try:
        given = _Given.model_validate_json(got.content)
    except ValidationError:
        return 0
    kept = 0
    seen: set[str] = set()
    for key, value in given.items:
        found = friends_pictures.KEY.match(key)
        if key not in want or found is None or found[1] in seen:
            continue
        if friends_pictures.bucket(key) != which:
            continue
        mbid = found[1]
        seen.add(mbid)
        choice = friends_pictures.read(value)
        if choice is None:
            continue
        had = await db.get(OpenPicture, (mbid, server.key_id))
        if had is not None:
            had.value, had.got_at = choice, now
        else:
            others = await db.scalar(
                select(func.count()).select_from(OpenPicture).where(OpenPicture.mbid == mbid)
            )
            if (others or 0) >= MOST_AN_ARTIST:
                continue
            db.add(OpenPicture(mbid=mbid, server=server.key_id, value=choice, got_at=now))
        kept += 1
    # What it no longer says in this bucket goes.
    for row in await db.scalars(select(OpenPicture).where(OpenPicture.server == server.key_id)):
        if friends_pictures.bucket(f"pictures/{row.mbid}") == which and row.mbid not in seen:
            await db.delete(row)
    await db.flush()
    return kept


# --- counted, and for the card ----------------------------------------------------------------


async def choices(db: AsyncSession) -> list[tuple[str, dict[str, Any]]]:
    """The choices of servers of the open network that are counted: while taking is on and
    this server takes part, of servers not stopped."""
    if not (await switches(db))["take"] or not await open_network.is_on(db):
        return []
    rows = await db.execute(
        select(OpenPicture.mbid, OpenPicture.value)
        .join(OpenServer, OpenServer.key_id == OpenPicture.server)
        .where(OpenServer.stopped_at.is_(None))
    )
    return [(str(mbid), value) for mbid, value in rows if isinstance(value, dict)]


async def overview(db: AsyncSession, settings: Settings) -> dict[str, Any]:
    own = await own_library.find(db)
    return {
        **await switches(db),
        "given": len(await friends_pictures.mine(db, settings, own)) if own is not None else 0,
        "artists": int(await db.scalar(select(func.count(func.distinct(OpenPicture.mbid)))) or 0),
        "servers": int(await db.scalar(select(func.count(func.distinct(OpenPicture.server)))) or 0),
    }
