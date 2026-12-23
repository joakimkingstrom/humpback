"""Shared FastAPI dependencies."""

from __future__ import annotations

import datetime as dt
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import api_tokens
from humpback.auth.sessions import SESSION_COOKIE, load_session, set_session_cookie
from humpback.config import Settings, get_settings, is_demo
from humpback.db import get_db
from humpback.db.models import User
from humpback.plex.tv import PlexTvClient
from humpback.security.crypto import Signer, TokenCipher, token_cipher

SettingsDep = Annotated[Settings, Depends(get_settings)]
# The session closes when the handler returns, before the response is sent: a track being
# streamed (minutes) or a slow download doesn't keep a database connection. So nothing that
# runs while the response is sent (a streamed body, a background task) may use it: those
# open their own (`get_sessionmaker`).
DbDep = Annotated[AsyncSession, Depends(get_db, scope="function")]


def get_http(request: Request) -> httpx.AsyncClient:
    client: httpx.AsyncClient = request.app.state.http
    return client


def get_stream_http(request: Request) -> httpx.AsyncClient:
    client: httpx.AsyncClient = request.app.state.stream_http
    return client


HttpDep = Annotated[httpx.AsyncClient, Depends(get_http)]
# For files fetched from Plex for as long as they play: connections of their own, so that
# many people listening can't use up the ones every other call to Plex needs.
StreamHttpDep = Annotated[httpx.AsyncClient, Depends(get_stream_http)]


def get_cipher(settings: SettingsDep) -> TokenCipher:
    return token_cipher(settings)


def get_signer(settings: SettingsDep) -> Signer:
    return Signer(settings.derive_key("cookie-signing"))


def get_plex_tv(settings: SettingsDep, http: HttpDep) -> PlexTvClient:
    return PlexTvClient(settings, http)


CipherDep = Annotated[TokenCipher, Depends(get_cipher)]
SignerDep = Annotated[Signer, Depends(get_signer)]
PlexTvDep = Annotated[PlexTvClient, Depends(get_plex_tv)]


async def through_access(
    request: Request, response: Response, db: AsyncSession, settings: Settings
) -> User | None:
    """With no session: the person Cloudflare Access's token names, when they've linked it
    to their account and haven't signed out since, signed in (humpback.auth.access)."""
    from humpback.auth import access, identities
    from humpback.auth.sessions import SIGNED_OUT, create_session

    if request.cookies.get(SIGNED_OUT) or not access.token_of(request):
        return None
    claimed = await access.claimed(request, db, settings, get_http(request))
    user = await identities.user_of_access(db, claimed) if claimed else None
    if user is None:
        return None
    user.last_login_at = dt.datetime.now(dt.UTC)
    token = await create_session(db, user, settings, request.headers.get("user-agent"))
    await db.commit()
    set_session_cookie(response, token, settings)
    return user


async def current_user(
    request: Request, response: Response, db: DbDep, settings: SettingsDep
) -> User:
    # An API token, when one is sent: it alone, never with the session cookie beside it
    # (humpback.api_tokens).
    if (sent := api_tokens.bearer(request)) is not None:
        return await api_tokens.user_of(db, request, sent)
    token = request.cookies.get(SESSION_COOKIE)
    loaded = await load_session(db, token, settings) if token else None
    if loaded is None:
        user = await through_access(request, response, db, settings)
        if user is not None:
            return user
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Session expired" if token else "Not signed in"
        )
    session, renewed = loaded
    if renewed and token:
        set_session_cookie(response, token, settings)
    return session.user


UserDep = Annotated[User, Depends(current_user)]


async def require_admin(user: UserDep) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only")
    return user


AdminDep = Annotated[User, Depends(require_admin)]


async def not_demo(user: UserDep, settings: SettingsDep) -> User:
    """Refuses changes to how a shared demo account signs in (DEMO_USERS), so nobody can
    lock the others out: its password, passkeys, sessions, tokens and the like."""
    if is_demo(settings, user.username):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That can't be changed on the demo account.")
    return user


NotDemo = Depends(not_demo)
