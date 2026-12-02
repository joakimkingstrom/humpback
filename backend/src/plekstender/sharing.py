"""Public links (Play: "Share a link"): an album or a song that anyone with the link can listen
to, without logging in, but not download; or a mix tape or a burned CD, made from a playlist
(at most 20 songs, in what a cassette or a CD-R holds), to give to someone.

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
import secrets
import time
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender import origins
from plekstender.config import Settings
from plekstender.db.instance import get_instance_value, put_instance_value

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
    plays_per_hour: int | None = Field(
        default=60, ge=1, le=10_000, description="Each link (None: no limit)."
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


def expires_at(expiry: Expiry, now: dt.datetime | None = None) -> dt.datetime | None:
    if expiry == "never":
        return None
    return (now or dt.datetime.now(dt.UTC)) + dt.timedelta(days=int(expiry))


# --- mix tapes and CDs ----------------------------------------------------------------------

MIX_SONGS = 20
SIDE_MS = 45 * 60_000  # a 90-minute cassette: 45 minutes a side
CD_MS = 74 * 60_000  # a CD-R


def side_split(durations: list[int]) -> int:
    """How many songs go on a tape's side A: as many as fit in its 45 minutes (the rest go on
    side B, as on a real one: what doesn't fit at the end of a side waits for the next)."""
    total = 0
    for i, ms in enumerate(durations):
        if total + ms > SIDE_MS:
            return i
        total += ms
    return len(durations)


def mix_fits(kind: Literal["tape", "cd"], durations: list[int]) -> bool:
    """Whether the songs fit on the tape (each side 45 minutes) or the CD (74 minutes)."""
    if len(durations) > MIX_SONGS:
        return False
    if kind == "cd":
        return sum(durations) <= CD_MS
    return sum(durations[side_split(durations) :]) <= SIDE_MS


# --- the allowances, counted in the web app -------------------------------------------------

_bytes: dict[tuple[int, str], int] = {}  # (link, day) → bytes sent
_plays: dict[int, list[float]] = {}  # link → when each play started (the last hour)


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


def start_play(link_id: int, per_hour: int | None) -> bool:
    """A play starting (a song's first bytes): whether the link has plays left this hour."""
    now = time.monotonic()
    recent = [t for t in _plays.get(link_id, []) if now - t < 3600]
    if per_hour is not None and len(recent) >= per_hour:
        _plays[link_id] = recent
        return False
    recent.append(now)
    _plays[link_id] = recent
    return True


def forget_counts() -> None:
    """(For tests.)"""
    _bytes.clear()
    _plays.clear()
