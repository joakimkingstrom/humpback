"""What paired servers say about what no source can be asked about: the similar artists,
styles and moods of artists and albums, and how popular recordings are. On the open
network these go by agreement (humpback.federation.said and .popularity); between paired
servers it's one server's word, taken because an admin chose to.

- **Giving** (to each paired server, until an admin turns it off for that one): a summary
  of the keys this server has its own word for (a Bloom filter, as for metadata:
  humpback.federation.metadata.summarise), and, asked for some of them, a pack of them, as
  one text it signs (`SIGNS`). Only its own word: nothing the network or another paired
  server filled in.
- **Taking** (off until an admin turns it on for a paired server): every hour, the keys
  this library has a use for (artists and albums with none of a kind, tracks with no
  number) that the summary may hold, kept as that server's word (`friend_words`).
- **Filling** (said.apply, popularity.apply): where the library has nothing of its own,
  what paired servers say comes before what the open network agrees on. Where several say
  something, the names most of them say come first, and a number is the middle of theirs.
  What's filled is marked with who filled it (`network_filled.given_by`), kept up as that
  changes, and never given out as this server's own.
- **Taken out** when taking is turned off or the pairing ends (`forget`): what it filled
  goes, and the next fill goes by what's left.

No source can check any of it, so nothing is checked, and nothing goes further than one
step.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import json
import logging
import re
import statistics
from typing import Annotated, Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library
from humpback.db.models import (
    FriendWord,
    ItemTag,
    Library,
    NetworkFilled,
    Peer,
    PeerExchange,
    SimilarArtist,
    Tag,
    Track,
)
from humpback.db.models.base import utcnow
from humpback.federation import friends, metadata, popularity, said, signing
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError
from humpback.sync.popularity import recompute_popularity

log = logging.getLogger(__name__)

SIGNS = b"humpback-said:"  # what a pack's signature is over, before the pack
SUMMARY_PATH = "/federation/said/summary"
PACK_PATH = "/federation/said"
POPULARITY = popularity.KIND
KEY = re.compile(
    r"^(similar|styles|moods|popularity)/"
    r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)
PAGE = 1000  # keys to a pack
PAGES = 20  # packs asked of one paired server an hour
MOST_PACK = 8_000_000  # characters of a pack, at most
AGAIN_DAYS = 7  # before what a summary may hold is asked for again


class NotGiven(Exception):
    """This server gives that one nothing of this (an admin turned it off)."""


def bucket(key: str) -> int:
    return hashlib.sha256(key.encode()).digest()[0]


# --- what this server has, and wants ----------------------------------------------------------


async def mine(db: AsyncSession, own: Library) -> dict[str, Any]:
    """This server's own word, by key: its artists' and albums' similar artists, styles and
    moods, and its tracks' popularity, where none of it was filled from elsewhere."""
    out: dict[str, Any] = dict(await said.mine(db, own))
    for mbid, number in await db.execute(
        select(Track.mbid, func.max(Track.popularity))
        .where(
            Track.library_id == own.id,
            Track.mbid.is_not(None),
            Track.popularity.is_not(None),
            Track.item_key.not_in(popularity._filled(own)),
        )
        .group_by(Track.mbid)
    ):
        out[f"{POPULARITY}/{mbid}"] = int(number or 0)
    return out


async def wanted(db: AsyncSession, own: Library) -> set[str]:
    """The keys this library has a use for: what said.wanted and popularity want."""
    out = set(await said.wanted(db, own))
    out |= {f"{POPULARITY}/{mbid}" for mbid in await db.scalars(popularity._wanted(own))}
    return out


# --- giving -----------------------------------------------------------------------------------


