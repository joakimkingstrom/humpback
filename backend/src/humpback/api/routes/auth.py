"""Sign in with Plex (PIN flow), sign out, current user."""

from __future__ import annotations

import datetime as dt
import logging

import httpx
from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select, text

from humpback import achievements, origins
from humpback.api.deps import (
    CipherDep,
    DbDep,
    PlexTvDep,
    SettingsDep,
    SignerDep,
    UserDep,
)
from humpback.api.ratelimit import rate_limit
from humpback.api.schemas import (
    AccountIn,
    InviteStateOut,
    LoginIn,
    NewPasswordIn,
    PasswordIn,
    PinCheckOut,
    PinStartIn,
    PinStartOut,
    Preferences,
    ProfileOut,
    ProfileServer,
    SetupOut,
    UserOut,
)
from humpback.auth import invites, passwords, setup
from humpback.auth.access import AccessDecision, decide_access, decide_bootstrap
from humpback.auth.sessions import (
    PIN_COOKIE,
    SESSION_COOKIE,
    clear_session_cookie,
    create_session,
    delete_session,
    load_session,
    set_session_cookie,
)
from humpback.config import AccessMode
from humpback.db.instance import get_access_settings
from humpback.db.models import (
    Gig,
    Listen,
    PlexServer,
    Session,
    User,
    UserServer,
)
from humpback.plex.tv import PlexAccount, PlexError, PlexTvClient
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
    """Start signing in with Plex. While nobody has signed in, the setup code from the log
    is checked first; its hash goes along in the sign-in cookie for the claim."""
    setup_hash = ""
    if body and body.link:
        me = await _session_user(request, db, settings)
        if me is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
        if me.plex_account_id is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "This account has a Plex account")
        setup_hash = f"{LINK}{me.id}"
    elif not settings.plex_sign_in:
        raise HTTPException(
            status.HTTP_410_GONE,
            "Signing in with Plex has gone: sign in with your name and password.",
        )
    elif not await setup.is_claimed(db):
        if await setup.current_hash(db) is None:  # none made at start-up (e.g. no database yet)
            await setup.issue(db, settings.app_url)
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "A setup code has just been written to the web app's log. Enter it to continue.",
            )
        setup_hash = await setup.check(db, body.setup_code if body else None) or ""
        if not setup_hash:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "That isn't this Humpback's setup code. It's in the web app's log "
                "(docker compose logs frontend); the newest one counts.",
            )
    try:
        pin = await plex.create_pin()
    except (httpx.HTTPError, PlexError) as exc:
        log.warning("could not create Plex PIN: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach plex.tv") from exc
    response.set_cookie(
        PIN_COOKIE,
        signer.sign(f"{pin.id}:{setup_hash}" if setup_hash else str(pin.id)),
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
    pin_id, _, setup_hash = (value or "").partition(":")
    if not pin_id:
        return PinCheckOut(status="expired", detail="Sign-in timed out, please try again.")

    try:
        pin = await plex.check_pin(int(pin_id))
        if pin is None:
            response.delete_cookie(PIN_COOKIE, path="/api/auth")
            return PinCheckOut(status="expired", detail="Sign-in timed out, please try again.")
        if not pin.auth_token:
            return PinCheckOut(status="pending")
        token = pin.auth_token
        account = await plex.get_account(token)
        if setup_hash.startswith(LINK):
            response.delete_cookie(PIN_COOKIE, path="/api/auth")
            return await _link(request, db, cipher, settings, account, token, setup_hash)
        decision, user = await _admit(
            db, plex, account, token, settings.initial_admin, setup_hash or None
        )
    except (httpx.HTTPError, PlexError) as exc:
        log.warning("Plex sign-in failed: %s", exc)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach plex.tv") from exc

    response.delete_cookie(PIN_COOKIE, path="/api/auth")
    if not decision.allowed:
        await db.rollback()
        log.info("sign-in denied for Plex account %s", account.id)
        return PinCheckOut(status="denied", detail=decision.reason)

    now = dt.datetime.now(dt.UTC)
    if user is None:
        # A new account is offered the tour once (accounts from before it aren't).
        user = User(
            plex_account_id=account.id, plex_token_enc="", preferences={"tour_offered": False}
        )
        db.add(user)
    user.plex_uuid = account.uuid
    user.username = account.username
    user.email = account.email
    user.thumb_url = account.thumb
    user.plex_token_enc = cipher.encrypt(token, purpose="user.plex_token")
    user.is_admin = user.is_admin or decision.make_admin
    user.last_login_at = now
    if decision.make_admin:  # the first sign-in: the instance is claimed
        await setup.clear(db)
    await db.flush()
    session_token = await create_session(db, user, settings, request.headers.get("user-agent"))
    await db.commit()
    set_session_cookie(response, session_token, settings)
    log.info("user %s signed in (admin=%s)", user.id, user.is_admin)
    return PinCheckOut(status="ok", user=user_out(user))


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
            detail="That Plex account already has an account of its own here: "
            "sign in with Plex to use it.",
        )
    me.plex_account_id = account.id
    me.plex_uuid = account.uuid
    me.email = me.email or account.email
    me.thumb_url = me.thumb_url or account.thumb
    me.plex_token_enc = cipher.encrypt(token, purpose="user.plex_token")
    await db.commit()
    log.info("user %s connected a Plex account", me.id)
    return PinCheckOut(status="ok", user=user_out(me))


