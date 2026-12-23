"""Casting (Play: to a Chromecast): the admin's Cast app, and the short-lived signed links a
Chromecast plays a song and shows its cover from (it can't log in).

The receiver is the page the Chromecast shows: Humpback's screen (the cover, what's playing,
karaoke). By default it's the one at plekstender.com, registered with Google once for every
Humpback: nothing to set up, but the Chromecast has to reach plekstender.com, and that site
uptime can't be guaranteed. The admin can instead register their own (this app's own copy, at
/cast/receiver.html, with an app id from Google's Cast developer console), or use Google's
default receiver: the music with Google's own simple screen, no karaoke. Either way the music
and covers come from this Humpback, by signed link.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value

KEY = "casting"
LINK_FOR = 12 * 3600  # how long a song's link works (s): a long evening's listening
RECEIVER_PATH = "/cast/receiver.html"
# The receiver at plekstender.com, registered (and published) with Google once for everyone.
# (Published by the project; None would make "humpback" Google's default receiver.)
HOSTED_RECEIVER = "https://plekstender.com/cast/receiver.html"
HOSTED_APP_ID: str | None = "31F5A9DE"

Receiver = Literal["humpback", "own", "google"]


class CastSettings(BaseModel):
    receiver: Receiver = Field(
        default="humpback",
        description="humpback: the receiver at plekstender.com; own: the admin's own app "
        "(app_id); google: Google's default receiver (audio, Google's simple screen).",
    )
    app_id: str | None = Field(
        default=None,
        pattern=r"^[0-9A-F]{8}$",
        description="The admin's own Cast app's id from Google's Cast developer console "
        "(8 characters).",
    )

    def effective_app_id(self) -> str | None:
        """The app a Chromecast is asked to start (None: Google's default receiver)."""
        if self.receiver == "own":
            return self.app_id
        return HOSTED_APP_ID if self.receiver == "humpback" else None


async def get_settings(db: AsyncSession) -> CastSettings:
    stored = await get_instance_value(db, KEY) or {}
    # (Saved before there was a choice: an app id meant the admin's own.)
    if "receiver" not in stored and stored.get("app_id"):
        stored = {**stored, "receiver": "own"}
    try:
        return CastSettings.model_validate(stored)
    except ValidationError:
        return CastSettings()


async def set_settings(db: AsyncSession, value: CastSettings) -> None:
    await put_instance_value(db, KEY, value.model_dump())


def _key(settings: Settings) -> bytes:
    return settings.derive_key("cast-links")


def sign(settings: Settings, connection_id: int, item_key: int, now: float | None = None) -> str:
    """A link's token: whose library, which song, until when; signed."""
    until = int((now or time.time()) + LINK_FOR)
    body = f"{connection_id}.{item_key}.{until}"
    mac = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    return f"{body}.{base64.urlsafe_b64encode(mac).decode().rstrip('=')}"


def verify(settings: Settings, token: str, now: float | None = None) -> tuple[int, int] | None:
    """(user server, song) if the token is ours and still works, else None."""
    try:
        conn, key, until, mac = token.split(".")
        body = f"{int(conn)}.{int(key)}.{int(until)}"
    except ValueError:
        return None
    want = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    if not hmac.compare_digest(base64.urlsafe_b64encode(want).decode().rstrip("="), mac):
        return None
    if int(until) < (now or time.time()):
        return None
    return int(conn), int(key)


def sign_grant(settings: Settings, connection_id: int, now: float | None = None) -> str:
    """A key to the person's library for an Apple TV over AirPlay (it can't log in): any track
    they can see, as its now-playing screen, until it runs out. ("tv." keeps it apart from a
    track's link.)"""
    until = int((now or time.time()) + LINK_FOR)
    body = f"tv.{connection_id}.{until}"
    mac = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    return f"{connection_id}.{until}.{base64.urlsafe_b64encode(mac).decode().rstrip('=')}"


def verify_grant(settings: Settings, grant: str, now: float | None = None) -> int | None:
    """The user server a grant is for, if it's ours and still works, else None."""
    try:
        conn, until, mac = grant.split(".")
        body = f"tv.{int(conn)}.{int(until)}"
    except ValueError:
        return None
    want = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    if not hmac.compare_digest(base64.urlsafe_b64encode(want).decode().rstrip("="), mac):
        return None
    if int(until) < (now or time.time()):
        return None
    return int(conn)


def sign_picture(
    settings: Settings, connection_id: int, path: str, now: float | None = None
) -> str:
    """A key to one of the library's pictures for a Chromecast (it can't log in), such as a
    game's covers and artists' photos. ("pic." keeps it apart from a track's link.)"""
    until = int((now or time.time()) + LINK_FOR)
    coded = base64.urlsafe_b64encode(path.encode()).decode().rstrip("=")
    body = f"pic.{connection_id}.{until}.{coded}"
    mac = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    return f"{connection_id}.{until}.{coded}.{base64.urlsafe_b64encode(mac).decode().rstrip('=')}"


def verify_picture(
    settings: Settings, token: str, now: float | None = None
) -> tuple[int, str] | None:
    """(user server, picture's path) if the token is ours and still works, else None."""
    try:
        conn, until, coded, mac = token.split(".")
        body = f"pic.{int(conn)}.{int(until)}.{coded}"
        path = base64.urlsafe_b64decode(coded + "=" * (-len(coded) % 4)).decode()
    except ValueError:
        return None
    want = hmac.new(_key(settings), body.encode(), hashlib.sha256).digest()[:18]
    if not hmac.compare_digest(base64.urlsafe_b64encode(want).decode().rstrip("="), mac):
        return None
    if int(until) < (now or time.time()):
        return None
    return int(conn), path
