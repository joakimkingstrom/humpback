"""Signing in with an OpenID Connect provider (plan-2026-12-14-oidc, stage 2): Authentik,
Keycloak, Pocket ID and the like.

The provider is found by its issuer (`/.well-known/openid-configuration`, kept for an
hour). Signing in is the authorization code flow with PKCE and a nonce: `start` sends the
browser to the provider with what it needs kept in a short-lived encrypted cookie, and the
provider sends it back to `<APP_URL>/api/auth/oidc/callback`, where the code is exchanged
for an ID token, checked against the provider's keys (PyJWT: the issuer, Humpback's client
as audience, not expired, the nonce sent).

As with Cloudflare Access (humpback.auth.access), a provider's sign-in never makes a user:
it signs in the person who linked it to their account (humpback.auth.identities), and
linking goes through the same flow, started while signed in.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

import httpx
import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.auth.access import Claimed, Keys
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.security.crypto import DecryptionError, TokenCipher

log = logging.getLogger(__name__)

KEY = "auth.oidc"
SECRET_PURPOSE = "auth.oidc.client_secret"  # noqa: S105 (what it's encrypted for)
STATE_PURPOSE = "auth.oidc.state"
COOKIE = "humpback_oidc"
CALLBACK = "/api/auth/oidc/callback"
STATE_FOR = 600  # seconds a sign-in may take at the provider
FOUND_FOR = 3600.0  # seconds a provider's configuration is kept
SCOPES = "openid email profile"
# Signatures an ID token may have: the provider's keys, never the client secret.
ALGORITHMS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512")


class OidcError(Exception):
    """Something about the provider or a sign-in that didn't work out: said to the person."""


@dataclass(frozen=True)
class Config:
    issuer: str
    client_id: str
    client_secret: str
    name: str
    # The sign-in page sends people straight to the provider.
    auto: bool = False


def issuer_address(value: str) -> str:
    """An issuer as typed, made into the address discovery starts from. ValueError when it
    isn't an http(s) address."""
    value = value.strip().rstrip("/")
    if not value:
        raise ValueError("Enter the provider's issuer address.")
    if "://" not in value:
        value = f"https://{value}"
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.query:
        raise ValueError(
            "The issuer is an address, like https://auth.example.com/application/o/humpback."
        )
    return value


def _named(name: str | None, issuer: str) -> str:
    return (name or "").strip()[:60] or (urlsplit(issuer).hostname or "your provider")


async def stored(db: AsyncSession) -> dict[str, Any]:
    found = await get_instance_value(db, KEY)
    return found if isinstance(found, dict) else {}


async def config(db: AsyncSession, settings: Settings, cipher: TokenCipher) -> Config | None:
    """The provider as set in the app, else in `.env`. None: not set up."""
    kept = await stored(db)
    if kept.get("issuer"):
        try:
            secret = cipher.decrypt(
                str(kept.get("client_secret_enc") or ""), purpose=SECRET_PURPOSE
            )
        except DecryptionError:
            return None
        issuer, client_id, name = (
            str(kept["issuer"]),
            str(kept.get("client_id") or ""),
            kept.get("name"),
        )
        auto = bool(kept.get("auto"))
    else:
        if not settings.oidc_issuer or not settings.oidc_client_secret:
            return None
        issuer, client_id, name = (
            settings.oidc_issuer,
            settings.oidc_client_id or "",
            settings.oidc_name,
        )
        secret = settings.oidc_client_secret.get_secret_value()
        auto = settings.oidc_auto
    if not client_id or not secret:
        return None
    try:
        return Config(issuer_address(issuer), client_id.strip(), secret, _named(name, issuer), auto)
    except ValueError:
        return None


async def set_config(
    db: AsyncSession,
    cipher: TokenCipher,
    *,
    issuer: str | None,
    client_id: str | None,
    client_secret: str | None,
    name: str | None,
    auto: bool = False,
) -> None:
    """Set (or, with no issuer, clear) the app's provider. `auto`: the sign-in page sends
    people straight to it. A secret left out keeps the one
    kept. The caller commits. ValueError for what isn't complete."""
    if not issuer:
        await put_instance_value(db, KEY, {})
        return
    kept = await stored(db)
    secret_enc = (
        cipher.encrypt(client_secret, purpose=SECRET_PURPOSE)
        if client_secret
        else kept.get("client_secret_enc")
    )
    if not client_id or not secret_enc:
        raise ValueError("The client ID and the client secret are both needed.")
    await put_instance_value(
        db,
        KEY,
        {
            "issuer": issuer_address(issuer),
            "client_id": client_id.strip(),
            "client_secret_enc": secret_enc,
            "name": (name or "").strip()[:60] or None,
            "auto": auto,
        },
    )


