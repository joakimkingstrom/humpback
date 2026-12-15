"""Sharing this server's library with people at paired servers: the giving side.

For friends and family, never strangers. A grant names one person at one paired server
("anna" at Anna's server may play this library); there's no "everyone there". The library
is shared with at most MOST_PEOPLE people in all, and that's fixed here, not a setting.

What a paired server may then ask, each request signed and on that person's behalf:

- **what's shared with its people** (`shares`): the names, and the library's name, size and
  version;
- **the catalogue** (`page`): artists, albums and tracks, a page at a time, each with the
  identity it has here (humpback.own_library), which is how the other server recognises a
  track it has itself. Only this server's own music: never what others share with it;
- **a picture** by its SHA-1;
- **a link to play a track** (`link_token`): good for an hour, for that track only. The
  person's app plays from here directly with it: the file as it is, or converted here.
  Nothing passes through their server, and there's no way to ask for a file to keep.

Each person has a day's allowance (megabytes, set per pairing) and may have MOST_AT_ONCE
tracks being sent at once. Taking the grant away, or ending the pairing, stops links already
given out too: the grant is looked up every time one is used.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import time
from typing import Any

from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library
from humpback.config import Settings
from humpback.db.models import (
    Album,
    Artist,
    ItemTag,
    Library,
    LibrarySection,
    OwnItem,
    Peer,
    PeerGrant,
    Tag,
    Track,
)
from humpback.db.models.base import utcnow
from humpback.library_client import PICTURE

WHAT = "library"  # the grant's `what`
MOST_PEOPLE = 10
# Tracks being sent to one person at once: two listeners' worth, each with the track that's
# playing and the next one being fetched ahead (or faded into).
MOST_AT_ONCE = 4
PAGE = 1000
LINK_SECONDS = 3600
KINDS = ("artist", "album", "track")
# The most genres an artist or album is given with (as many as the other server takes: an
# artist such as Various Artists can have hundreds).
MOST_GENRES = 50


class TooMany(Exception):
    """The library is shared with as many people as it can be."""


def same_person(column: Any, person: str) -> Any:
    return func.lower(column) == person.lower()


async def people(db: AsyncSession) -> int:
    """How many people, at all paired servers together, the library is shared with."""
    return (
        await db.scalar(select(func.count()).select_from(PeerGrant).where(PeerGrant.what == WHAT))
    ) or 0


async def granted(db: AsyncSession, peer_id: int, person: str) -> PeerGrant | None:
    found: PeerGrant | None = await db.scalar(
        select(PeerGrant).where(
            PeerGrant.peer_id == peer_id,
            PeerGrant.what == WHAT,
            same_person(PeerGrant.person, person),
        )
    )
    return found


async def share(db: AsyncSession, peer_id: int, person: str, by: int | None) -> PeerGrant:
    """Share the library with `person` at the paired server (again: the grant they have)."""
    row = await granted(db, peer_id, person)
    if row is not None:
        return row
    if await people(db) >= MOST_PEOPLE:
        raise TooMany(f"The library is already shared with {MOST_PEOPLE} people, the most.")
    row = PeerGrant(peer_id=peer_id, person=person, what=WHAT, created_by=by)
    db.add(row)
    await db.flush()
    return row


# --- the catalogue ----------------------------------------------------------------------


async def described(db: AsyncSession, own: Library | None) -> dict[str, Any] | None:
    """The library as another server is told of it: its name, its size, and a version that
    changes when a scan has changed it."""
    if own is None or not own.local_path_prefix:  # (no music folder: nothing to share)
        return None
    counts = await own_library.counts(db, own.id)
    scanned = await db.scalar(
        select(LibrarySection.last_owner_full_sync_at).where(
            LibrarySection.library_id == own.id, LibrarySection.section_key == own_library.SECTION
        )
    )
    said = f"{scanned.isoformat() if scanned else ''}|{counts}"
    return {
        "name": own.name,
        "version": hashlib.sha256(said.encode()).hexdigest()[:32],
        **counts,
    }


def _sha1(thumb: str | None) -> str | None:
    found = PICTURE.match(thumb or "")
    return found[1] if found else None


def _iso(when: dt.datetime | None) -> str | None:
    return when.isoformat() if when else None


async def _genres(db: AsyncSession, library_id: int, keys: list[int]) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    if keys:
        for key, name in await db.execute(
            select(ItemTag.item_key, Tag.name)
            .join(Tag, Tag.id == ItemTag.tag_id)
            .where(
                ItemTag.library_id == library_id, ItemTag.item_key.in_(keys), Tag.kind == "genre"
            )
            .order_by(Tag.name)
        ):
            out.setdefault(key, []).append(name)
    return out


async def page(
    db: AsyncSession, own: Library, kind: str, after: int, limit: int = PAGE
) -> list[dict[str, Any]]:
    """The library's artists, albums or tracks with keys above `after`, in key order: this
    server's own music only (what's in its music folder)."""
    model: Any = {"artist": Artist, "album": Album, "track": Track}[kind]
    rows = (
        await db.execute(
            select(model, OwnItem.identity)
            .join(OwnItem, OwnItem.id == model.item_key)
            .where(
                model.library_id == own.id,
                model.section_key == own_library.SECTION,
                model.item_key > after,
            )
            .order_by(model.item_key)
            .limit(max(1, min(limit, PAGE)))
        )
    ).all()
    genres = (
        await _genres(db, own.id, [item.item_key for item, _ in rows]) if kind != "track" else {}
    )
    out = []
    for item, identity in rows:
        said: dict[str, Any] = {
            "key": item.item_key,
            "identity": identity,
            "title": item.title,
            "mbid": item.mbid,
            "picture": _sha1(item.thumb),
            "added_at": _iso(item.added_at),
        }
        if kind != "track":
            said["genres"] = genres.get(item.item_key, [])[:MOST_GENRES]
        if kind == "album":
            said |= {
                "artist": item.artist_item_key,
                "year": item.year,
                "released": item.released.isoformat() if item.released else None,
                "label": item.studio,
                "tracks": item.track_count,
            }
        if kind == "track":
            said |= {
                "album": item.album_item_key,
                "artist": item.artist_item_key,
                "disc": item.disc,
                "number": item.number,
                "duration_ms": item.duration_ms,
                "track_artist": item.original_title,
                "suffix": item.file_format,
            }
        out.append(said)
    return out


# --- links to play with -----------------------------------------------------------------


def _mac(settings: Settings, payload: bytes) -> str:
    return hmac.new(
        settings.derive_key("shared-library-links"), payload, hashlib.sha256
    ).hexdigest()


def link_token(
    settings: Settings, grant_id: int, track: int, target: str | None, now: float | None = None
) -> str:
    """What a person plays one track with: which grant it's under, the track, what it's
    converted to (None: the file as it is) and when it runs out, signed by this server."""
    expires = int(now if now is not None else time.time()) + LINK_SECONDS
    payload = json.dumps([grant_id, track, target, expires], separators=(",", ":")).encode()
    return f"{base64.urlsafe_b64encode(payload).decode().rstrip('=')}.{_mac(settings, payload)}"


def read_token(settings: Settings, token: str) -> tuple[int, int, str | None] | None:
    """The grant, the track and the target of a link that's ours and still good."""
    try:
        packed, mac = token.split(".")
        payload = base64.urlsafe_b64decode(packed + "=" * (-len(packed) % 4))
        if not hmac.compare_digest(mac, _mac(settings, payload)):
            return None
        grant_id, track, target, expires = json.loads(payload)
    except ValueError, TypeError:
        return None
    if not isinstance(grant_id, int) or not isinstance(track, int) or expires < time.time():
        return None
    return grant_id, track, target if isinstance(target, str) else None


