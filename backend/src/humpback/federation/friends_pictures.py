"""Which of fanart.tv's pictures paired servers' people chose for artists: the header
picture (with the part of it that showed) and the logo (humpback.artist_art), and the logo a
round picture was made from, with its recipe (humpback.round_art). A picture
isn't a fact, so nothing is agreed or checked: the choices are **counted**, and the most
chosen are the popular ones, which the editor offers first and which an artist nobody here
chose for gets (as the library's setting says: humpback.own_library.picture_pick).

- **Giving** (to each paired server, until an admin turns it off for that one): a summary
  of the artists this server has a choice for, and, asked for some, a pack of them, as one
  text it signs (`SIGNS`). Only choices made here, and only fanart.tv's pictures, by id:
  uploads and pictures from the image search stay on the server they were chosen on.
- **Taking** (off until an admin turns it on for a paired server): every hour, for the
  artists this library has, kept as that server's choice (`friend_pictures`).
- **Counting** (`recount`): each server's choice counts once for its picture, and a header
  picture shows the middle of the parts the servers that chose it showed, and a round
  picture the recipe most of them made (`artist_picture_counts`). Artists whose counts
  changed have theirs picked again.
- **Taken out** when taking is turned off or the pairing ends (`forget`), and counted
  again without it.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import statistics
from collections import Counter, defaultdict
from typing import Annotated, Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import artist_art, own_library, round_art
from humpback.config import Settings
from humpback.db.models import Artist, ArtistPictureCount, FriendPicture, Library, Peer
from humpback.db.models.base import utcnow
from humpback.federation import friends, metadata
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError

log = logging.getLogger(__name__)

KIND = "pictures"
SIGNS = b"humpback-pictures:"  # what a pack's signature is over, before the pack
SUMMARY_PATH = "/federation/pictures/summary"
PACK_PATH = "/federation/pictures"
KEY = re.compile(r"^pictures/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")
PAGE = 1000  # keys to a pack
PAGES = 20  # packs asked of one paired server an hour
AGAIN_DAYS = 7  # before what a summary may hold is asked for again


class NotGiven(Exception):
    """This server gives that one nothing of this (an admin turned it off)."""


def bucket(key: str) -> int:
    return hashlib.sha256(key.encode()).digest()[0]


def _key(mbid: str) -> str:
    return f"{KIND}/{mbid}"


async def _artists(db: AsyncSession, own: Library) -> set[str]:
    return {
        str(m)
        for m in await db.scalars(
            select(Artist.mbid).where(Artist.library_id == own.id, Artist.mbid.is_not(None))
        )
    }


# --- what this server has, and wants ----------------------------------------------------------


async def mine(db: AsyncSession, settings: Settings, own: Library) -> dict[str, Any]:
    """This server's own choices, by key, for its library's artists."""
    theirs = await _artists(db, own)
    ours: dict[str, dict[str, Any]] = {}
    for mbid, choice in artist_art.own_choices(settings).items():
        ours.setdefault(mbid, {}).update(choice)
    for mbid, made in (await round_art.own_choices(db, own.id)).items():
        ours.setdefault(mbid, {})[round_art.KIND] = made
    return {_key(mbid): v for mbid, v in ours.items() if mbid in theirs}


async def wanted(db: AsyncSession, own: Library) -> set[str]:
    """Every artist of the library: what others chose is offered in the editor even where
    someone here has chosen."""
    return {_key(mbid) for mbid in await _artists(db, own)}


# --- giving -----------------------------------------------------------------------------------


async def _given(db: AsyncSession, settings: Settings, asker: Peer) -> dict[str, Any]:
    if not await friends.gives(db, asker.id, KIND):
        return {}
    own = await own_library.find(db)
    return await mine(db, settings, own) if own is not None else {}


async def summary(
    db: AsyncSession, settings: Settings, asker: Peer, known: str | None
) -> dict[str, Any]:
    """This server's summary for a paired server: the artists it has a choice for (`known`:
    the version the asker has already, when nothing has changed since). Empty when giving to
    that server is off."""
    return friends.keys_summary(await _given(db, settings, asker), known)


class _Keys(BaseModel):
    model_config = ConfigDict(extra="ignore")
    keys: list[Annotated[str, StringConstraints(max_length=60)]] = Field(max_length=PAGE)


async def pack(
    db: AsyncSession, settings: Settings, me: OurKey, asker: Peer, body: bytes
) -> dict[str, Any]:
    """A signed pack of this server's choices for the artists a paired server asked about
    (those it has). ValueError: not such a request; NotGiven: giving to that server is off."""
    try:
        asked = _Keys.model_validate_json(body)
    except ValidationError as exc:
        raise ValueError("not a list of keys") from exc
    if not await friends.gives(db, asker.id, KIND):
        raise NotGiven
    items = await _given(db, settings, asker)
    given = [[key, items[key]] for key in dict.fromkeys(asked.keys) if key in items]
    return friends.signed_pack(me, SIGNS, given)


# --- taking -----------------------------------------------------------------------------------


class _PackIn(friends.PackIn):
    items: list[tuple[str, Any]] = Field(max_length=PAGE)


def _fraction(value: Any, low: float = 0.0, high: float = 1.0) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if low <= value <= high else None


def read(value: Any) -> dict[str, Any] | None:
    """A paired server's choice for an artist, read strictly: fanart.tv's ids, and for the
    header picture the part that showed (spot 0 to 1 or null, zoom 1 to 8, across 0 to 1). None when
    there's nothing usable in it."""
    if not isinstance(value, dict):
        return None
    out: dict[str, Any] = {}
    for kind in artist_art.FANART:
        one = value.get(kind)
        if not isinstance(one, dict):
            continue
        pid = one.get("id")
        if not isinstance(pid, str) or not artist_art.PICTURE_ID.fullmatch(pid):
            continue
        out[kind] = {"id": pid}
        view = one.get("view")
        if kind == "background" and isinstance(view, dict):
            spot = None if view.get("spot") is None else _fraction(view.get("spot"))
            zoom = _fraction(view.get("zoom", 1.0), 1.0, 8.0)
            across = _fraction(view.get("across", 0.5))
            if zoom is not None and across is not None and (spot is not None or zoom > 1):
                out[kind]["view"] = {"spot": spot, "zoom": zoom, "across": across}
    made = round_art.recipe(value.get(round_art.KIND))
    if made is not None:
        out[round_art.KIND] = made
    return out or None


