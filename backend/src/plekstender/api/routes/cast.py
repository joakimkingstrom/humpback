"""Casting (plekstender.casting): the admin's Cast app, a song's links for a Chromecast, and
the two routes a Chromecast uses without logging in (a song, its cover), by signed token."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import Response as RawResponse
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from plekstender import casting, sharing
from plekstender.api.deps import AdminDep, CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from plekstender.api.ratelimit import rate_limit
from plekstender.api.routes.player import AUDIO_TYPES, stream_file
from plekstender.api.routes.previews import visible_track
from plekstender.api.routes.servers import get_user_server, server_client
from plekstender.db.models import Album, Track, User, UserServer
from plekstender.plex.tv import PlexError

router = APIRouter(prefix="/api", tags=["cast"])
public_router = APIRouter(
    prefix="/api/cast",
    tags=["cast"],
    dependencies=[rate_limit("cast-public", limit=600, window=60)],
)


class CastOut(BaseModel):
    app_id: str | None = Field(description="Plekstender's own receiver (None: Google's default).")
    receivers: list[str] = Field(
        description="The receiver's address at each of the app's https addresses (to register)."
    )


class CastMediaIn(BaseModel):
    rating_key: int


class CastMediaOut(BaseModel):
    url: str = Field(description="The song, for the Chromecast (a signed link, for 12 hours).")
    cover: str | None
    content_type: str


@router.get("/cast", response_model=CastOut)
async def get_cast(db: DbDep, _: UserDep, settings: SettingsDep) -> CastOut:
    s = await casting.get_settings(db)
    return CastOut(
        app_id=s.app_id,
        receivers=[a + casting.RECEIVER_PATH for a in sharing.link_addresses(settings)],
    )


@router.put("/admin/cast", response_model=CastOut)
async def put_cast(
    body: casting.CastSettings, db: DbDep, _: AdminDep, settings: SettingsDep
) -> CastOut:
    await casting.set_settings(db, body)
    await db.commit()
    return CastOut(
        app_id=body.app_id,
        receivers=[a + casting.RECEIVER_PATH for a in sharing.link_addresses(settings)],
    )


@router.post("/servers/{server_id}/cast/media", response_model=CastMediaOut)
async def cast_media(
    server_id: int,
    body: CastMediaIn,
    request: Request,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
) -> CastMediaOut:
    """A song's links for a Chromecast, at the address the app was opened at (the Chromecast
    fetches them itself, so that address has to be one it can reach)."""
    us = await get_user_server(db, user, server_id)
    track = await visible_track(db, user, us, body.rating_key)
    token = casting.sign(settings, us.id, track.rating_key)
    base = str(request.base_url).rstrip("/")
    album = (
        await db.get(Album, (us.server_id, track.album_rating_key))
        if track.album_rating_key
        else None
    )
    suffix = (track.part_key or "").rsplit(".", 1)[-1].lower()
    return CastMediaOut(
        url=f"{base}/api/cast/s/{token}",
        cover=f"{base}/api/cast/c/{token}" if (album and album.thumb) or track.thumb else None,
        content_type=AUDIO_TYPES.get(suffix, "audio/mpeg"),
    )


async def _song(db: DbDep, settings: SettingsDep, token: str) -> tuple[UserServer, User, Track]:
    found = casting.verify(settings, token)
    gone = HTTPException(status.HTTP_404_NOT_FOUND, "This link doesn't work any more")
    if found is None:
        raise gone
    us = await db.get(UserServer, found[0])
    user = await db.get(User, us.user_id) if us else None
    if us is None or user is None:
        raise gone
    return us, user, await visible_track(db, user, us, found[1])


@public_router.get("/s/{token}", response_class=StreamingResponse)
async def cast_stream(
    token: str,
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> StreamingResponse:
    """The song, for a Chromecast, in ranges."""
    us, _, track = await _song(db, settings, token)
    resp = await stream_file(
        server_client(us, cipher, settings, http), track, request.headers.get("range"), None
    )
    resp.headers.update({"X-Robots-Tag": "noindex, nofollow", "Access-Control-Allow-Origin": "*"})
    return resp


@public_router.get(
    "/c/{token}",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {}},
)
async def cast_cover(
    token: str,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    size: Annotated[int, Query(ge=64, le=1600)] = 1200,
) -> RawResponse:
    """The song's cover, for a Chromecast."""
    us, _, track = await _song(db, settings, token)
    album = (
        await db.get(Album, (us.server_id, track.album_rating_key))
        if track.album_rating_key
        else None
    )
    thumb = (album.thumb if album else None) or track.thumb
    if not thumb:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No cover")
    try:
        body, media_type = await server_client(us, cipher, settings, http).photo(thumb, size)
    except PlexError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No cover") from exc
    return RawResponse(
        body,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=3600", "Access-Control-Allow-Origin": "*"},
    )
