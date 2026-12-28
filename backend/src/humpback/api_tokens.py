"""Tokens for Humpback's own API: what a person's scripts and tools sign in with.

A person makes one in Settings → You → Tokens, ticking the areas it may use, each to read or
to change. It's sent as `Authorization: Bearer hb_…`. It can never do more than its owner:
what the owner may do is still checked by each route, and the token narrows it.

Each route's area is found by its path (`RULES`, the first that fits). A path no rule names
isn't open to tokens at all, so a route added later stays shut until it's given an area (a
test checks that every route has a rule). Reading is GET and HEAD; anything else changes.

Only a SHA-256 of a token is kept: it's shown once, when it's made.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import secrets
from dataclasses import dataclass

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import ApiToken, User
from humpback.db.models.base import utcnow

PREFIX = "hb_"
MOST = 20  # a person's, at once
USED_EVERY = dt.timedelta(minutes=10)  # how often "last used" is written
READ_METHODS = frozenset({"GET", "HEAD"})


@dataclass(frozen=True)
class Area:
    label: str  # as in "This token can't change {label}" (the app has its own words for each)
    admins_only: bool = False


AREAS: dict[str, Area] = {
    "library": Area("the library"),
    "playback": Area("playing"),
    "playlists": Area("playlists"),
    "history": Area("ratings and scrobbles"),
    "files": Area("tags and files"),
    "gigs": Area("gigs"),
    "requests": Area("requests"),
    "admin": Area("the server's settings", admins_only=True),
}

# Path starts (a `{}` for each part that varies), with their area; None: never for a token.
# The first that fits is used, so more particular ones come first.
RULES: tuple[tuple[str, str | None], ...] = (
    # Signing in and the account's ways in: never with a token.
    ("/api/auth", None),
    ("/api/app-passwords", None),
    ("/api/api-tokens", None),
    ("/api/scrobblers", None),
    ("/api/listens/lastfm", None),
    ("/api/listens/listenbrainz", None),
    ("/api/listens/plex", None),
    ("/api/app-time", None),
    # Other servers, and public links: their own ways in.
    ("/api/federation", None),
    ("/api/humpback", None),
    ("/api/s", None),
    ("/api/shares", None),
    ("/api/broadcast", None),
    ("/api/libraries/{}/broadcast", None),
    ("/api/libraries/{}/shares", None),
    ("/api/health", None),
    ("/api/docs", None),
    ("/api/openapi.json", None),
    # Prometheus's numbers (humpback.metrics).
    ("/metrics", "admin"),
    # A backup holds everything about everyone: only for an admin who's signed in.
    ("/api/admin/backups", None),
    # The server's settings.
    ("/api/admin", "admin"),
    ("/api/own-library", "admin"),
    ("/api/sonic", "admin"),
    ("/api/jobs", "admin"),
    ("/api/shared-libraries", "admin"),
    ("/api/sharing", "admin"),
    ("/api/status", "admin"),
    ("/api/server-stats", "admin"),
    ("/api/news/admin", "admin"),
    ("/api/libraries/{}/sync", "admin"),
    ("/api/libraries/{}/shared", "admin"),
    # Playing.
    ("/api/libraries/{}/player", "playback"),
    ("/api/libraries/{}/radio", "playback"),
    ("/api/libraries/{}/mixes", "playback"),
    ("/api/libraries/{}/cast", "playback"),
    ("/api/libraries/{}/airplay", "playback"),
    ("/api/cast", "playback"),
    # Playlists.
    ("/api/libraries/{}/playlists", "playlists"),
    ("/api/libraries/{}/playlist-art", "playlists"),
    ("/api/libraries/{}/collections", "playlists"),
    # Ratings and scrobbles.
    ("/api/libraries/{}/ratings", "history"),
    ("/api/libraries/{}/rate", "history"),
    ("/api/libraries/{}/game", "history"),
    ("/api/libraries/{}/quiz", "history"),
    ("/api/libraries/{}/six-degrees", "history"),
    ("/api/listens", "history"),
    ("/api/stats", "history"),
    ("/api/rewind", "history"),
    ("/api/achievements", "history"),
    ("/api/game", "history"),
    ("/api/quiz", "history"),
    ("/api/six-degrees", "history"),
    ("/api/parties", "history"),
    # Tags and files.
    ("/api/libraries/{}/files", "files"),
    ("/api/merges", "files"),
    ("/api/metadata", "files"),
    # Gigs, and requests.
    ("/api/gigs", "gigs"),
    ("/api/live", "gigs"),
    ("/api/requests", "requests"),
    ("/api/lidarr", "requests"),
    # The library (last: everything else under /api/libraries).
    ("/api/libraries", "library"),
    ("/api/about", "library"),
    ("/api/artwork", "library"),
    ("/api/band-member-photos", "library"),
    ("/api/discover-art", "library"),
    ("/api/news", "library"),
    ("/api/today", "library"),
    ("/api/releases", "library"),
    ("/api/notifications", "library"),
)

_PARAM = re.compile(r"\{[^}]*\}")


class NoRule(LookupError):
    """A path no rule names."""


def area_of(path: str) -> str | None:
    """The area of a route's path (as declared: `/api/libraries/{library_id}/…`), or None
    when tokens can't use it. Raises NoRule when no rule names it."""
    plain = _PARAM.sub("{}", path)
    for start, area in RULES:
        if plain == start or plain.startswith(start + "/"):
            return area
    raise NoRule(path)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def make() -> str:
    """A new token: hb_ and 43 characters (256 bits)."""
    return PREFIX + secrets.token_urlsafe(32)


