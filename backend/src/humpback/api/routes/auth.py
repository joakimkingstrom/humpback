"""Sign in with Plex (PIN flow), sign out, current user."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select, text

from humpback import achievements, origins, profile_pictures
from humpback.api.deps import (
    CipherDep,
    DbDep,
    NotDemo,
    PlexTvDep,
    SettingsDep,
    SignerDep,
    UserDep,
)
from humpback.api.ratelimit import rate_limit
from humpback.api.schemas import (
    AccountIn,
    AppSignInCodeOut,
    AppSignInIn,
    AppSignInRedeemIn,
    InviteStateOut,
    LoginIn,
    NewPasswordIn,
    PasswordIn,
    PinCheckOut,
    PinStartIn,
    PinStartOut,
    Preferences,
    ProfileLibrary,
    ProfileOut,
    SetupOut,
    SignedInOut,
    UserOut,
)
from humpback.artwork.images import ImageError
from humpback.auth import access, app_sign_in, invites, passwords, setup
from humpback.auth.sessions import (
    KEY_LENGTH,
    PIN_COOKIE,
    SESSION_COOKIE,
    clear_session_cookie,
    create_session,
    delete_session,
    device_name,
    load_session,
    session_key,
    set_session_cookie,
)
from humpback.db.models import (
    Gig,
    LibraryConnection,
    Listen,
    Session,
    User,
)
from humpback.errors import LibraryError
from humpback.plex.tv import PlexAccount
from humpback.security.crypto import hash_session_token

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])

PIN_MAX_AGE = 15 * 60
# Serialises first-user bootstrap so two simultaneous sign-ins can't both become admin.
BOOTSTRAP_LOCK_ID = 0x524F414449  # "ROADI"


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        thumb_url=user.thumb_url,
        is_admin=user.is_admin,
        has_password=user.password_hash is not None,
        plex=user.plex_account_id is not None,
        preferences=load_preferences(user),
    )


def load_preferences(user: User) -> Preferences:
    """The stored preferences, dropping any that are no longer valid."""
    stored = user.preferences or {}
    valid = {}
    for name in Preferences.model_fields:
        if name in stored:
            try:
                Preferences.model_validate({name: stored[name]})
            except ValueError:
                continue
            valid[name] = stored[name]
    return Preferences.model_validate(valid)


@router.get("/setup", response_model=SetupOut)
async def setup_state(db: DbDep) -> SetupOut:
    """Whether the instance is claimed yet (if not, sign-in asks for the setup code)."""
    return SetupOut(claimed=await setup.is_claimed(db))


@router.post("/plex/pin", response_model=PinStartOut, dependencies=[rate_limit("pin", 10, 60)])
async def start_plex_pin(
    request: Request,
    response: Response,
    db: DbDep,
    plex: PlexTvDep,
    signer: SignerDep,
    settings: SettingsDep,
    body: PinStartIn | None = None,
) -> PinStartOut:
    """Start connecting a Plex account to the account that's signed in (for bringing a Plex
    library over): Plex asks them to approve, and the check below attaches it."""
    me = await _session_user(request, db, settings)
    if me is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    if me.plex_account_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This account has a Plex account")
    marked = f"{LINK}{me.id}"
    try:
        pin = await plex.create_pin()
    except (httpx.HTTPError, LibraryError) as exc:
        log.warning("could not create Plex PIN: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach plex.tv") from exc
    response.set_cookie(
        PIN_COOKIE,
        signer.sign(f"{pin.id}:{marked}"),
        max_age=PIN_MAX_AGE,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/api/auth",
    )
    # Back to the address they're on (APP_URL, or another it's opened at: Tailscale).
    back = origins.base_url(request, settings)
    callback = f"{back}/login/callback" + ("?in=app" if body and body.in_browser else "")
    return PinStartOut(auth_url=plex.auth_url(pin, callback))


@router.post(
    "/plex/check", response_model=PinCheckOut, dependencies=[rate_limit("pin-check", 120, 60)]
)
async def check_plex_pin(
    request: Request,
    response: Response,
    db: DbDep,
    plex: PlexTvDep,
    signer: SignerDep,
    cipher: CipherDep,
    settings: SettingsDep,
) -> PinCheckOut:
    signed = request.cookies.get(PIN_COOKIE)
    value = signer.unsign(signed, max_age=PIN_MAX_AGE) if signed else None
    pin_id, _, marked = (value or "").partition(":")
    if not pin_id:
        return PinCheckOut(status="expired", detail="That took too long. Try again.")

    try:
        pin = await plex.check_pin(int(pin_id))
        if pin is None:
            response.delete_cookie(PIN_COOKIE, path="/api/auth")
            return PinCheckOut(status="expired", detail="That took too long. Try again.")
        if not pin.auth_token:
            return PinCheckOut(status="pending")
        token = pin.auth_token
        account = await plex.get_account(token)
        response.delete_cookie(PIN_COOKIE, path="/api/auth")
        return await _link(request, db, cipher, settings, account, token, marked)
    except (httpx.HTTPError, LibraryError) as exc:
        log.warning("connecting a Plex account failed: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach plex.tv") from exc


LINK = "link-"


async def _session_user(request: Request, db: DbDep, settings: SettingsDep) -> User | None:
    token = request.cookies.get(SESSION_COOKIE)
    loaded = await load_session(db, token, settings) if token else None
    return loaded[0].user if loaded else None


async def _link(
    request: Request,
    db: DbDep,
    cipher: CipherDep,
    settings: SettingsDep,
    account: PlexAccount,
    token: str,
    marked: str,
) -> PinCheckOut:
    """Attach the Plex account that approved to the account that asked (one with a name and
    a password, and no Plex yet), so its Plex servers can be connected. The account keeps its
    name; nobody is signed in or out."""
    me = await _session_user(request, db, settings)
    if me is None or marked != f"{LINK}{me.id}":
        return PinCheckOut(status="expired", detail="Sign in again, then connect Plex.")
    taken = await db.scalar(select(User.id).where(User.plex_account_id == account.id))
    if taken is not None and taken != me.id:
        return PinCheckOut(
            status="denied",
            detail="That Plex account is connected to another account here.",
        )
    me.plex_account_id = account.id
    me.plex_uuid = account.uuid
    me.email = me.email or account.email
    me.thumb_url = me.thumb_url or account.thumb
    me.plex_token_enc = cipher.encrypt(token, purpose="user.plex_token")
    await db.commit()
    log.info("user %s connected a Plex account", me.id)
    return PinCheckOut(status="ok", user=user_out(me))


# --- accounts of Humpback's own: a name and a password ---------------------------------

NO_MATCH = "That name and password don't match"


async def _named(db: DbDep, name: str) -> list[User]:
    return list(await db.scalars(select(User).where(func.lower(User.username) == name.lower())))


async def _signed_in(
    request: Request, response: Response, db: DbDep, settings: SettingsDep, user: User
) -> UserOut:
    user.last_login_at = dt.datetime.now(dt.UTC)
    await db.flush()
    token = await create_session(db, user, settings, request.headers.get("user-agent"))
    await db.commit()
    set_session_cookie(response, token, settings)
    log.info("user %s signed in (admin=%s)", user.id, user.is_admin)
    return user_out(user)


@router.post("/login", response_model=UserOut, dependencies=[rate_limit("login", 20, 60)])
async def login(
    body: LoginIn, request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> UserOut:
    """Sign in with a name and a password. Tries are limited for each address, and for each
    name whoever asks."""
    limiter = request.app.state.rate_limiter
    if not limiter.hit("login-name", body.username.lower()[:255], limit=10, window=300):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many tries. Wait a while.")
    found = [u for u in await _named(db, body.username) if u.password_hash]
    user = found[0] if len(found) == 1 else None
    if not await passwords.matches(body.password, user.password_hash if user else None):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, NO_MATCH)
    assert user is not None
    return await _signed_in(request, response, db, settings, user)


@router.post(
    "/app-sign-in",
    response_model=AppSignInCodeOut,
    dependencies=[rate_limit("app-sign-in", 10, 60)],
)
async def sign_the_app_in(
    body: AppSignInIn, request: Request, db: DbDep, user: UserDep
) -> AppSignInCodeOut:
    """Yes, in a browser, to signing an app in as whoever's signed in here: a code for the app
    that sent this challenge (humpback.auth.app_sign_in). Behind Cloudflare Access, the iPhone
    app also asks for Access's token, since it can't use the browser's cookie: the one this
    browser came with, so the app gets through Access as the same person."""
    code = await app_sign_in.issue(db, user, body.challenge)
    return AppSignInCodeOut(code=code, access=access.token_of(request) if body.access else None)


@router.post(
    "/app-sign-in/redeem",
    response_model=UserOut,
    dependencies=[rate_limit("app-sign-in-redeem", 20, 60)],
)
async def app_signed_in(
    body: AppSignInRedeemIn,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
) -> UserOut:
    """The desktop app swaps a code from the browser, and its secret, for a session."""
    user = await app_sign_in.redeem(db, body.code, body.secret)
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "That sign-in has run out. Sign in again."
        )
    return await _signed_in(request, response, db, settings, user)


@router.post(
    "/setup/account", response_model=UserOut, dependencies=[rate_limit("setup-account", 10, 60)]
)
async def first_account(
    body: AccountIn, request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> UserOut:
    """While nobody has signed in: the admin's account. Needs the setup code from the web
    app's log."""
    await db.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": BOOTSTRAP_LOCK_ID})
    if await setup.is_claimed(db):
        raise HTTPException(status.HTTP_409_CONFLICT, "This Humpback already has its admin")
    if await setup.current_hash(db) is None:  # none made at start-up (e.g. no database yet)
        await setup.issue(db, settings.app_url)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A setup code has just been written to the web app's log. Enter it to continue.",
        )
    if await setup.check(db, body.setup_code) is None:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "That isn't this Humpback's setup code. It's in the web app's log "
            "(docker compose logs frontend); the newest one counts.",
        )
    wanted = settings.initial_admin
    if wanted and wanted.lower() != body.username.lower():
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "This instance is waiting for its admin to sign in."
        )
    user = User(
        username=body.username,
        plex_token_enc="",
        password_hash=await passwords.hashed(body.password),
        is_admin=True,
        preferences={"tour_offered": False, "get_started": {"step": None, "done": False}},
    )
    db.add(user)
    await setup.clear(db)
    return await _signed_in(request, response, db, settings, user)