# --- the provider ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Provider:
    issuer: str  # as the provider names itself (its tokens' `iss`)
    authorize: str
    token: str
    jwks: str
    algorithms: tuple[str, ...]
    basic: bool  # the client secret sent as HTTP Basic (else in the form)


_found: dict[str, tuple[float, Provider]] = {}
_lock = asyncio.Lock()
keys = Keys()


def _https_or_same(url: Any, issuer: str) -> str:
    """An endpoint from the configuration: an address on the same scheme as the issuer."""
    if not isinstance(url, str):
        raise OidcError("The provider's configuration is missing an address.")
    parts = urlsplit(url)
    if parts.scheme not in ("https", urlsplit(issuer).scheme) or not parts.hostname:
        raise OidcError("The provider's configuration has an address that isn't one.")
    return url


async def provider(http: httpx.AsyncClient, issuer: str, *, fresh: bool = False) -> Provider:
    """The provider's configuration, from discovery. OidcError when it can't be had."""
    now = time.monotonic()
    kept = _found.get(issuer)
    if kept is not None and not fresh and now - kept[0] < FOUND_FOR:
        return kept[1]
    async with _lock:
        try:
            got = await http.get(
                f"{issuer}/.well-known/openid-configuration", timeout=10.0, follow_redirects=False
            )
            got.raise_for_status()
            said = got.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise OidcError(f"The provider at {issuer} couldn't be reached.") from exc
        if not isinstance(said, dict):
            raise OidcError("The provider's configuration isn't one.")
        named = said.get("issuer")
        if not isinstance(named, str) or named.rstrip("/") != issuer.rstrip("/"):
            raise OidcError("The provider names itself by another issuer than the one set.")
        algs = said.get("id_token_signing_alg_values_supported") or ["RS256"]
        usable = tuple(a for a in algs if a in ALGORITHMS) if isinstance(algs, list) else ()
        if not usable:
            raise OidcError("The provider signs its tokens in a way Humpback doesn't accept.")
        methods = said.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
        found = Provider(
            issuer=named,
            authorize=_https_or_same(said.get("authorization_endpoint"), issuer),
            token=_https_or_same(said.get("token_endpoint"), issuer),
            jwks=_https_or_same(said.get("jwks_uri"), issuer),
            algorithms=usable,
            basic="client_secret_basic" in methods or "client_secret_post" not in methods,
        )
        _found[issuer] = (time.monotonic(), found)
        return found


def forget() -> None:
    """The providers and keys kept: gone (the settings changed)."""
    _found.clear()
    keys.clear()


# --- signing in ----------------------------------------------------------------------------


def redirect_uri(settings: Settings) -> str:
    return f"{settings.app_url}{CALLBACK}"


@dataclass(frozen=True)
class Started:
    url: str  # where the browser goes
    cookie: str  # what it carries back


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


async def start(
    http: httpx.AsyncClient,
    settings: Settings,
    cipher: TokenCipher,
    found: Config,
    *,
    link_user: int | None,
    after: str,
) -> Started:
    """Where to send the browser to sign in (or, with `link_user`, to link the sign-in to
    that user), and the cookie it brings back."""
    at = await provider(http, found.issuer)
    state, nonce, verifier = (secrets.token_urlsafe(24), secrets.token_urlsafe(24),
                              secrets.token_urlsafe(48))  # fmt: skip
    kept = {"state": state, "nonce": nonce, "verifier": verifier, "link": link_user,
            "after": after, "until": int(time.time()) + STATE_FOR}  # fmt: skip
    query = urlencode(
        {
            "response_type": "code",
            "client_id": found.client_id,
            "redirect_uri": redirect_uri(settings),
            "scope": SCOPES,
            "state": state,
            "nonce": nonce,
            "code_challenge": _challenge(verifier),
            "code_challenge_method": "S256",
        }
    )
    join = "&" if "?" in at.authorize else "?"
    return Started(
        f"{at.authorize}{join}{query}",
        cipher.encrypt(json.dumps(kept, separators=(",", ":")), purpose=STATE_PURPOSE),
    )


@dataclass(frozen=True)
class Back:
    claimed: Claimed
    link_user: int | None
    after: str


