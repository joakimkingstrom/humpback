"""Album covers between paired servers: the one exception to servers sending each other no
files (humpback-network `proposals/through-friends.md`, "Artwork between paired servers").
Directly between paired servers, never through a buoy, never to anyone else.

- **Giving** (to each paired server, until an admin turns it off for that one): a summary
  of the albums this server has a cover for that it chose from a source itself (the Cover
  Art Archive, Deezer, iTunes, Tidal, fanart.tv: `SOURCES`), by the album's MusicBrainz ID;
  asked for some, a signed pack saying each one's id (the SHA-1 it's kept under here), size
  and source; and the picture itself, asked for by that id (`picture`), at most
  `MOST_BYTES`, and at most `A_DAY` pictures a day to each paired server. Uploads, pictures
  found by the image search, and covers that came from another server are never given.
- **Taking** (off until an admin turns it on for a paired server): every hour, for the
  albums this library has, kept as that server's covers (`friend_covers`). Albums with no
  cover here, or one under the owners' low-resolution limit, get a bigger one straight
  away (`fill`): the picture is fetched, checked to be one, and
  kept as a cover chosen here would be. For the rest, the paired server's cover
  is one more source on Album covers and for the best matches
  (humpback.artwork.covers), under the server's name.
- **Let go** when taking is turned off or the pairing ends (`forget`): what it said goes;
  covers already put on albums stay, as any chosen cover does.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Annotated, Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import and_, case, delete, false, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library
from humpback.artwork.sources import Candidate
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import (
    Album,
    AlbumCover,
    FriendCover,
    Library,
    LibraryConnection,
    OwnChosenPicture,
    Peer,
    User,
)
from humpback.db.models.base import utcnow
from humpback.federation import friends, keys, metadata, pairing, signing
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError
from humpback.security.crypto import TokenCipher
from humpback.tags.pictures import cover_file

log = logging.getLogger(__name__)

KIND = "artwork"
SIGNS = b"humpback-artwork:"  # what a pack's signature is over, before the pack
SUMMARY_PATH = "/federation/artwork/summary"
PACK_PATH = "/federation/artwork"
PICTURE_PATH = "/federation/artwork/picture"
MBID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
KEY = re.compile(rf"^covers/({MBID})$")
PICTURE_ID = re.compile(r"^[0-9a-f]{40}$")
# Covers chosen from these are given: what anyone could fetch from the source again.
SOURCES = ("coverartarchive", "deezer", "itunes", "tidal", "fanart")
FROM = "friend:"  # an AlbumCover's source for one that came from a paired server: `friend:<id>`
REF = re.compile(r"^friend:(\d+)/([0-9a-f]{40})$")  # a cover on Album covers: ref()
MOST_BYTES = 5 * 1024 * 1024  # a picture, at most (a 3,000-pixel JPEG)
A_DAY = 500  # pictures given to one paired server a day
GIVEN_KEY = "friends_artwork.given"
PAGE = 1000  # keys to a pack
PAGES = 20  # packs asked of one paired server an hour
AGAIN_DAYS = 7  # before what a summary may hold is asked for again
FILL_AN_HOUR = 200  # albums given a cover from paired servers an hour, at most


class NotGiven(Exception):
    """This server gives that one nothing of this (an admin turned it off), or not that
    picture, or not more of them today."""


def bucket(key: str) -> int:
    return hashlib.sha256(key.encode()).digest()[0]


def _key(mbid: str) -> str:
    return f"covers/{mbid}"


def peer_of(source: str | None) -> int | None:
    """The paired server a cover came from, by its AlbumCover source (None: not from one)."""
    if not source or not source.startswith(FROM):
        return None
    try:
        return int(source[len(FROM) :])
    except ValueError:
        return None


# --- what this server has, and wants ----------------------------------------------------------


async def mine(db: AsyncSession, own: Library) -> dict[str, dict[str, Any]]:
    """The covers this server gives, by key: those chosen here from a source, for albums
    with a MusicBrainz ID, as they're shown now."""
    rows = await db.execute(
        select(
            Album.mbid,
            OwnChosenPicture.thumb,
            AlbumCover.width,
            AlbumCover.height,
            AlbumCover.source,
        )
        .join(
            OwnChosenPicture,
            (OwnChosenPicture.library_id == Album.library_id)
            & (OwnChosenPicture.item_key == Album.item_key)
            & (OwnChosenPicture.kind == "album"),
        )
        .join(
            AlbumCover,
            (AlbumCover.library_id == Album.library_id) & (AlbumCover.item_key == Album.item_key),
        )
        .where(
            Album.library_id == own.id,
            Album.mbid.is_not(None),
            Album.thumb == OwnChosenPicture.thumb,
            AlbumCover.thumb == Album.thumb,
            AlbumCover.source.in_(SOURCES),
            AlbumCover.width.is_not(None),
            AlbumCover.height.is_not(None),
        )
    )
    out: dict[str, dict[str, Any]] = {}
    for mbid, thumb, width, height, source in rows:
        digest = str(thumb).removeprefix("/own/")
        if width is None or height is None:  # (the query leaves these out: for mypy)
            continue
        if PICTURE_ID.match(digest) and re.fullmatch(MBID, str(mbid)):
            out[_key(str(mbid))] = {
                "picture": digest, "width": int(width), "height": int(height), "source": source,
            }  # fmt: skip
    return out