def allowed_areas(user: User, areas: dict[str, str]) -> dict[str, str]:
    """The areas asked for that exist and that this person may give a token."""
    return {
        name: how
        for name, how in areas.items()
        if name in AREAS
        and how in ("read", "write")
        and (user.is_admin or not AREAS[name].admins_only)
    }


async def create(
    db: AsyncSession,
    user: User,
    name: str,
    areas: dict[str, str],
    expires_at: dt.datetime | None,
) -> tuple[ApiToken, str]:
    token = make()
    row = ApiToken(
        user_id=user.id,
        name=name.strip()[:80] or "A script",
        token_hash=_hash(token),
        shown=token[: len(PREFIX) + 6],
        areas=allowed_areas(user, areas),
        expires_at=expires_at,
    )
    db.add(row)
    await db.flush()
    return row, token


async def listed(db: AsyncSession, user_id: int) -> list[ApiToken]:
    return list(
        await db.scalars(select(ApiToken).where(ApiToken.user_id == user_id).order_by(ApiToken.id))
    )


def bearer(request: Request) -> str | None:
    """The token a request is sent with, if any: `Authorization: Bearer hb_…`."""
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    value = value.strip()
    if scheme.lower() != "bearer" or not value.startswith(PREFIX):
        return None
    return value


async def user_of(db: AsyncSession, request: Request, token: str) -> User:
    """Whose token this is, when it may be used for this request's route; else 401 or 403."""
    row = await db.scalar(select(ApiToken).where(ApiToken.token_hash == _hash(token)))
    now = utcnow()
    if row is None or (row.expires_at is not None and row.expires_at <= now):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "That API token isn't valid.")
    route = request.scope.get("route")
    try:
        name = area_of(getattr(route, "path", request.url.path))
    except NoRule:
        name = None
    if name is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "API tokens can't be used for this.")
    reading = request.method in READ_METHODS
    given = row.areas.get(name)
    if given != "write" and not (reading and given == "read"):
        verb = "read" if reading else "change"
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"This token can't {verb} {AREAS[name].label}."
        )
    user = await db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "That API token isn't valid.")
    if AREAS[name].admins_only and not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only")
    if row.last_used_at is None or now - row.last_used_at > USED_EVERY:
        row.last_used_at = now
        await db.commit()
    return user