async def _keep(db: AsyncSession, peer_id: int, asked: list[str], given: _PackIn) -> int:
    """Keep what a pack says of the artists asked about, as the paired server's choices;
    what it no longer says of them goes. How many artists it said something for."""
    now = utcnow()
    wanted_here = set(asked)
    rows: dict[str, Any] = {}
    for key, value in given.items:
        found = KEY.match(key)
        if key not in wanted_here or found is None or found[1] in rows:
            continue
        if (choice := read(value)) is not None:
            rows[found[1]] = choice
    gone = [m[1] for key in asked if (m := KEY.match(key)) and m[1] not in rows]
    for start in range(0, len(gone), 5000):
        await db.execute(
            delete(FriendPicture).where(
                FriendPicture.peer_id == peer_id, FriendPicture.mbid.in_(gone[start : start + 5000])
            )
        )
    if rows:
        stmt = insert(FriendPicture).values(
            [{"peer_id": peer_id, "mbid": m, "value": v, "got_at": now} for m, v in rows.items()]
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["peer_id", "mbid"],
                set_={"value": stmt.excluded.value, "got_at": stmt.excluded.got_at},
            )
        )
    return len(rows)


async def take(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, peer: Peer) -> int:
    """Ask a paired server which pictures its people chose for the artists this library has,
    those its summary may hold. Returns how many artists it said something for. A problem
    is kept on the pairing's state. Commits; counting is the caller's (`recount`)."""
    row = await friends.state(db, peer.id, KIND)
    own = await own_library.find(db)
    if not row.take or row.stopped_at is not None or own is None:
        return 0
    peer_id, name = peer.id, peer.name
    kept = 0
    try:
        changed = await friends.fetch_summary(http, me, peer, row, SUMMARY_PATH)
        bits, hashes = row.summary, row.summary_hashes
        if changed:
            # (What the new summary says it no longer has goes.)
            held = list(
                await db.scalars(select(FriendPicture.mbid).where(FriendPicture.peer_id == peer_id))
            )
            gone = [m for m in held if not bits or not metadata.may_hold(bits, hashes, _key(m))]
            for start in range(0, len(gone), 5000):
                await db.execute(
                    delete(FriendPicture).where(
                        FriendPicture.peer_id == peer_id,
                        FriendPicture.mbid.in_(gone[start : start + 5000]),
                    )
                )
        if not bits:
            row.problem = None
            row.to_ask, row.looked_at = 0, utcnow()
            await db.commit()
            return 0
        now = utcnow()
        again = now - dt.timedelta(days=AGAIN_DAYS)
        asked: dict[str, Any] = {} if changed else dict(row.asked or {})
        maybe = sorted(
            (bucket(key), key)
            for key in await wanted(db, own)
            if metadata.may_hold(bits, hashes, key)
        )
        maybe = [(b, key) for b, key in maybe if friends.due(asked, f"p{b}", again)]
        sent = 0
        for start in range(0, min(len(maybe), PAGES * PAGE), PAGE):
            part = [key for _, key in maybe[start : start + PAGE]]
            answer = await metadata._ask(
                http, me, peer, PACK_PATH, body=json.dumps({"keys": part}).encode()
            )
            given = friends.read_pack(peer, answer, SIGNS, _PackIn)
            kept += await _keep(db, peer_id, part, given)
            sent = start + len(part)
            await db.commit()
        left = {b for b, _ in maybe[sent:]}
        for b in {b for b, _ in maybe[:sent]} - left:
            asked[f"p{b}"] = now.isoformat()
        row = await friends.state(db, peer_id, KIND)
        row.asked = asked
        if kept:
            row.taken += kept
            row.taken_at = utcnow()
        row.problem = None
        row.to_ask, row.looked_at = len(maybe) - sent, utcnow()
    except PairingError as exc:
        await db.rollback()
        row = await friends.state(db, peer_id, KIND)
        row.problem = str(exc)
        log.info("Artists' pictures from %s: %s", name, exc)
    await db.commit()
    return kept


