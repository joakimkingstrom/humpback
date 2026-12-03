"""Casting (Play: to a Chromecast): the admin's Cast app, and the short-lived signed links a
Chromecast plays a song and shows its cover from (it can't log in).

With an app id (registered by the admin in Google's Cast developer console, its receiver being
Plekstender's own page at /cast/receiver.html) the TV shows Plekstender's screen: the cover,
what's playing, and karaoke. Without one, Google's default receiver plays the music with its
own simple screen.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.config import Settings
from plekstender.db.instance import get_instance_value, put_instance_value

KEY = "casting"
LINK_FOR = 12 * 3600  # how long a song's link works (s): a long evening's listening
RECEIVER_PATH = "/cast/receiver.html"


class CastSettings(BaseModel):
    app_id: str | None = Field(
        default=None,
        pattern=r"^[0-9A-F]{8}$",
        description="The Cast app's id from Google's Cast developer console (8 characters).",
    )


async def get_settings(db: AsyncSession) -> CastSettings:
    stored = await get_instance_value(db, KEY) or {}
    try:
        return CastSettings.model_validate(stored)
    except ValidationError:
        return CastSettings()


async def set_settings(db: AsyncSession, value: CastSettings) -> None:
    await put_instance_value(db, KEY, value.model_dump())


def _key(settings: Settings) -> bytes:
    return settings.derive_key("cast-links")


def sign(settings: Settings, user_server_id: int, rating_key: int, now: float | None = None) -> str:
    """A link's token: whose library, which song, until when; signed."""
    until = int((now or time.time()) + LINK_FOR)
    body = f"{user_server_id}.{rating_key}.{until}"
    mac = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    return f"{body}.{base64.urlsafe_b64encode(mac).decode().rstrip('=')}"


def verify(settings: Settings, token: str, now: float | None = None) -> tuple[int, int] | None:
    """(user server, song) if the token is ours and still works, else None."""
    try:
        us, key, until, mac = token.split(".")
        body = f"{int(us)}.{int(key)}.{int(until)}"
    except ValueError:
        return None
    want = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    if not hmac.compare_digest(base64.urlsafe_b64encode(want).decode().rstrip("="), mac):
        return None
    if int(until) < (now or time.time()):
        return None
    return int(us), int(key)


def sign_grant(settings: Settings, user_server_id: int, now: float | None = None) -> str:
    """A key to the person's library for an Apple TV over AirPlay (it can't log in): any track
    they can see, as its now-playing screen, until it runs out. ("tv." keeps it apart from a
    track's link.)"""
    until = int((now or time.time()) + LINK_FOR)
    body = f"tv.{user_server_id}.{until}"
    mac = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    return f"{user_server_id}.{until}.{base64.urlsafe_b64encode(mac).decode().rstrip('=')}"


def verify_grant(settings: Settings, grant: str, now: float | None = None) -> int | None:
    """The user server a grant is for, if it's ours and still works, else None."""
    try:
        us, until, mac = grant.split(".")
        body = f"tv.{int(us)}.{int(until)}"
    except ValueError:
        return None
    want = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    if not hmac.compare_digest(base64.urlsafe_b64encode(want).decode().rstrip("="), mac):
        return None
    if int(until) < (now or time.time()):
        return None
    return int(us)