async def _albums(db: AsyncSession, own: Library) -> set[str]:
    return {
        str(m)
        for m in await db.scalars(
            select(Album.mbid).where(Album.library_id == own.id, Album.mbid.is_not(None))
        )
    }


# --- giving -----------------------------------------------------------------------------------


async def _given(db: AsyncSession, asker: Peer) -> dict[str, dict[str, Any]]:
    if not await friends.gives(db, asker.id, KIND):
        return {}
    own = await own_library.find(db)
    return await mine(db, own) if own is not None else {}


async def summary(db: AsyncSession, asker: Peer, known: str | None) -> dict[str, Any]:
    """This server's summary for a paired server: the albums it gives a cover for (`known`:
    the version the asker has already). Empty when giving to that server is off."""
    return friends.keys_summary(
        {k: v["picture"] for k, v in (await _given(db, asker)).items()}, known
    )


class _Keys(BaseModel):
    model_config = ConfigDict(extra="ignore")
    keys: list[Annotated[str, StringConstraints(max_length=60)]] = Field(max_length=PAGE)


async def pack(db: AsyncSession, me: OurKey, asker: Peer, body: bytes) -> dict[str, Any]:
    """A signed pack of the covers this server gives for the albums a paired server asked
    about (those it has). ValueError: not such a request; NotGiven: giving is off."""
    try:
        asked = _Keys.model_validate_json(body)
    except ValidationError as exc:
        raise ValueError("not a list of keys") from exc
    if not await friends.gives(db, asker.id, KIND):
        raise NotGiven
    items = await _given(db, asker)
    given = [[key, items[key]] for key in dict.fromkeys(asked.keys) if key in items]
    return friends.signed_pack(me, SIGNS, given)


async def _count_given(db: AsyncSession, asker: Peer) -> bool:
    """Count one more picture given to a paired server today: False when that's too many."""
    today = dt.datetime.now(dt.UTC).date().isoformat()
    kept = await get_instance_value(db, GIVEN_KEY)
    kept = kept if isinstance(kept, dict) and kept.get("day") == today else {"day": today}
    done = int(kept.get(str(asker.id)) or 0)
    if done >= A_DAY:
        return False
    await put_instance_value(db, GIVEN_KEY, {**kept, str(asker.id): done + 1})
    return True


async def picture(db: AsyncSession, data_dir: Path, asker: Peer, digest: str) -> bytes:
    """One of the covers this server gives, by its id, as kept here. NotGiven: not one
    it gives that server (or giving is off, or today's are given). The caller commits."""
    if not PICTURE_ID.match(digest):
        raise NotGiven
    given = await _given(db, asker)
    if not any(v["picture"] == digest for v in given.values()):
        raise NotGiven
    try:
        data = await asyncio.to_thread(cover_file(data_dir, digest).read_bytes)
    except OSError as exc:
        raise NotGiven from exc
    if len(data) > MOST_BYTES or not await _count_given(db, asker):
        raise NotGiven
    return data


# --- taking -----------------------------------------------------------------------------------


class _PackIn(friends.PackIn):
    items: list[tuple[str, Any]] = Field(max_length=PAGE)


def read(value: Any) -> dict[str, Any] | None:
    """A paired server's cover for an album, read strictly. None when it isn't one."""
    if not isinstance(value, dict):
        return None
    digest, width, height, source = (
        value.get("picture"), value.get("width"), value.get("height"), value.get("source"),
    )  # fmt: skip
    if not isinstance(digest, str) or not PICTURE_ID.match(digest) or source not in SOURCES:
        return None
    if not isinstance(width, int) or not isinstance(height, int):
        return None
    if isinstance(width, bool) or isinstance(height, bool):
        return None
    if not (1 <= width <= 20_000 and 1 <= height <= 20_000):
        return None
    return {"picture": digest, "width": width, "height": height, "source": source}


