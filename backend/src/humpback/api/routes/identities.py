"""Signing in from outside (plan-2026-12-14-oidc): Cloudflare Access's token, its settings
(admins), and the identities each person has linked to their account."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete

from humpback.api.deps import (
    AdminDep,
    CipherDep,
    DbDep,
    HttpDep,
    SettingsDep,
    UserDep,
    through_access,
)
from humpback.api.ratelimit import rate_limit
from humpback.auth import access, identities, oidc
from humpback.db.models import UserIdentity

router = APIRouter(prefix="/api/auth", tags=["auth"])


class AccessStateOut(BaseModel):
    """For the sign-in page: whether Cloudflare Access is set up, and whom this browser's
    token names, when it names someone with an account here."""

    set_up: bool
    email: str | None = Field(
        default=None, description="Who can continue without signing in (linked here)."
    )


class AccessSettingsOut(BaseModel):
    team: str | None = Field(description="The team domain in use (the app's, else .env's).")
    aud: str | None = Field(description="The application's audience tag in use.")
    from_env: bool = Field(description="Set in .env, not in the app.")
    here: str | None = Field(
        default=None,
        description="Whom this request's Access token names, when it checks out: to see the "
        "settings work.",
    )


class AccessSettingsIn(BaseModel):
    team: str | None = Field(default=None, max_length=255)
    aud: str | None = Field(default=None, max_length=255)


class IdentityOut(BaseModel):
    id: int
    kind: str = Field(description="access (Cloudflare Access), or oidc.")
    name: str | None = Field(
        default=None, description="The provider's name, when it's the one set up here."
    )
    issuer: str
    email: str | None
    created_at: dt.datetime
    last_used_at: dt.datetime | None


class IdentitiesOut(BaseModel):
    linked: list[IdentityOut]
    access: str | None = Field(
        default=None,
        description="This browser came through Cloudflare Access as this person (their "
        "email), not linked here yet: it can be.",
    )
    oidc: str | None = Field(
        default=None,
        description="The OpenID provider set up here, by name: a sign-in with it can be linked "
        "(GET /api/auth/oidc/start?link=true).",
    )


@router.get("/access", response_model=AccessStateOut)
async def access_state(
    request: Request, db: DbDep, settings: SettingsDep, http: HttpDep
) -> AccessStateOut:
    """Whether this browser can continue as the person Access signed in."""
    if await access.config(db, settings) is None:
        return AccessStateOut(set_up=False)
    claimed = await access.claimed(request, db, settings, http)
    user = await identities.user_of_access(db, claimed) if claimed else None
    await db.rollback()  # (looking, not using)
    if claimed is None or user is None:
        return AccessStateOut(set_up=True)
    return AccessStateOut(set_up=True, email=claimed.email or user.username or "you")


@router.post(
    "/access/sign-in",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[rate_limit("access", 20, 60)],
)
async def access_sign_in(
    request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> None:
    """Continue as the person Access signed in (after signing out here, say)."""
    from humpback.auth.sessions import SIGNED_OUT

    request.cookies.pop(SIGNED_OUT, None)  # (asked for: the marker doesn't stop it)
    if await through_access(request, response, db, settings) is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Cloudflare Access didn't sign you in.")


async def _settings_out(
    request: Request, db: DbDep, settings: SettingsDep, http: HttpDep
) -> AccessSettingsOut:
    kept = await access.stored(db)
    found = await access.config(db, settings)
    claimed = await access.claimed(request, db, settings, http) if found else None
    return AccessSettingsOut(
        team=found.team if found else None,
        aud=found.aud if found else None,
        from_env=found is not None and not kept.get("team"),
        here=(claimed.email or claimed.subject) if claimed else None,
    )


@router.get("/access/settings", response_model=AccessSettingsOut)
async def access_settings(
    request: Request, db: DbDep, settings: SettingsDep, http: HttpDep, _: AdminDep
) -> AccessSettingsOut:
    """Cloudflare Access as set up here."""
    return await _settings_out(request, db, settings, http)


@router.put("/access/settings", response_model=AccessSettingsOut)
async def set_access_settings(
    body: AccessSettingsIn,
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    _: AdminDep,
) -> AccessSettingsOut:
    """Set Access's team domain and audience tag (neither: back to .env's, if any)."""
    try:
        await access.set_config(db, body.team, body.aud)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await db.commit()
    access.keys.clear()
    return await _settings_out(request, db, settings, http)


async def _mine(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    user: UserDep,
    cipher: CipherDep,
) -> IdentitiesOut:
    linked = await identities.of(db, user)
    claimed = await access.claimed(request, db, settings, http)
    offer = None
    # (Not when it's linked already: as it is, or through the same team's OpenID provider.)
    if claimed and not any(
        (i.issuer == claimed.issuer and i.subject == claimed.subject)
        or identities.same_cloudflare_person(i, claimed)
        for i in linked
    ):
        offer = claimed.email or claimed.subject
    team = (await access.config(db, settings) or access.Config("", "")).team
    provider = await oidc.config(db, settings, cipher)

    def named(issuer: str) -> str | None:
        same = provider is not None and issuer.rstrip("/") == provider.issuer.rstrip("/")
        return provider.name if same and provider else None

    return IdentitiesOut(
        linked=[
            IdentityOut(
                id=i.id,
                kind="access" if i.issuer == team else "oidc",
                name="Cloudflare Access" if i.issuer == team else named(i.issuer),
                issuer=i.issuer,
                email=i.email,
                created_at=i.created_at,
                last_used_at=i.last_used_at,
            )
            for i in linked
        ],
        access=offer,
        oidc=provider.name if provider else None,
    )


@router.get("/me/identities", response_model=IdentitiesOut)
async def my_identities(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    user: UserDep,
    cipher: CipherDep,
) -> IdentitiesOut:
    """The sign-ins from outside linked to your account, and one this browser could link."""
    return await _mine(request, db, settings, http, user, cipher)


@router.post("/me/identities/access", response_model=IdentitiesOut)
async def link_access(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    user: UserDep,
    cipher: CipherDep,
) -> IdentitiesOut:
    """Link the Cloudflare Access sign-in this browser came through to your account."""
    claimed = await access.claimed(request, db, settings, http)
    if claimed is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This page didn't come through Cloudflare Access."
        )
    try:
        await identities.link(db, user, claimed)
    except identities.Taken as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "That sign-in is linked to another account here."
        ) from exc
    await db.commit()
    return await _mine(request, db, settings, http, user, cipher)


@router.delete("/me/identities/{identity_id}", response_model=IdentitiesOut)
async def unlink(
    identity_id: int,
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    user: UserDep,
    cipher: CipherDep,
) -> IdentitiesOut:
    """Unlink a sign-in from outside: it no longer signs you in."""
    gone = await db.execute(
        delete(UserIdentity).where(UserIdentity.id == identity_id, UserIdentity.user_id == user.id)
    )
    if not getattr(gone, "rowcount", 0):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such sign-in")
    await db.commit()
    return await _mine(request, db, settings, http, user, cipher)
