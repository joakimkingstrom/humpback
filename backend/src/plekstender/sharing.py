"""Public links (Play: "Share a link"): an album or a song that anyone with the link can listen
to, without logging in, but not download; or a mix tape or a burned CD, made from a playlist
(as many tracks as a cassette or a CD-R holds: only the time counts), to give to someone.

An admin setting, off until an admin turns it on, and only possible when one of the app's own
addresses is https (APP_URL, the Tailscale one, or one in EXTRA_ORIGINS): a link is the same
at each of them (/s/{token}), and whoever makes one picks which address to send. A link is a
long random token, revocable, with an optional expiry; each has a daily bandwidth allowance and
a number of plays an hour (counted in the web app, so a restart starts them afresh).

"Can't download" is only as good as streaming can be: songs are served in ranges, by their
place on the link, with no file address; that stops the casual save, not someone determined.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
import time
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender import origins
from plekstender.config import Settings
from plekstender.db.instance import get_instance_value, put_instance_value
from plekstender.db.models import ShareVisitor
from plekstender.history.geo import geo_lookup
from plekstender.player.transcode import Quality
from plekstender.security.crypto import TokenCipher, hash_session_token

KEY = "sharing"
Expiry = Literal["never", "1", "7", "30"]


class SharingSettings(BaseModel):
    """The admin's settings for public links."""

    enabled: bool = False
    address: str | None = Field(default=None, max_length=300, description="Offered first.")
    expiry: Expiry = Field(default="never", description="What a new link offers first.")
    bandwidth_mb: int | None = Field(
        default=2000, ge=10, le=1_000_000, description="Each link, a day (None: no limit)."
    )
    quality: Quality = Field(
        default="original",
        description="The most a link sends: tracks above it are converted (CD quality, or AAC "
        "at that bitrate).",
    )


async def get_settings(db: AsyncSession) -> SharingSettings:
    stored = await get_instance_value(db, KEY) or {}
    try:
        return SharingSettings.model_validate(stored)
    except ValidationError:
        return SharingSettings()


async def set_settings(db: AsyncSession, value: SharingSettings) -> None:
    await put_instance_value(db, KEY, value.model_dump())


def addresses(settings: Settings) -> list[tuple[str, str]]:
    """The app's addresses (APP_URL first), each with where it comes from."""
    out = [(settings.app_origin.lower(), "APP_URL")]
    extra = {o.lower() for o in settings.extra_origin_list}
    for origin in sorted(origins.allowed(settings)):
        if origin.lower() not in {o for o, _ in out}:
            out.append(
                (origin.lower(), "EXTRA_ORIGINS" if origin.lower() in extra else "Tailscale")
            )
    return out


def link_addresses(settings: Settings) -> list[str]:
    """The https ones: links work there."""
    return [o for o, _ in addresses(settings) if o.startswith("https://")]


def new_token() -> str:
    return secrets.token_urlsafe(24)


SEAL_PURPOSE = "share-link"


def token_hash(token: str) -> str:
    """What a link is found by: its token's SHA-256 (the token itself isn't stored)."""
    return hash_session_token(token)


def seal_token(cipher: TokenCipher, token: str) -> str:
    """The token, encrypted, to show its maker the link again."""
    return cipher.encrypt(token, purpose=SEAL_PURPOSE)


def open_token(cipher: TokenCipher, sealed: str) -> str:
    return cipher.decrypt(sealed, purpose=SEAL_PURPOSE)


def expires_at(expiry: Expiry, now: dt.datetime | None = None) -> dt.datetime | None:
    if expiry == "never":
        return None
    return (now or dt.datetime.now(dt.UTC)) + dt.timedelta(days=int(expiry))


# --- mix tapes and CDs ----------------------------------------------------------------------

SIDE_MS = 45 * 60_000  # a 90-minute cassette: 45 minutes a side
CD_MS = 74 * 60_000  # a CD-R