async def _admit(
    db: DbDep,
    plex: PlexTvClient,
    account: PlexAccount,
    token: str,
    initial_admin: str | None,
    setup_hash: str | None = None,
) -> tuple[AccessDecision, User | None]:
    await db.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": BOOTSTRAP_LOCK_ID})
    user = await db.scalar(select(User).where(User.plex_account_id == account.id))
    has_users = bool(await db.scalar(select(func.count()).select_from(User)))
    if not has_users:
        decision = decide_bootstrap(account, initial_admin)
        # The setup code entered when this sign-in started must still be the current one.
        current = await setup.current_hash(db)
        if decision.allowed and (not setup_hash or setup_hash != current):
            return AccessDecision(
                False,
                reason="Enter the setup code from the web app's log, then sign in again.",
            ), None
        return decision, None

    access = await get_access_settings(db)
    accessible: set[str] | None = None
    approved: set[str] = set()
    is_admin = bool(user and user.is_admin)
    if access.mode == AccessMode.SERVERS and not is_admin:
        approved = set(
            await db.scalars(
                select(PlexServer.machine_identifier).where(PlexServer.approved.is_(True))
            )
        )
        accessible = {r.client_identifier for r in await plex.get_servers(token)}
    decision = decide_access(
        account,
        is_admin=is_admin,
        mode=access.mode,
        allowlist=access.allowlist,
        approved_server_ids=approved,
        accessible_server_ids=accessible,
    )
    return decision, user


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
    "/setup/account", response_model=UserOut, dependencies=[rate_limit("setup-account", 10, 60)]
)
async def first_account(
    body: AccountIn, request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> UserOut:
    """While nobody has signed in: the admin's account, with a name and a password instead of
    plex.tv. Needs the setup code from the web app's log, as the Plex sign-in does."""
    await db.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": BOOTSTRAP_LOCK_ID})
    if await setup.is_claimed(db):
        raise HTTPException(status.HTTP_409_CONFLICT, "This Humpback already has its admin")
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
        preferences={"tour_offered": False},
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
        preferences={"tour_offered": False},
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


@router.put("/me/password", response_model=UserOut, dependencies=[rate_limit("password", 10, 60)])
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


@router.get("/me", response_model=UserOut)
async def me(user: UserDep) -> UserOut:
    return user_out(user)


@router.get("/me/profile", response_model=ProfileOut)
async def profile(db: DbDep, user: UserDep) -> ProfileOut:
    """The profile page: who you are here, and a few numbers."""
    servers = await db.scalars(
        select(UserServer).where(UserServer.user_id == user.id).order_by(UserServer.id)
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
        servers=[ProfileServer(name=us.server.name, is_owner=us.is_owner) for us in servers],
        scrobbles=listens[0],
        first_listen_at=listens[1],
        ratings=sum(rated.values()),
        rated_tracks=rated.get("track", 0),
        rated_albums=rated.get("album", 0),
        rated_artists=rated.get("artist", 0),
        gigs=gigs or 0,
    )


@router.put("/me/preferences", response_model=UserOut)
async def put_preferences(body: Preferences, db: DbDep, user: UserDep) -> UserOut:
    """Replace the signed-in user's preferences."""
    user.preferences = body.model_dump()
    await db.commit()
    return user_out(user)