@router.get("/invite/{token}", response_model=InviteStateOut)
async def invite_state(token: str, db: DbDep) -> InviteStateOut:
    """What an invite link is for. 404 once it's used, run out or never was."""
    invite = await invites.usable(db, token)
    if invite is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link has been used or has run out")
    if invite.for_user_id is None:
        return InviteStateOut(kind="account")
    user = await db.get(User, invite.for_user_id)
    return InviteStateOut(kind="reset", username=user.username if user else None)


@router.post(
    "/invite/{token}/account",
    response_model=UserOut,
    dependencies=[rate_limit("invite", 20, 60)],
)
async def accept_invite(
    token: str,
    body: AccountIn,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
) -> UserOut:
    """A new account from an invite link, signed in."""
    invite = await invites.usable(db, token, change=True)
    if invite is None or invite.for_user_id is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link has been used or has run out")
    if await _named(db, body.username):
        raise HTTPException(status.HTTP_409_CONFLICT, "That name is taken")
    user = User(
        username=body.username,
        plex_token_enc="",
        password_hash=await passwords.hashed(body.password),
        preferences={"tour_offered": False, "get_started": {"step": None, "done": False}},
    )
    db.add(user)
    await db.flush()
    invite.used_at, invite.used_by = dt.datetime.now(dt.UTC), user.id
    return await _signed_in(request, response, db, settings, user)