# --- the allowances ---------------------------------------------------------------------


def _today() -> dt.date:
    return dt.datetime.now(dt.UTC).date()


def sent_today(grant: PeerGrant) -> int:
    return grant.bytes_today if grant.bytes_day == _today() else 0


def over_allowance(grant: PeerGrant, peer: Peer) -> bool:
    """Whether the person has been sent their megabytes for today (UTC)."""
    return sent_today(grant) >= peer.stream_mb_per_day * 1_000_000


def sent(grant_id: int, size: int, *, started: bool = False) -> Any:
    """The statement that adds `size` bytes to what a person has been sent (and a track, when
    this was the start of one)."""
    today = _today()
    return (
        update(PeerGrant)
        .where(PeerGrant.id == grant_id)
        .values(
            bytes_sent=PeerGrant.bytes_sent + size,
            bytes_today=case(
                (PeerGrant.bytes_day == today, PeerGrant.bytes_today + size), else_=size
            ),
            bytes_day=today,
            tracks_sent=PeerGrant.tracks_sent + (1 if started else 0),
            last_used_at=utcnow(),
        )
    )


# Tracks being sent right now, by grant: {track: [open requests, when the last one began]}.
# In this process only: with several web processes (WEB_WORKERS) each counts its own.
_sending: dict[int, dict[int, list[float]]] = {}
_FORGOTTEN = 3 * 3600.0  # a request that never said it ended isn't counted for ever


def begin(grant_id: int, track: int) -> bool:
    """Note that `track` is being sent under the grant, unless MOST_AT_ONCE others are."""
    now = time.monotonic()
    open_ = _sending.setdefault(grant_id, {})
    for key in [k for k, (count, began) in open_.items() if count <= 0 or now - began > _FORGOTTEN]:
        del open_[key]
    if track not in open_ and len(open_) >= MOST_AT_ONCE:
        return False
    entry = open_.setdefault(track, [0, now])
    entry[0] += 1
    entry[1] = now
    return True


def end(grant_id: int, track: int) -> None:
    entry = _sending.get(grant_id, {}).get(track)
    if entry is not None:
        entry[0] -= 1
        if entry[0] <= 0:
            _sending[grant_id].pop(track, None)
