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
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import case, delete, or_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import origins
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import ShareLink, SharePlayStart, ShareVisitor
from humpback.history.geo import geo_lookup
from humpback.player.transcode import Quality
from humpback.security.crypto import TokenCipher, hash_session_token

KEY = "sharing"
Expiry = Literal["never", "1", "7", "30"]


class SharingSettings(BaseModel):
    """The admin's settings for public links."""

    enabled: bool = False
    broadcasts: bool = Field(
        default=False,
        description="People may broadcast what they're playing: a public link others listen "
        "along at (humpback.broadcasts).",
    )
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


# --- the allowances and the counts: kept in the database, so that several web processes
# (WEB_WORKERS) count together, and a restart doesn't forget the day's --------------------

SAME_PLAY = dt.timedelta(seconds=60)
SAME_OPEN = dt.timedelta(minutes=30)


def _today() -> dt.date:
    return dt.datetime.now(dt.UTC).date()


def over_bandwidth(link: ShareLink, cap_mb: int | None) -> bool:
    """Whether the link has sent its allowance for today (UTC)."""
    return (
        cap_mb is not None and link.bytes_day == _today() and link.bytes_today >= cap_mb * 1_000_000
    )


def sent(link_id: int, size: int) -> Any:
    """The statement that adds `size` bytes to what a link has sent: in all, and today."""
    today = _today()
    return (
        update(ShareLink)
        .where(ShareLink.id == link_id)
        .values(
            bytes_sent=ShareLink.bytes_sent + size,
            bytes_today=case(
                (ShareLink.bytes_day == today, ShareLink.bytes_today + size), else_=size
            ),
            bytes_day=today,
        )
    )


def visitor_of(settings: Settings, link_id: int, address: str) -> str:
    """Who someone is, for one link's numbers: a keyed hash of their address (the address
    isn't kept, and the same person on two links can't be matched)."""
    key = settings.app_secret_key.get_secret_value().encode()
    return hmac.new(key, f"share-visitor|{link_id}|{address}".encode(), hashlib.sha256).hexdigest()[
        :32
    ]


async def is_new_play(
    db: AsyncSession,
    settings: Settings,
    link_id: int,
    n: int,
    listener: str,
    byte_range: str | None,
) -> bool:
    """Whether a request starts a play: the whole file, or from its start to its end (not
    Safari's first "bytes=0-1" look, nor a seek), and not the same listener starting the
    same track again within a minute (a retry, or refreshing to count it up). Noted in the
    same statement that decides it, so two processes can't both count one. The caller
    commits."""
    if byte_range not in (None, "", "bytes=0-"):
        return False
    now = dt.datetime.now(dt.UTC)
    start = insert(SharePlayStart).values(
        link_id=link_id, track=n, visitor=visitor_of(settings, link_id, listener), started_at=now
    )
    counted = await db.execute(
        start.on_conflict_do_update(
            index_elements=["link_id", "track", "visitor"],
            set_={"started_at": now},
            where=SharePlayStart.started_at < now - SAME_PLAY,
        ).returning(SharePlayStart.link_id)
    )
    return counted.first() is not None


async def is_new_open(db: AsyncSession, link_id: int, visitor: str) -> bool:
    """Whether opening the page counts: not the same person again within half an hour.
    After `seen` (which makes their row). The caller commits."""
    now = dt.datetime.now(dt.UTC)
    counted = await db.execute(
        update(ShareVisitor)
        .where(
            ShareVisitor.link_id == link_id,
            ShareVisitor.visitor == visitor,
            or_(ShareVisitor.opened_at.is_(None), ShareVisitor.opened_at < now - SAME_OPEN),
        )
        .values(opened_at=now)
        .returning(ShareVisitor.link_id)
    )
    return counted.first() is not None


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


async def forget_old_starts(db: AsyncSession) -> None:
    """Starts of plays from over a day ago (they only matter for a minute). The caller
    commits."""
    await db.execute(
        delete(SharePlayStart).where(
            SharePlayStart.started_at < dt.datetime.now(dt.UTC) - dt.timedelta(days=1)
        )
    )