def _version(items: dict[str, Any]) -> str:
    text = json.dumps(sorted(items.items()), separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


async def _given(db: AsyncSession, asker: Peer) -> dict[str, Any]:
    if not await friends.gives(db, asker.id, friends.SAID):
        return {}
    own = await own_library.find(db)
    return await mine(db, own) if own is not None else {}


async def summary(db: AsyncSession, asker: Peer, known: str | None) -> dict[str, Any]:
    """This server's summary for a paired server: the keys it has its own word for (`known`:
    the version the asker has already, when nothing has changed since). Empty when giving to
    that server is off."""
    items = await _given(db, asker)
    now = _version(items)
    if known == now:
        return {"version": now, "same": True}
    return {
        "version": now,
        "same": False,
        "count": len(items),
        "hashes": metadata.HASHES,
        "bits": base64.b64encode(metadata.summarise(sorted(items))).decode(),
    }


class _Keys(BaseModel):
    model_config = ConfigDict(extra="ignore")
    keys: list[Annotated[str, StringConstraints(max_length=120)]] = Field(max_length=PAGE)


async def pack(db: AsyncSession, me: OurKey, asker: Peer, body: bytes) -> dict[str, Any]:
    """A signed pack of this server's own word for the keys a paired server asked for
    (those it has). ValueError: not such a request; NotGiven: giving to that server is
    off."""
    try:
        asked = _Keys.model_validate_json(body)
    except ValidationError as exc:
        raise ValueError("not a list of keys") from exc
    if not await friends.gives(db, asker.id, friends.SAID):
        raise NotGiven
    items = await _given(db, asker)
    text = json.dumps(
        {
            "from": me.id,
            "made": utcnow().isoformat(),
            "items": [[key, items[key]] for key in dict.fromkeys(asked.keys) if key in items],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return {"pack": text, "signature": signing.b64(me.private.sign(SIGNS + text.encode()))}


# --- taking -----------------------------------------------------------------------------------


class _SummaryIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    version: str = Field(pattern=r"^[0-9a-f]{64}$")
    same: bool = False
    count: int = Field(default=0, ge=0, le=100_000_000)
    hashes: int = Field(default=0, ge=0, le=32)
    bits: str = Field(default="", max_length=metadata.MOST_SUMMARY * 2)


class _PackIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    signer: str = Field(alias="from", max_length=64)
    made: str = Field(max_length=40)
    items: list[tuple[str, Any]] = Field(max_length=PAGE)


def read(key: str, value: Any) -> Any:
    """A paired server's word for a key, read strictly: a number of listeners, or plain
    short names, each once. None when it's neither."""
    if key.startswith(f"{POPULARITY}/"):
        ok = isinstance(value, int) and not isinstance(value, bool)
        return value if ok and 0 <= value <= popularity.MOST else None
    if not isinstance(value, list):
        return None
    return said._names([name for name in value if isinstance(name, str)]) or None


async def _summary(http: httpx.AsyncClient, me: OurKey, peer: Peer, row: PeerExchange) -> bool:
    """The paired server's summary, fetched again when it has changed. Whether it had."""
    query = f"known={row.summary_version}" if row.summary_version and row.summary else ""
    unreadable = PairingError(f"{peer.name} gave a summary that can't be read.")
    try:
        got = _SummaryIn.model_validate(
            await metadata._ask(http, me, peer, SUMMARY_PATH, query=query)
        )
        bits = base64.b64decode(got.bits, validate=True)
    except (ValidationError, binascii.Error) as exc:
        raise unreadable from exc
    if got.same and row.summary:
        return False
    if len(bits) > metadata.MOST_SUMMARY or (got.count and (not bits or got.hashes < 1)):
        raise unreadable
    row.summary = bits if got.count else None
    row.summary_hashes, row.summary_version = got.hashes, got.version
    row.said = {"count": got.count}
    return True


def _read_pack(peer: Peer, answer: Any) -> _PackIn:
    """A pack as a paired server gave it, once the signature is the server's own and it
    reads as it should. Raises PairingError otherwise."""
    unreadable = PairingError(f"{peer.name} gave a pack that can't be read.")
    if not isinstance(answer, dict):
        raise unreadable
    body, signature = answer.get("pack"), answer.get("signature")
    if not isinstance(body, str) or not isinstance(signature, str) or len(body) > MOST_PACK:
        raise unreadable
    try:
        public = Ed25519PublicKey.from_public_bytes(signing.unb64(peer.public_key))
        public.verify(signing.unb64(signature), SIGNS + body.encode())
    except (InvalidSignature, ValueError, binascii.Error) as exc:
        raise PairingError(f"{peer.name} gave a pack it hadn't signed.") from exc
    try:
        read_ = _PackIn.model_validate_json(body)
    except ValidationError as exc:
        raise unreadable from exc
    if read_.signer != peer.key_id:
        raise unreadable
    return read_


async def _keep(db: AsyncSession, peer_id: int, asked: list[str], given: _PackIn) -> int:
    """Keep what a pack says of the keys asked for, as the paired server's word; what it no
    longer says of them goes. How many keys it said something for."""
    now = utcnow()
    wanted_here = set(asked)
    rows: dict[str, Any] = {}
    for key, value in given.items:
        if key not in wanted_here or key in rows or not KEY.match(key):
            continue
        if (found := read(key, value)) is not None:
            rows[key] = found
    gone = [key for key in asked if key not in rows]
    for start in range(0, len(gone), 5000):
        await db.execute(
            delete(FriendWord).where(
                FriendWord.peer_id == peer_id, FriendWord.key.in_(gone[start : start + 5000])
            )
        )
    if rows:
        stmt = insert(FriendWord).values(
            [{"peer_id": peer_id, "key": k, "value": v, "got_at": now} for k, v in rows.items()]
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["peer_id", "key"],
                set_={"value": stmt.excluded.value, "got_at": stmt.excluded.got_at},
            )
        )
    return len(rows)


def _due(asked: dict[str, Any], which: int, again: dt.datetime) -> bool:
    had = asked.get(f"s{which}")
    try:
        return had is None or dt.datetime.fromisoformat(str(had)) < again
    except ValueError:
        return True


async def take(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, peer: Peer) -> int:
    """Ask a paired server for its word on the keys this library has a use for, those its
    summary may hold. Returns how many keys it said something for. A problem is kept on the
    pairing's state. Commits; filling is the caller's (said.apply, popularity.apply)."""
    row = await friends.state(db, peer.id, friends.SAID)
    own = await own_library.find(db)
    if not row.take or row.stopped_at is not None or own is None:
        return 0
    peer_id, name = peer.id, peer.name
    kept = 0
    try:
        changed = await _summary(http, me, peer, row)
        bits, hashes = row.summary, row.summary_hashes
        if changed:
            # (What the new summary says it no longer has goes.)
            held = list(
                await db.scalars(select(FriendWord.key).where(FriendWord.peer_id == peer_id))
            )
            gone = [key for key in held if not bits or not metadata.may_hold(bits, hashes, key)]
            for start in range(0, len(gone), 5000):
                await db.execute(
                    delete(FriendWord).where(
                        FriendWord.peer_id == peer_id,
                        FriendWord.key.in_(gone[start : start + 5000]),
                    )
                )
        if not bits:
            row.problem = None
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
        maybe = [(b, key) for b, key in maybe if _due(asked, b, again)]
        sent = 0
        for start in range(0, min(len(maybe), PAGES * PAGE), PAGE):
            part = [key for _, key in maybe[start : start + PAGE]]
            answer = await metadata._ask(
                http, me, peer, PACK_PATH, body=json.dumps({"keys": part}).encode()
            )
            kept += await _keep(db, peer_id, part, _read_pack(peer, answer))
            sent = start + len(part)
            await db.commit()
        left = {b for b, _ in maybe[sent:]}
        for b in {b for b, _ in maybe[:sent]} - left:
            asked[f"s{b}"] = now.isoformat()
        row = await friends.state(db, peer_id, friends.SAID)
        row.asked = asked
        if kept:
            row.taken += kept
            row.taken_at = utcnow()
        row.problem = None
    except PairingError as exc:
        await db.rollback()
        row = await friends.state(db, peer_id, friends.SAID)
        row.problem = str(exc)
        log.info("Similar artists, styles and moods from %s: %s", name, exc)
    await db.commit()
    return kept


# --- what paired servers say, for filling -------------------------------------------------------


async def by_friends(db: AsyncSession) -> dict[str, tuple[Any, str]]:
    """What the paired servers this is taken from say, by key, with the first of them (who
    it's marked as filled by): for names, those most of them say first (then by where they
    stand in their lists), spelt as most spell them; for a number, the middle of theirs."""
    peers = await friends.taking(db, friends.SAID)
    if not peers:
        return {}
    by_key: dict[str, list[tuple[int, Any]]] = {}
    for peer_id, key, value in await db.execute(
        select(FriendWord.peer_id, FriendWord.key, FriendWord.value)
        .where(FriendWord.peer_id.in_(peers))
        .order_by(FriendWord.key, FriendWord.peer_id)
    ):
        by_key.setdefault(key, []).append((peer_id, value))
    out: dict[str, tuple[Any, str]] = {}
    for key, says in by_key.items():
        first = friends.giver(says[0][0])
        if key.startswith(f"{POPULARITY}/"):
            numbers = [v for _, v in says if isinstance(v, int) and not isinstance(v, bool)]
            if numbers:
                out[key] = (round(statistics.median(numbers)), first)
            continue
        who: dict[str, set[int]] = {}
        place: dict[str, list[int]] = {}
        spelt: dict[str, dict[str, int]] = {}
        for peer_id, value in says:
            for at, name in enumerate(value if isinstance(value, list) else []):
                if not isinstance(name, str):
                    continue
                folded = said.fold(name)
                who.setdefault(folded, set()).add(peer_id)
                place.setdefault(folded, []).append(at)
                ways = spelt.setdefault(folded, {})
                ways[name] = ways.get(name, 0) + 1
        names = sorted(who, key=lambda n: (-len(who[n]), sum(place[n]) / len(place[n]), n))
        if names:
            out[key] = ([said._spelling(spelt[n]) for n in names[: said.MOST_NAMES]], first)
    return out


# --- taking it out ------------------------------------------------------------------------------


async def forget(db: AsyncSession, peer_id: int) -> int:
    """Take out what a paired server said, and what it filled here: the artists, albums and
    tracks have none of it again until the next fill (by what's left). Returns how many
    were filled by it. The caller commits."""
    await db.execute(delete(FriendWord).where(FriendWord.peer_id == peer_id))
    own = await own_library.find(db)
    if own is None:
        return 0
    by = friends.giver(peer_id)
    rows = (
        await db.execute(
            select(NetworkFilled.item_key, NetworkFilled.kind).where(
                NetworkFilled.library_id == own.id, NetworkFilled.given_by == by
            )
        )
    ).all()
    by_kind: dict[str, list[int]] = {}
    for item, kind in rows:
        by_kind.setdefault(kind, []).append(item)
    for kind, items in by_kind.items():
        for start in range(0, len(items), 5000):
            part = items[start : start + 5000]
            if kind == said.SIMILAR:
                await db.execute(
                    delete(SimilarArtist).where(
                        SimilarArtist.library_id == own.id,
                        SimilarArtist.artist_item_key.in_(part),
                    )
                )
            elif kind in said.TAG_KIND:
                tags = select(Tag.id).where(
                    Tag.library_id == own.id, Tag.kind == said.TAG_KIND[kind]
                )
                await db.execute(
                    delete(ItemTag).where(
                        ItemTag.library_id == own.id,
                        ItemTag.item_key.in_(part),
                        ItemTag.tag_id.in_(tags),
                    )
                )
            elif kind == POPULARITY:
                await db.execute(
                    update(Track)
                    .where(Track.library_id == own.id, Track.item_key.in_(part))
                    .values(popularity=None)
                    .execution_options(synchronize_session=None)
                )
    await db.execute(
        delete(NetworkFilled).where(
            NetworkFilled.library_id == own.id, NetworkFilled.given_by == by
        )
    )
    if POPULARITY in by_kind:
        await recompute_popularity(db, own.id)
    await db.flush()
    return len(rows)


async def tidy(db: AsyncSession) -> None:
    """What paired servers said about keys this library no longer has a use for goes. The
    caller commits."""
    own = await own_library.find(db)
    if own is None:
        await db.execute(delete(FriendWord))
        return
    want = await wanted(db, own)
    gone = [
        (peer_id, key)
        for peer_id, key in await db.execute(select(FriendWord.peer_id, FriendWord.key))
        if key not in want
    ]
    for peer_id in {peer_id for peer_id, _ in gone}:
        keys = [key for p, key in gone if p == peer_id]
        for start in range(0, len(keys), 5000):
            await db.execute(
                delete(FriendWord).where(
                    FriendWord.peer_id == peer_id, FriendWord.key.in_(keys[start : start + 5000])
                )
            )


async def filled(db: AsyncSession, peer_id: int) -> int:
    """How many of the library's artists', albums' and tracks' kinds a paired server filled."""
    return int(
        await db.scalar(
            select(func.count())
            .select_from(NetworkFilled)
            .where(NetworkFilled.given_by == friends.giver(peer_id))
        )
        or 0
    )
