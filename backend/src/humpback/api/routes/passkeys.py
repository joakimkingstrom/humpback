"""Passkeys: signing in with a fingerprint, a face or a security key instead of a password.

A passkey is a key pair the person's device (or password manager) keeps; Humpback has the
public half. Signing in, the device signs a challenge made for this one try, and nobody types
anything: the passkey says whose it is. The checking is py_webauthn's.

A passkey belongs to the address it was made at (its "relying party" is that address's host),
so one made at the home address isn't offered at the Tailscale one: a browser rule, not ours.
Each is kept with the host it's for. Browsers only do this on https (or localhost).

The challenge of a try is carried in a signed cookie, good for five minutes, and is used
once: the cookie goes with the answer.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import logging
from typing import Any
from urllib.parse import urlsplit

import webauthn
from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from humpback import origins
from humpback.api.deps import DbDep, NotDemo, SettingsDep, SignerDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.auth import _signed_in
from humpback.api.schemas import PasskeyAnswer, PasskeyOut, UserOut
from humpback.config import Settings
from humpback.db.models import Passkey, User

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth/passkeys", tags=["auth"])

COOKIE = "humpback_passkey"
MAX_AGE = 5 * 60
MAX_EACH = 20  # passkeys one account can have


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _where(request: Request, settings: Settings) -> tuple[str, str]:
    """(the address the person is on, its host): what a passkey made or used now is for."""
    origin = origins.origin_of(origins.base_url(request, settings)) or settings.app_origin
    return origin, urlsplit(origin).hostname or ""


def _ask(
    response: Response, signer: Any, settings: Settings, kind: str, options: Any
) -> dict[str, Any]:
    """The options for the browser, with their challenge kept in the cookie."""
    response.set_cookie(
        COOKIE,
        signer.sign(f"{kind}:{_b64(options.challenge)}"),
        max_age=MAX_AGE,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/api/auth",
    )
    asked: dict[str, Any] = json.loads(webauthn.options_to_json(options))
    return asked


def _challenge(request: Request, response: Response, signer: Any, kind: str) -> bytes:
    """The challenge this answer is to (once: the cookie goes)."""
    signed = request.cookies.get(COOKIE)
    value = signer.unsign(signed, max_age=MAX_AGE) if signed else None
    response.delete_cookie(COOKIE, path="/api/auth")
    found, _, challenge = (value or "").partition(":")
    if found != kind or not challenge:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That took too long. Try again.")
    return _unb64(challenge)


def _out(key: Passkey) -> PasskeyOut:
    return PasskeyOut(
        id=key.id,
        name=key.name,
        host=key.rp_id,
        created_at=key.created_at,
        last_used_at=key.last_used_at,
    )


@router.get("", response_model=list[PasskeyOut])
async def mine(db: DbDep, user: UserDep) -> list[PasskeyOut]:
    rows = await db.scalars(
        select(Passkey).where(Passkey.user_id == user.id).order_by(Passkey.created_at)
    )
    return [_out(key) for key in rows]


@router.post("/new/options", dependencies=[NotDemo])
async def new_options(
    request: Request,
    response: Response,
    db: DbDep,
    user: UserDep,
    signer: SignerDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    """What the browser needs to make a passkey for this account, at this address."""
    _, host = _where(request, settings)
    have = list(await db.scalars(select(Passkey).where(Passkey.user_id == user.id)))
    if len(have) >= MAX_EACH:
        raise HTTPException(status.HTTP_409_CONFLICT, "That's as many passkeys as one account has")
    options = webauthn.generate_registration_options(
        rp_id=host,
        rp_name="Humpback",
        user_name=user.username,
        user_id=f"user-{user.id}".encode(),
        # (One the device can offer by itself, so signing in needs no name typed.)
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=key.credential_id) for key in have if key.rp_id == host
        ],
    )
    return _ask(response, signer, settings, "new", options)


@router.post("/new", response_model=PasskeyOut, dependencies=[NotDemo])
async def new(
    body: PasskeyAnswer,
    request: Request,
    response: Response,
    db: DbDep,
    user: UserDep,
    signer: SignerDep,
    settings: SettingsDep,
) -> PasskeyOut:
    """Keep the passkey the browser made."""
    origin, host = _where(request, settings)
    challenge = _challenge(request, response, signer, "new")
    try:
        made = webauthn.verify_registration_response(
            credential=body.credential,
            expected_challenge=challenge,
            expected_rp_id=host,
            expected_origin=origin,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
        log.info("a passkey for user %s couldn't be kept: %s", user.id, exc)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That passkey couldn't be read") from exc
    if await db.scalar(select(Passkey.id).where(Passkey.credential_id == made.credential_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "That passkey is already kept")
    key = Passkey(
        user_id=user.id,
        credential_id=made.credential_id,
        public_key=made.credential_public_key,
        sign_count=made.sign_count,
        rp_id=host,
        name=(body.name or "").strip()[:60] or "Passkey",
    )
    db.add(key)
    await db.commit()
    await db.refresh(key)
    return _out(key)


@router.delete("/{passkey_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[NotDemo])
async def remove(passkey_id: int, db: DbDep, user: UserDep) -> None:
    key = await db.get(Passkey, passkey_id)
    if key is not None and key.user_id == user.id:
        await db.delete(key)
        await db.commit()


@router.post("/login/options", dependencies=[rate_limit("passkey", 30, 60)])
async def login_options(
    request: Request, response: Response, signer: SignerDep, settings: SettingsDep
) -> dict[str, Any]:
    """What the browser needs to sign in with a passkey: whichever the device has for this
    address (no name asked, so nothing here says who has one)."""
    _, host = _where(request, settings)
    options = webauthn.generate_authentication_options(
        rp_id=host, user_verification=UserVerificationRequirement.PREFERRED
    )
    return _ask(response, signer, settings, "login", options)


@router.post("/login", response_model=UserOut, dependencies=[rate_limit("passkey", 30, 60)])
async def login(
    body: PasskeyAnswer,
    request: Request,
    response: Response,
    db: DbDep,
    signer: SignerDep,
    settings: SettingsDep,
) -> UserOut:
    origin, host = _where(request, settings)
    challenge = _challenge(request, response, signer, "login")
    refused = HTTPException(status.HTTP_401_UNAUTHORIZED, "That passkey isn't one of this site's")
    try:
        credential_id = _unb64(str(body.credential.get("rawId") or body.credential.get("id")))
    except ValueError as exc:
        raise refused from exc
    key = await db.scalar(
        select(Passkey).where(Passkey.credential_id == credential_id).with_for_update()
    )
    if key is None or key.rp_id != host:
        raise refused
    try:
        checked = webauthn.verify_authentication_response(
            credential=body.credential,
            expected_challenge=challenge,
            expected_rp_id=host,
            expected_origin=origin,
            credential_public_key=key.public_key,
            credential_current_sign_count=key.sign_count,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
        log.info("passkey sign-in refused for user %s: %s", key.user_id, exc)
        raise refused from exc
    user = await db.get(User, key.user_id)
    if user is None:
        raise refused
    key.sign_count = checked.new_sign_count
    key.last_used_at = dt.datetime.now(dt.UTC)
    return await _signed_in(request, response, db, settings, user)
