"""Server-side sessions referenced by an opaque, httpOnly cookie."""

from __future__ import annotations

import datetime as dt
import secrets

from fastapi import Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from humpback.config import Settings
from humpback.db.models import Session, User
from humpback.security.crypto import hash_session_token

SESSION_COOKIE = "humpback_session"
PIN_COOKIE = "humpback_pin"
# Set at sign-out: Cloudflare Access's token doesn't sign the person back in until they
# sign in again (humpback.auth.access).
SIGNED_OUT = "humpback_signed_out"
# Only extend a session's expiry when it's been at least this long since the last extension.
RENEW_AFTER = dt.timedelta(hours=1)
# How much of a session's id (itself a hash of its token) names it in Settings: enough to
# tell sessions apart, and no use for signing in.
KEY_LENGTH = 16
# What Humpback's own apps add to their user agent.
DESKTOP_APP = "HumpbackDesktop/"
IPHONE_APP = "HumpbackiPhone/"


def session_key(session_id: str) -> str:
    """The name a session goes by in "Where you're signed in"."""
    return session_id[:KEY_LENGTH]


def _system(agent: str) -> str | None:
    if "iPhone" in agent:
        return "iPhone"
    if "iPad" in agent:
        return "iPad"
    if "Android" in agent:
        return "Android"
    if "Macintosh" in agent or "Mac OS X" in agent:
        return "Mac"
    if "Windows" in agent:
        return "Windows"
    if "Linux" in agent or "X11" in agent:
        return "Linux"
    return None


def _browser(agent: str) -> str | None:
    if "Edg/" in agent:
        return "Edge"
    if "Firefox/" in agent or "FxiOS/" in agent:
        return "Firefox"
    if "Chrome/" in agent or "CriOS/" in agent:
        return "Chrome"
    if "Safari/" in agent:
        return "Safari"
    return None


def device_name(user_agent: str | None) -> str:
    """What a session's user agent says it is, in a few words: "The iPhone app", "The
    desktop app on Mac", "Firefox on Windows"."""
    agent = user_agent or ""
    if IPHONE_APP in agent:
        return "The iPhone app"
    system = _system(agent)
    if DESKTOP_APP in agent:
        return f"The desktop app on {system}" if system else "The desktop app"
    browser = _browser(agent)
    if browser and system:
        return f"{browser} on {system}"
    return browser or (f"A browser on {system}" if system else "Unknown device")


async def create_session(
    db: AsyncSession, user: User, settings: Settings, user_agent: str | None
) -> str:
    token = secrets.token_urlsafe(32)
    now = dt.datetime.now(dt.UTC)
    db.add(
        Session(
            id=hash_session_token(token),
            user_id=user.id,
            created_at=now,
            last_seen_at=now,
            expires_at=now + dt.timedelta(days=settings.session_ttl_days),
            user_agent=(user_agent or "")[:512] or None,
        )
    )
    return token


async def load_session(
    db: AsyncSession, token: str, settings: Settings
) -> tuple[Session, bool] | None:
    """Returns (session, renewed) for a valid token, or None. Expired sessions are deleted."""
    session = await db.scalar(
        select(Session)
        .options(joinedload(Session.user))
        .where(Session.id == hash_session_token(token))
    )
    if session is None:
        return None
    now = dt.datetime.now(dt.UTC)
    if session.expires_at <= now:
        await db.delete(session)
        await db.commit()
        return None
    renewed = False
    if now - session.last_seen_at >= RENEW_AFTER:
        session.last_seen_at = now
        session.expires_at = now + dt.timedelta(days=settings.session_ttl_days)
        await db.commit()
        renewed = True
    return session, renewed


async def delete_session(db: AsyncSession, token: str) -> None:
    await db.execute(delete(Session).where(Session.id == hash_session_token(token)))


async def delete_expired_sessions(db: AsyncSession) -> int:
    result = await db.execute(delete(Session).where(Session.expires_at <= dt.datetime.now(dt.UTC)))
    return int(getattr(result, "rowcount", 0) or 0)


def set_session_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_ttl_days * 86400,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )
    response.delete_cookie(  # (signed in again: Access may sign them in from now on)
        SIGNED_OUT, httponly=True, secure=settings.secure_cookies, samesite="lax", path="/"
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    """Signed out: and not signed straight back in by Cloudflare Access's token
    (humpback.auth.access) until the person signs in again."""
    response.delete_cookie(
        SESSION_COOKIE, httponly=True, secure=settings.secure_cookies, samesite="lax", path="/"
    )
    response.set_cookie(
        SIGNED_OUT, "1", httponly=True, secure=settings.secure_cookies, samesite="lax", path="/"
    )