async def _keep(db: AsyncSession, peer_id: int, asked: list[str], given: _PackIn) -> int:
    """Keep what a pack says of the albums asked about; what it no longer says goes. How
    many albums it gave a cover for."""
    now = utcnow()
    wanted_here = set(asked)
    rows: dict[str, dict[str, Any]] = {}
    for key, value in given.items:
        found = KEY.match(key)
        if key not in wanted_here or found is None or found[1] in rows:
            continue
        if (cover := read(value)) is not None:
            rows[found[1]] = cover
    gone = [m[1] for key in asked if (m := KEY.match(key)) and m[1] not in rows]
    for start in range(0, len(gone), 5000):
        await db.execute(
            delete(FriendCover).where(
                FriendCover.peer_id == peer_id, FriendCover.mbid.in_(gone[start : start + 5000])
            )
        )
    if rows:
        stmt = insert(FriendCover).values(
            [{"peer_id": peer_id, "mbid": m, **v, "got_at": now} for m, v in rows.items()]
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["peer_id", "mbid"],
                set_={
                    "picture": stmt.excluded.picture,
                    "width": stmt.excluded.width,
                    "height": stmt.excluded.height,
                    "source": stmt.excluded.source,
                    "got_at": stmt.excluded.got_at,
                },
            )
        )
    return len(rows)