def side_split(durations: list[int], side_a: int | None = None) -> int:
    """How many songs go on a tape's side A: as many as its maker put there, or (a mix made
    before the sides were chosen) as many as fit in its 45 minutes (the rest go on side B, as
    on a real one: what doesn't fit at the end of a side waits for the next)."""
    if side_a is not None:
        return max(0, min(side_a, len(durations)))
    total = 0
    for i, ms in enumerate(durations):
        if total + ms > SIDE_MS:
            return i
        total += ms
    return len(durations)


def mix_fits(kind: Literal["tape", "cd"], durations: list[int], side_a: int | None = None) -> bool:
    """Whether the songs fit on the tape (each side 45 minutes) or the CD (74 minutes)."""
    if kind == "cd":
        return sum(durations) <= CD_MS
    split = side_split(durations, side_a)
    return sum(durations[:split]) <= SIDE_MS and sum(durations[split:]) <= SIDE_MS


# --- the allowances, counted in the web app -------------------------------------------------

_bytes: dict[tuple[int, str], int] = {}  # (link, day) → bytes sent


def _day() -> str:
    return dt.datetime.now(dt.UTC).date().isoformat()


def over_bandwidth(link_id: int, cap_mb: int | None) -> bool:
    return cap_mb is not None and _bytes.get((link_id, _day()), 0) >= cap_mb * 1_000_000


def count_bytes(link_id: int, n: int) -> None:
    key = (link_id, _day())
    _bytes[key] = _bytes.get(key, 0) + n
    if len(_bytes) > 10_000:  # (yesterday's go)
        today = _day()
        for k in [k for k in _bytes if k[1] != today]:
            del _bytes[k]


_started: dict[tuple[int, int, str], float] = {}  # (link, track, listener) → when it started
SAME_PLAY_S = 60.0


def is_new_play(link_id: int, n: int, listener: str, byte_range: str | None) -> bool:
    """Whether a request starts a play: the whole file, or from its start to its end (not
    Safari's first "bytes=0-1" look, nor a seek), and not the same listener starting the
    same track again within a minute (a retry, or refreshing to count it up)."""
    if byte_range not in (None, "", "bytes=0-"):
        return False
    now = time.monotonic()
    key = (link_id, n, listener)
    if now - _started.get(key, -SAME_PLAY_S) < SAME_PLAY_S:
        return False
    _started[key] = now
    if len(_started) > 10_000:
        for k in [k for k, at in _started.items() if now - at >= SAME_PLAY_S]:
            del _started[k]
    return True


_opened: dict[tuple[int, str], float] = {}  # (link, visitor) → when they last opened it
SAME_OPEN_S = 30 * 60.0


def visitor_of(settings: Settings, link_id: int, address: str) -> str:
    """Who someone is, for one link's numbers: a keyed hash of their address (the address
    isn't kept, and the same person on two links can't be matched)."""
    key = settings.app_secret_key.get_secret_value().encode()
    return hmac.new(key, f"share-visitor|{link_id}|{address}".encode(), hashlib.sha256).hexdigest()[
        :32
    ]


def is_new_open(link_id: int, visitor: str) -> bool:
    """Whether opening the page counts: not the same person again within half an hour."""
    now = time.monotonic()
    key = (link_id, visitor)
    if now - _opened.get(key, -SAME_OPEN_S) < SAME_OPEN_S:
        return False
    _opened[key] = now
    if len(_opened) > 10_000:
        for k in [k for k, at in _opened.items() if now - at >= SAME_OPEN_S]:
            del _opened[k]
    return True


async def seen(db: AsyncSession, settings: Settings, link_id: int, address: str) -> str:
    """Note someone on a link (their country, looked up on this server; not their address).
    Returns who they are (visitor_of). The caller commits."""
    visitor = visitor_of(settings, link_id, address)
    place = geo_lookup(settings).place(address)
    now = dt.datetime.now(dt.UTC)
    await db.execute(
        insert(ShareVisitor)
        .values(
            link_id=link_id,
            visitor=visitor,
            country_code=place.country_code if place else None,
            first_at=now,
            last_at=now,
        )
        .on_conflict_do_update(index_elements=["link_id", "visitor"], set_={"last_at": now})
    )
    return visitor


def forget_counts() -> None:
    """(For tests.)"""
    _bytes.clear()
    _started.clear()
    _opened.clear()
