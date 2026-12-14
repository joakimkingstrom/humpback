"""Signing in with Cloudflare Access's own token (plan-2026-12-14-oidc, stage 1).

Behind Access, every request carries the token Access signed for the person
(`Cf-Access-Jwt-Assertion`, and the `CF_Authorization` cookie). It's checked against the
team's public keys (`/cdn-cgi/access/certs`, kept for an hour and fetched again for a key id
not seen): RS256, the team as issuer, the application's audience tag, not expired. PyJWT
does the checking.

A valid token names the person by Access's subject (and email). Once they've linked it to
their account (humpback.auth.identities), a request with no session gets one: one sign-in
for Access and Humpback. Reached around Cloudflare, there's no token and people sign in as
before. Someone who signs out isn't signed straight back in (humpback.auth.sessions'
`SIGNED_OUT`).
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
import jwt
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value

log = logging.getLogger(__name__)

KEY = "auth.access"
HEADER = "cf-access-jwt-assertion"
COOKIE = "CF_Authorization"
KEYS_FOR = 3600.0  # seconds the team's keys are kept
TOO_SOON = 30.0  # seconds before keys are fetched again for an unknown key id


@dataclass(frozen=True)
class Config:
    team: str  # https://<team>.cloudflareaccess.com: the issuer
    aud: str


@dataclass(frozen=True)
class Claimed:
    """Who a valid token names."""

    issuer: str
    subject: str
    email: str | None


def team_domain(value: str) -> str:
    """`myteam`, `myteam.cloudflareaccess.com` or its https address, as the issuer Access
    puts in its tokens. ValueError when it isn't one."""
    value = value.strip().rstrip("/")
    if not value:
        raise ValueError("Enter the team domain.")
    if "://" not in value:
        value = f"https://{value if '.' in value else f'{value}.cloudflareaccess.com'}"
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.path or parts.query:
        raise ValueError("The team domain is an https address, like myteam.cloudflareaccess.com.")
    return f"https://{parts.netloc.lower()}"


async def stored(db: AsyncSession) -> dict[str, Any]:
    found = await get_instance_value(db, KEY)
    return found if isinstance(found, dict) else {}


async def config(db: AsyncSession, settings: Settings) -> Config | None:
    """Access as set in the app, else in `.env`. None: not set up."""
    kept = await stored(db)
    team = kept.get("team") or settings.access_team_domain
    aud = kept.get("aud") or settings.access_aud
    if not team or not aud:
        return None
    try:
        return Config(team_domain(str(team)), str(aud).strip())
    except ValueError:
        return None


async def set_config(db: AsyncSession, team: str | None, aud: str | None) -> None:
    """Set (or, with neither, clear) the app's Access settings. The caller commits.
    ValueError for a team domain that isn't one."""
    if not team and not aud:
        await put_instance_value(db, KEY, {})
        return
    if not team or not aud:
        raise ValueError("Both the team domain and the audience tag are needed.")
    await put_instance_value(db, KEY, {"team": team_domain(team), "aud": aud.strip()})


class Keys:
    """Public keys for checking tokens, by the address they're published at (a JWKS: Access's
    team certs, an OpenID provider's `jwks_uri`), kept for an hour."""

    def __init__(self) -> None:
        self._sets: dict[str, tuple[float, jwt.PyJWKSet]] = {}
        self._lock = asyncio.Lock()

    async def key(self, http: httpx.AsyncClient, url: str, kid: str) -> Any:
        now = time.monotonic()
        kept = self._sets.get(url)
        fresh = kept is not None and now - kept[0] < KEYS_FOR
        if kept is not None and fresh:
            found = self._find(kept[1], kid)
            if found is not None or now - kept[0] < TOO_SOON:
                return found
        async with self._lock:
            got = await http.get(url, timeout=10.0, follow_redirects=False)
            got.raise_for_status()
            keys = jwt.PyJWKSet.from_dict(got.json())
            self._sets[url] = (time.monotonic(), keys)
        return self._find(keys, kid)

    @staticmethod
    def _find(keys: jwt.PyJWKSet, kid: str) -> Any:
        for one in keys.keys:
            if one.key_id == kid:
                return one.key
        return None

    def clear(self) -> None:
        self._sets.clear()


keys = Keys()


def token_of(request: Request) -> str | None:
    return request.headers.get(HEADER) or request.cookies.get(COOKIE) or None


async def claimed(
    request: Request, db: AsyncSession, settings: Settings, http: httpx.AsyncClient
) -> Claimed | None:
    """Who the request's Access token names, when there's one and it checks out."""
    token = token_of(request)
    if not token:
        return None
    found = await config(db, settings)
    if found is None:
        return None
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        if not isinstance(kid, str):
            return None
        key = await keys.key(http, f"{found.team}/cdn-cgi/access/certs", kid)
        if key is None:
            return None
        said = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=found.aud,
            issuer=found.team,
            options={"require": ["exp", "iss", "aud", "sub"]},
            leeway=30,
        )
    except (jwt.PyJWTError, httpx.HTTPError, ValueError) as exc:
        log.info("A Cloudflare Access token didn't check out: %s", exc)
        return None
    subject = said.get("sub")
    if not isinstance(subject, str) or not subject:  # (a service token names nobody)
        return None
    email = said.get("email")
    return Claimed(found.team, subject[:255], email[:320] if isinstance(email, str) else None)