@router.post(
    "/invite/{token}/password",
    response_model=UserOut,
    dependencies=[rate_limit("invite", 20, 60)],
)
async def reset_password(
    token: str,
    body: NewPasswordIn,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
) -> UserOut:
    """A new password from a reset link: every session of the account ends, and this one
    starts."""
    invite = await invites.usable(db, token, change=True)
    user = await db.get(User, invite.for_user_id) if invite and invite.for_user_id else None
    if invite is None or user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link has been used or has run out")
    if any(u.id != user.id and u.password_hash for u in await _named(db, user.username)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone else signs in with that name")
    user.password_hash = await passwords.hashed(body.password)
    invite.used_at, invite.used_by = dt.datetime.now(dt.UTC), user.id
    await db.execute(delete(Session).where(Session.user_id == user.id))
    return await _signed_in(request, response, db, settings, user)


@router.put(
    "/me/password", response_model=UserOut, dependencies=[NotDemo, rate_limit("password", 10, 60)]
)
async def set_password(body: PasswordIn, request: Request, db: DbDep, user: UserDep) -> UserOut:
    """Set a password (to sign in with the name, without plex.tv), or change it: the one in
    use is asked for. The account's other sessions end."""
    if user.password_hash and not await passwords.matches(body.current or "", user.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That isn't your password")
    if any(u.id != user.id and u.password_hash for u in await _named(db, user.username)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone else signs in with that name")
    user.password_hash = await passwords.hashed(body.new)
    here = hash_session_token(request.cookies.get(SESSION_COOKIE) or "")
    await db.execute(delete(Session).where(Session.user_id == user.id, Session.id != here))
    await db.commit()
    return user_out(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, db: DbDep, settings: SettingsDep) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await delete_session(db, token)
        await db.commit()
    clear_session_cookie(response, settings)


@router.get("/sessions", response_model=list[SignedInOut])
async def signed_in_where(request: Request, db: DbDep, user: UserDep) -> list[SignedInOut]:
    """Where this account is signed in: every browser and app with a session, the one in
    use first, then the most recently used."""
    here = hash_session_token(request.cookies.get(SESSION_COOKIE) or "")
    now = dt.datetime.now(dt.UTC)
    sessions = (
        await db.scalars(
            select(Session)
            .where(Session.user_id == user.id, Session.expires_at > now)
            .order_by(Session.last_seen_at.desc())
        )
    ).all()
    out = [
        SignedInOut(
            key=session_key(s.id),
            device=device_name(s.user_agent),
            signed_in_at=s.created_at,
            last_used_at=s.last_seen_at,
            current=s.id == here,
        )
        for s in sessions
    ]
    return sorted(out, key=lambda s: not s.current)


@router.delete("/sessions/{key}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[NotDemo])
async def sign_out_there(key: str, request: Request, db: DbDep, user: UserDep) -> None:
    """Sign one of this account's other browsers or apps out. The one in use signs out
    with /logout."""
    if len(key) != KEY_LENGTH:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not signed in there")
    here = hash_session_token(request.cookies.get(SESSION_COOKIE) or "")
    if session_key(here) == key:
        raise HTTPException(status.HTTP_409_CONFLICT, "Sign out of this one from the menu")
    gone = await db.execute(
        delete(Session).where(
            Session.user_id == user.id,
            func.substr(Session.id, 1, KEY_LENGTH) == key,
        )
    )
    if not getattr(gone, "rowcount", 0):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not signed in there")
    await db.commit()


@router.get("/me", response_model=UserOut)
async def me(user: UserDep) -> UserOut:
    return user_out(user)


@router.get("/me/profile", response_model=ProfileOut)
async def profile(db: DbDep, user: UserDep) -> ProfileOut:
    """The profile page: who you are here, and a few numbers."""
    servers = await db.scalars(
        select(LibraryConnection)
        .where(LibraryConnection.user_id == user.id)
        .order_by(LibraryConnection.id)
    )
    listens = (
        await db.execute(
            select(func.count(), func.min(Listen.listened_at)).where(
                Listen.user_id == user.id, Listen.duplicate_of.is_(None)
            )
        )
    ).one()
    rated = await achievements.rated(db, user.id)
    gigs = await db.scalar(select(func.count()).where(Gig.user_id == user.id))
    return ProfileOut(
        username=user.username,
        email=user.email,
        thumb_url=user.thumb_url,
        is_admin=user.is_admin,
        joined_at=user.created_at,
        servers=[ProfileLibrary(name=conn.server.name, is_owner=conn.is_owner) for conn in servers],
        scrobbles=listens[0],
        first_listen_at=listens[1],
        ratings=sum(rated.values()),
        rated_tracks=rated.get("track", 0),
        rated_albums=rated.get("album", 0),
        rated_artists=rated.get("artist", 0),
        gigs=gigs or 0,
    )


@router.post(
    "/me/picture",
    response_model=UserOut,
    dependencies=[NotDemo, rate_limit("profile-picture", 20, 60)],
    openapi_extra={"requestBody": {"content": {"application/octet-stream": {}}, "required": True}},
)
async def put_picture(request: Request, db: DbDep, user: UserDep, settings: SettingsDep) -> UserOut:
    """Upload a profile picture (the raw image bytes as the request body). The middle of it
    is kept, square; it replaces the picture there was."""
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > profile_pictures.MAX_UPLOAD:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Images can be up to 15 MB.")
    try:
        version = await asyncio.to_thread(
            profile_pictures.keep, settings.data_dir, user.id, bytes(raw)
        )
    except ImageError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That isn't an image Humpback can read."
        ) from exc
    user.thumb_url = profile_pictures.url(user.id, version)
    await db.commit()
    return user_out(user)


@router.delete("/me/picture", response_model=UserOut, dependencies=[NotDemo])
async def delete_picture(db: DbDep, user: UserDep, settings: SettingsDep) -> UserOut:
    """Take the profile picture away; the first letter of the name is shown instead."""
    await asyncio.to_thread(profile_pictures.remove, settings.data_dir, user.id)
    user.thumb_url = None
    await db.commit()
    return user_out(user)


@router.get("/users/{user_id}/picture", response_class=FileResponse)
async def get_picture(user_id: int, user: UserDep, settings: SettingsDep) -> FileResponse:
    """Somebody's profile picture (square, a JPEG or a PNG), for anyone signed in."""
    file = profile_pictures.path(settings.data_dir, user_id)
    if file is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
    return FileResponse(
        file,
        media_type=profile_pictures.KINDS[file.suffix],
        headers={"Cache-Control": "private, max-age=31536000"},
    )


@router.put("/me/preferences", response_model=UserOut)
async def put_preferences(body: Preferences, db: DbDep, user: UserDep) -> UserOut:
    """Replace the signed-in user's preferences."""
    user.preferences = body.model_dump()
    await db.commit()
    return user_out(user)
