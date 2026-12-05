"""The addresses Plekstender is opened at: APP_URL's, EXTRA_ORIGINS, and the Tailscale one once
it's known (added while the web app runs, and kept for its next start).

Requests that change something must come from one of them (the CSRF middleware), and sign-in
with Plex and Last.fm comes back to the one the person is on, if it's one of them.
"""

from __future__ import annotations

import time
from urllib.parse import urlsplit

from fastapi import Request

from plekstender.config import Settings

_added: set[str] = set()


def origin_of(url: str) -> str | None:
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def add(url: str) -> None:
    """Let requests from another address through (the Tailscale one)."""
    if origin := origin_of(url):
        _added.add(origin)


def forget() -> None:
    _added.clear()


_asked = 0.0
ASK_EVERY = 5.0  # seconds, at most, between two looks in the database for it


async def learnt(origin: str) -> bool:
    """Whether `origin` is the Tailscale address after all. It's learnt by whichever web
    process served the admin's Tailscale page, and kept in the database: that's where the
    other processes find it, the first time a request comes from it."""
    global _asked
    if time.monotonic() - _asked < ASK_EVERY:
        return False
    _asked = time.monotonic()
    from plekstender.db import get_sessionmaker
    from plekstender.db.instance import get_tailscale_url

    try:
        async with get_sessionmaker()() as db:
            url = await get_tailscale_url(db)
    except Exception:  # (the database is away: it stays unknown)
        return False
    if url:
        add(url)
    return origin.lower() in _added


def allowed(settings: Settings) -> set[str]:
    return {settings.app_origin.lower(), *settings.extra_origin_list, *_added}


def base_url(request: Request, settings: Settings) -> str:
    """Where to send people back to: the address they're on, if Plekstender is opened there,
    else APP_URL."""
    # A page's request carries Origin; a link followed (Last.fm's) only Referer.
    origin = (
        request.headers.get("origin")
        or origin_of(request.headers.get("referer") or "")
        or origin_of(str(request.base_url))
        or ""
    )
    if origin.lower() in allowed(settings) and origin.lower() != settings.app_origin.lower():
        return origin.rstrip("/")
    return settings.app_url
