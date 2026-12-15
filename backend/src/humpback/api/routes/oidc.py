"""Signing in with an OpenID Connect provider (humpback.auth.oidc): the button on the sign-in
page, the way there and back, linking from the Account page, and the settings (admins)."""

from __future__ import annotations

import datetime as dt
import logging
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from humpback.api.deps import AdminDep, CipherDep, DbDep, HttpDep, SettingsDep
from humpback.api.ratelimit import rate_limit
from humpback.auth import identities, oidc
from humpback.auth.sessions import SESSION_COOKIE, create_session, load_session, set_session_cookie
from humpback.config import Settings

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth/oidc", tags=["auth"])

ACCOUNT = "/settings/you/account"


class OidcStateOut(BaseModel):
    """For the sign-in page: whether a provider is set up, and the name on its button."""

    set_up: bool
    name: str | None = None
    auto: bool = Field(
        default=False, description="Send people straight to the provider (unless ?local)."
    )


class OidcSettingsOut(BaseModel):
    issuer: str | None = Field(description="The provider's issuer in use (the app's, else .env's).")
    client_id: str | None
    has_secret: bool = Field(description="A client secret is kept (never shown).")
    name: str | None = Field(description="The name on the button.")
    auto: bool = Field(description="The sign-in page sends people straight to the provider.")
    from_env: bool = Field(description="Set in .env, not in the app.")
    redirect_uri: str = Field(description="The address to give the provider for Humpback.")


class OidcSettingsIn(BaseModel):
    issuer: str | None = Field(default=None, max_length=500)
    client_id: str | None = Field(default=None, max_length=255)
    client_secret: str | None = Field(
        default=None, max_length=1000, description="Left out: the one kept stays."
    )
    name: str | None = Field(default=None, max_length=60)
    auto: bool = False


@router.get("", response_model=OidcStateOut)
async def oidc_state(db: DbDep, settings: SettingsDep, cipher: CipherDep) -> OidcStateOut:
    found = await oidc.config(db, settings, cipher)
    if found is None:
        return OidcStateOut(set_up=False)
    return OidcStateOut(set_up=True, name=found.name, auto=found.auto)


def _back(settings: Settings, where: str, **query: str) -> RedirectResponse:
    tail = f"?{urlencode(query)}" if query else ""
    return RedirectResponse(f"{settings.app_url}{where}{tail}", status.HTTP_303_SEE_OTHER)


def _cookie(response: RedirectResponse, settings: Settings, value: str | None) -> None:
    if value is None:
        response.delete_cookie(
            oidc.COOKIE, path=oidc.CALLBACK, httponly=True, secure=settings.secure_cookies,
            samesite="lax",
        )  # fmt: skip
        return
    response.set_cookie(
        oidc.COOKIE, value, max_age=oidc.STATE_FOR, path=oidc.CALLBACK, httponly=True,
        secure=settings.secure_cookies, samesite="lax",
    )  # fmt: skip


@router.get(
    "/start",
    response_class=RedirectResponse,
    status_code=status.HTTP_303_SEE_OTHER,
    dependencies=[rate_limit("oidc", 30, 60)],
)
async def oidc_start(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    link: bool = False,
    after: Annotated[str, Query(max_length=500)] = "/",
) -> RedirectResponse:
    """Off to the provider: to sign in, or (`link`, signed in) to link its sign-in to your
    account. Comes back to the sign-in page, or the Account page, with what went wrong."""
    failed = ACCOUNT if link else "/login"
    found = await oidc.config(db, settings, cipher)
    if found is None:
        return _back(settings, failed, oidc="off")
    user_id = None
    if link:
        token = request.cookies.get(SESSION_COOKIE)
        loaded = await load_session(db, token, settings) if token else None
        if loaded is None:
            return _back(settings, "/login")
        user_id = loaded[0].user_id
        await db.commit()
    safe = after if after.startswith("/") and not after.startswith("//") else "/"
    try:
        started = await oidc.start(
            http, settings, cipher, found, link_user=user_id, after=ACCOUNT if link else safe
        )
    except oidc.OidcError as exc:
        log.info("Signing in with %s didn't start: %s", found.name, exc)
        return _back(settings, failed, oidc="failed")
    response = RedirectResponse(started.url, status.HTTP_303_SEE_OTHER)
    _cookie(response, settings, started.cookie)
    return response


