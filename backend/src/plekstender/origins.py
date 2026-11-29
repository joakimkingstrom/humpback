"""The addresses Plekstender is opened at: APP_URL's, EXTRA_ORIGINS, and the Tailscale one once
it's known (added while the web app runs, and kept for its next start).

Requests that change something must come from one of them (the CSRF middleware), and sign-in
with Plex and Last.fm comes back to the one the person is on, if it's one of them.
"""

from __future__ import annotations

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