def _kept(cipher: TokenCipher, cookie: str | None) -> dict[str, Any]:
    if not cookie:
        raise OidcError("The sign-in took too long, or started in another browser. Try again.")
    try:
        kept = json.loads(cipher.decrypt(cookie, purpose=STATE_PURPOSE))
    except (DecryptionError, ValueError) as exc:
        raise OidcError("The sign-in couldn't be read. Try again.") from exc
    if not isinstance(kept, dict) or int(kept.get("until") or 0) < time.time():
        raise OidcError("The sign-in took too long. Try again.")
    return kept


async def finish(
    http: httpx.AsyncClient,
    settings: Settings,
    cipher: TokenCipher,
    found: Config,
    *,
    cookie: str | None,
    state: str | None,
    code: str | None,
) -> Back:
    """The person the provider signed in, from what it sent the browser back with. OidcError
    when anything doesn't check out."""
    kept = _kept(cipher, cookie)
    if not state or not secrets.compare_digest(str(kept.get("state")), state):
        raise OidcError("The sign-in doesn't match the one started here. Try again.")
    if not code:
        raise OidcError("The provider didn't sign you in.")
    at = await provider(http, found.issuer)
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri(settings),
        "code_verifier": str(kept.get("verifier")),
    }
    auth: httpx.Auth | httpx._client.UseClientDefault = httpx.USE_CLIENT_DEFAULT
    if at.basic:  # (RFC 6749 2.3.1: each part form-encoded first)
        auth = httpx.BasicAuth(quote(found.client_id, safe=""), quote(found.client_secret, safe=""))
    else:
        form |= {"client_id": found.client_id, "client_secret": found.client_secret}
    try:
        got = await http.post(
            at.token, data=form, auth=auth, timeout=15.0, follow_redirects=False,
            headers={"accept": "application/json"},
        )  # fmt: skip
        said = got.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise OidcError("The provider couldn't be reached to finish signing in.") from exc
    token = said.get("id_token") if isinstance(said, dict) else None
    if got.status_code != 200 or not isinstance(token, str):
        log.info("The OpenID provider refused the code: %s %s", got.status_code, str(said)[:200])
        raise OidcError("The provider didn't finish the sign-in.")
    claims = await _checked(http, at, found, token, str(kept.get("nonce")))
    email = claims.get("email")
    link = kept.get("link")
    after = kept.get("after")
    return Back(
        Claimed(
            at.issuer, str(claims["sub"])[:255], email[:320] if isinstance(email, str) else None
        ),
        link if isinstance(link, int) else None,
        after
        if isinstance(after, str) and after.startswith("/") and not after.startswith("//")
        else "/",
    )


async def _checked(
    http: httpx.AsyncClient, at: Provider, found: Config, token: str, nonce: str
) -> dict[str, Any]:
    try:
        header = jwt.get_unverified_header(token)
        alg, kid = header.get("alg"), header.get("kid")
        if alg not in at.algorithms:
            raise OidcError("The provider's token is signed in a way Humpback doesn't accept.")
        key = await keys.key(http, at.jwks, kid if isinstance(kid, str) else "")
        if key is None and not isinstance(kid, str):  # one key, named by nothing
            kept = await _only_key(http, at.jwks)
            key = kept
        if key is None:
            raise OidcError("The provider's token is signed by a key it doesn't publish.")
        claims: dict[str, Any] = jwt.decode(
            token,
            key,
            algorithms=[alg],
            audience=found.client_id,
            issuer=at.issuer,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            leeway=60,
        )
    except (jwt.PyJWTError, httpx.HTTPError, ValueError) as exc:
        log.info("An OpenID ID token didn't check out: %s", exc)
        raise OidcError("The provider's answer didn't check out.") from exc
    if not secrets.compare_digest(str(claims.get("nonce") or ""), nonce):
        raise OidcError("The provider's answer wasn't for this sign-in.")
    azp = claims.get("azp")
    if azp is not None and azp != found.client_id:
        raise OidcError("The provider's answer was for another application.")
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise OidcError("The provider's answer names nobody.")
    return claims


async def _only_key(http: httpx.AsyncClient, url: str) -> Any:
    """A provider that publishes a single key and names it by no id."""
    try:
        got = await http.get(url, timeout=10.0, follow_redirects=False)
        got.raise_for_status()
        found = jwt.PyJWKSet.from_dict(got.json()).keys
    except httpx.HTTPError, ValueError, jwt.PyJWTError:
        return None
    return found[0].key if len(found) == 1 else None