@router.get(
    "/callback",
    response_class=RedirectResponse,
    status_code=status.HTTP_303_SEE_OTHER,
    dependencies=[rate_limit("oidc", 30, 60)],
)
async def oidc_callback(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    code: Annotated[str | None, Query(max_length=2000)] = None,
    state: Annotated[str | None, Query(max_length=200)] = None,
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> RedirectResponse:
    """Back from the provider (the address it's given): signed in, or linked."""
    cookie = request.cookies.get(oidc.COOKIE)
    found = await oidc.config(db, settings, cipher)
    try:
        if found is None:
            raise oidc.OidcError("Signing in with a provider has been turned off.")
        if error:
            raise oidc.OidcError("The provider didn't sign you in.")
        back = await oidc.finish(
            http, settings, cipher, found, cookie=cookie, state=state, code=code
        )
    except oidc.OidcError as exc:
        # (Only a code goes back: the page has its own words for it.)
        log.info("Signing in with a provider didn't work: %s", exc)
        response = _back(settings, "/login", oidc="failed")
        _cookie(response, settings, None)
        return response
    linking = back.link_user is not None
    if linking:
        token = request.cookies.get(SESSION_COOKIE)
        loaded = await load_session(db, token, settings) if token else None
        if loaded is None or loaded[0].user_id != back.link_user:
            response = _back(settings, "/login")
        else:
            try:
                await identities.link(db, loaded[0].user, back.claimed)
                await db.commit()
                response = _back(settings, ACCOUNT, oidc="linked")
            except identities.Taken:
                await db.rollback()
                response = _back(settings, ACCOUNT, oidc="taken")
        _cookie(response, settings, None)
        return response
    user = await identities.user_of(db, back.claimed)
    if user is None:
        await db.rollback()
        response = _back(settings, "/login", oidc="unlinked")
        _cookie(response, settings, None)
        return response
    user.last_login_at = dt.datetime.now(dt.UTC)
    session = await create_session(db, user, settings, request.headers.get("user-agent"))
    await db.commit()
    response = _back(settings, back.after)
    set_session_cookie(response, session, settings)
    _cookie(response, settings, None)
    return response


async def _settings_out(db: DbDep, settings: SettingsDep, cipher: CipherDep) -> OidcSettingsOut:
    kept = await oidc.stored(db)
    found = await oidc.config(db, settings, cipher)
    return OidcSettingsOut(
        issuer=found.issuer if found else kept.get("issuer"),
        client_id=found.client_id if found else kept.get("client_id"),
        has_secret=bool(found) or bool(kept.get("client_secret_enc")),
        name=found.name if found else kept.get("name"),
        auto=found.auto if found else bool(kept.get("auto")),
        from_env=found is not None and not kept.get("issuer"),
        redirect_uri=oidc.redirect_uri(settings),
    )


@router.get("/settings", response_model=OidcSettingsOut)
async def oidc_settings(
    db: DbDep, settings: SettingsDep, cipher: CipherDep, _: AdminDep
) -> OidcSettingsOut:
    """The provider as set up here."""
    return await _settings_out(db, settings, cipher)


@router.put("/settings", response_model=OidcSettingsOut)
async def set_oidc_settings(
    body: OidcSettingsIn,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    _: AdminDep,
) -> OidcSettingsOut:
    """Set the provider (no issuer: back to .env's, if any). Its configuration is fetched
    first, so a provider that can't be reached isn't saved."""
    if body.issuer:
        try:
            await oidc.provider(http, oidc.issuer_address(body.issuer), fresh=True)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        except oidc.OidcError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    try:
        await oidc.set_config(
            db, cipher, issuer=body.issuer, client_id=body.client_id,
            client_secret=body.client_secret, name=body.name, auto=body.auto,
        )  # fmt: skip
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await db.commit()
    oidc.forget()
    return await _settings_out(db, settings, cipher)