async def take(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, peer: Peer) -> int:
    """Ask a paired server which covers it gives for the albums this library has, those its
    summary may hold. Returns how many albums it gave one for. A problem is kept on the
    pairing's state. Commits."""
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
            held_ = list(
                await db.scalars(select(FriendCover.mbid).where(FriendCover.peer_id == peer_id))
            )
            gone = [m for m in held_ if not bits or not metadata.may_hold(bits, hashes, _key(m))]
            for start in range(0, len(gone), 5000):
                await db.execute(
                    delete(FriendCover).where(
                        FriendCover.peer_id == peer_id,
                        FriendCover.mbid.in_(gone[start : start + 5000]),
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
            for key in (_key(m) for m in await _albums(db, own))
            if metadata.may_hold(bits, hashes, key)
        )
        maybe = [(b, key) for b, key in maybe if friends.due(asked, f"c{b}", again)]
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
            asked[f"c{b}"] = now.isoformat()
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
        log.info("Album covers from %s: %s", name, exc)
    await db.commit()
    return kept


async def fetch(http: httpx.AsyncClient, me: OurKey, peer: Peer, digest: str) -> bytes:
    """A cover a paired server gives, by its id there: at most `MOST_BYTES`, and not yet
    checked to be a picture (covers.cover_jpeg does that). Raises PairingError otherwise."""
    if not PICTURE_ID.match(digest):
        raise PairingError("Not a picture's id.")
    path = f"{PICTURE_PATH}/{digest}"
    headers = signing.sign(me.private, me.id, method="GET", path=path, to=peer.key_id)
    try:
        async with http.stream(
            "GET",
            f"{peer.address}{path}",
            headers=headers,
            timeout=pairing.TIMEOUT * 2,
            follow_redirects=False,
        ) as got:
            if got.status_code != 200:
                raise PairingError(f"{peer.name} didn't send that cover.")
            data = b""
            async for chunk in got.aiter_bytes():
                data += chunk
                if len(data) > MOST_BYTES:
                    raise PairingError(f"{peer.name} sent a cover that's too big.")
    except httpx.HTTPError as exc:
        raise PairingError(f"{peer.name} couldn't be reached.") from exc
    return data


async def offered(db: AsyncSession, mbid: str | None) -> list[tuple[Peer, FriendCover]]:
    """The covers paired servers this is taken from give for an album, biggest first."""
    if not mbid:
        return []
    peers = await friends.taking(db, KIND)
    if not peers:
        return []
    rows = await db.execute(
        select(Peer, FriendCover)
        .join(FriendCover, FriendCover.peer_id == Peer.id)
        .where(FriendCover.mbid == mbid, FriendCover.peer_id.in_(peers))
    )
    found = [(peer, cover) for peer, cover in rows.tuples()]
    return sorted(found, key=lambda pc: (-min(pc[1].width, pc[1].height), pc[0].id))


async def low_px(db: AsyncSession, own: Library) -> int:
    """Below how many pixels on its shorter side a cover is low resolution here: the highest
    limit an owner of the library chose on Album covers (600 when nobody has)."""
    from humpback.api.schemas.artwork import LOW_RESOLUTIONS
    from humpback.artwork.covers import LOW

    chosen = await db.scalars(
        select(User.preferences)
        .join(LibraryConnection, LibraryConnection.user_id == User.id)
        .where(LibraryConnection.library_id == own.id, LibraryConnection.is_owner.is_(True))
    )
    limits = [p.get("cover_low_px") for p in chosen if isinstance(p, dict)]
    return max([LOW, *(int(n) for n in limits if n in LOW_RESOLUTIONS)])


async def fill(db: AsyncSession, http: httpx.AsyncClient, settings: Settings, me: OurKey) -> int:
    """Albums with no cover here, or one under the owners' low-resolution limit (`low_px`),
    that a paired server this is taken from gives a bigger cover for, given it (the
    biggest): kept as a cover chosen here is. Covers marked as fine as they are stay, and
    those not measured yet wait. How many. Commits."""
    from humpback import own_pictures
    from humpback.artwork import covers

    own = await own_library.find(db)
    peers = await friends.taking(db, KIND)
    if own is None or not peers:
        return 0
    low = await low_px(db, own)
    measured = and_(
        AlbumCover.thumb == Album.thumb,
        AlbumCover.checked_at.is_not(None),
        func.coalesce(AlbumCover.kept, false()).is_(False),
    )
    # How big the cover there is on its shorter side (0: none, or one that can't be read).
    shorter = case(
        (Album.thumb.is_(None), 0),
        else_=func.coalesce(func.least(AlbumCover.width, AlbumCover.height), 0),
    )
    bigger = (
        select(FriendCover.mbid)
        .where(
            FriendCover.mbid == Album.mbid,
            FriendCover.peer_id.in_(peers),
            func.least(FriendCover.width, FriendCover.height) > shorter,
        )
        .exists()
    )
    rows = await db.execute(
        select(Album, shorter)
        .outerjoin(
            AlbumCover,
            (AlbumCover.library_id == Album.library_id) & (AlbumCover.item_key == Album.item_key),
        )
        .where(
            Album.library_id == own.id,
            Album.mbid.is_not(None),
            or_(Album.thumb.is_(None), and_(measured, shorter < low)),
            bigger,
        )
        .order_by(shorter, Album.item_key)
        .limit(FILL_AN_HOUR)
    )
    done = 0
    for album, there in rows.tuples().all():
        for peer, cover in await offered(db, album.mbid):
            if min(cover.width, cover.height) <= there:
                continue
            try:
                data = await fetch(http, me, peer, cover.picture)
                jpeg, size = covers.cover_jpeg(data)
                await own_pictures.choose(db, settings.data_dir, album, jpeg)
            except (PairingError, covers.CoverError, own_pictures.NotAPicture) as exc:
                log.info("A cover from %s for %s: %s", peer.name, album.title, exc)
                continue
            now = dt.datetime.now(dt.UTC)
            await covers._save_size(
                db, album.library_id, album.item_key, album.thumb, size, now,
                source=f"{FROM}{peer.id}", source_url=None, applied_at=now, applied_by=None,
                kept=False,
            )  # fmt: skip
            await db.commit()
            done += 1
            break
    return done


# --- on Album covers --------------------------------------------------------------------------


def ref(peer_id: int, picture_id: str) -> str:
    """A paired server's cover as a reference (signed before it goes to the app)."""
    return f"{FROM}{peer_id}/{picture_id}"


async def candidates(db: AsyncSession, mbid: str | None) -> list[Candidate]:
    """The covers paired servers this is taken from give for an album, as candidates on
    Album covers and for the best match: under the server's name, biggest first."""
    return [
        Candidate(
            url=ref(peer.id, cover.picture),
            label=peer.name,
            width=cover.width,
            height=cover.height,
            extra={"match": True, "source": cover.source},
        )
        for peer, cover in await offered(db, mbid)
    ]


async def ref_bytes(
    db: AsyncSession, http: httpx.AsyncClient, cipher: TokenCipher, wanted: str
) -> bytes:
    """The picture behind a reference to a paired server's cover, while it's still taken
    from and still gives it. PairingError otherwise."""
    found = REF.match(wanted)
    if found is None:
        raise PairingError("Not a paired server's cover.")
    peer_id, picture_id = int(found[1]), found[2]
    if peer_id not in await friends.taking(db, KIND):
        raise PairingError("Album covers aren't requested from that server any more.")
    given = await db.scalar(
        select(FriendCover.mbid)
        .where(FriendCover.peer_id == peer_id, FriendCover.picture == picture_id)
        .limit(1)
    )
    peer = await db.get(Peer, peer_id)
    if given is None or peer is None:
        raise PairingError("That server doesn't share that cover any more.")
    return await fetch(http, await keys.ours(db, cipher), peer, picture_id)


# --- letting go -------------------------------------------------------------------------------


async def forget(db: AsyncSession, peer_id: int) -> int:
    """Take out what a paired server said of its covers. Covers already put on albums stay,
    as any chosen cover does. How many went."""
    gone = int(
        await db.scalar(
            select(func.count()).select_from(FriendCover).where(FriendCover.peer_id == peer_id)
        )
        or 0
    )
    await db.execute(delete(FriendCover).where(FriendCover.peer_id == peer_id))
    return gone


async def held(db: AsyncSession, peer_id: int) -> int:
    """How many albums a paired server gives a cover for that this library has."""
    return int(
        await db.scalar(
            select(func.count()).select_from(FriendCover).where(FriendCover.peer_id == peer_id)
        )
        or 0
    )