# --- counting ---------------------------------------------------------------------------------


async def _choices(db: AsyncSession) -> list[tuple[str, dict[str, Any]]]:
    """Every choice counted: of the paired servers this is taken from, and of the open
    network's servers (humpback.federation.open_pictures)."""
    from humpback.federation import open_pictures  # (built on this)

    out = await open_pictures.choices(db)
    peers = await friends.taking(db, KIND)
    if peers:
        rows = await db.execute(
            select(FriendPicture.mbid, FriendPicture.value).where(FriendPicture.peer_id.in_(peers))
        )
        out += [(str(mbid), value) for mbid, value in rows if isinstance(value, dict)]
    return out


def _middle(views: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The middle of the parts shown: each of spot, zoom and across by itself."""
    if not views:
        return None
    spots = [float(v["spot"]) for v in views if v.get("spot") is not None]
    return {
        "spot": statistics.median(spots) if spots else None,
        "zoom": statistics.median(float(v.get("zoom", 1.0)) for v in views),
        "across": statistics.median(float(v.get("across", 0.5)) for v in views),
    }


def _most(recipes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The transform most servers made a round picture with (a tie: the first, as text)."""
    if not recipes:
        return None
    said = Counter(json.dumps(r, sort_keys=True) for r in recipes)
    top = max(said.values())
    return dict(json.loads(min(t for t, n in said.items() if n == top)))


async def recount(db: AsyncSession, settings: Settings) -> int:
    """Count every server's choice again (`artist_picture_counts`), and have what's picked
    by itself picked again for the artists whose counts changed. Returns how many artists
    have a count. The caller commits."""
    tally: dict[tuple[str, str, str], int] = defaultdict(int)
    views: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for mbid, value in await _choices(db):
        for kind in (*artist_art.FANART, round_art.KIND):
            one = value.get(kind)
            if not isinstance(one, dict) or not isinstance(one.get("id"), str):
                continue
            at = (mbid, kind, one["id"])
            tally[at] += 1
            if isinstance(one.get("view"), dict):
                views[at].append(one["view"])
            elif isinstance(one.get("transform"), dict):
                views[at].append(one["transform"])
    before = {
        (r.mbid, r.kind, r.picture_id): (r.servers, r.view)
        for r in await db.scalars(select(ArtistPictureCount))
    }
    after = {
        at: (n, _most(views[at]) if at[1] == round_art.KIND else _middle(views[at]))
        for at, n in tally.items()
    }
    if before == after:
        return len({at[0] for at in after})
    changed = {at[0] for at in set(before) ^ set(after)}
    changed |= {at[0] for at in after if at in before and before[at] != after[at]}
    await db.execute(delete(ArtistPictureCount))
    now = utcnow()
    rows = [
        {"mbid": m, "kind": k, "picture_id": p, "servers": n, "view": v, "updated_at": now}
        for (m, k, p), (n, v) in after.items()
    ]
    for start in range(0, len(rows), 5000):
        await db.execute(insert(ArtistPictureCount).values(rows[start : start + 5000]))
    artist_art.refresh(settings, changed)
    return len({at[0] for at in after})


async def forget(db: AsyncSession, settings: Settings, peer_id: int) -> int:
    """Take out a paired server's choices, and count again without them. How many went."""
    gone = int(
        await db.scalar(
            select(func.count()).select_from(FriendPicture).where(FriendPicture.peer_id == peer_id)
        )
        or 0
    )
    await db.execute(delete(FriendPicture).where(FriendPicture.peer_id == peer_id))
    await db.flush()
    await recount(db, settings)
    return gone


async def held(db: AsyncSession, peer_id: int) -> int:
    """How many artists a paired server's choices are kept for."""
    return int(
        await db.scalar(
            select(func.count()).select_from(FriendPicture).where(FriendPicture.peer_id == peer_id)
        )
        or 0
    )
