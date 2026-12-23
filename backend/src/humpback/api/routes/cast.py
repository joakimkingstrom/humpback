"""Casting (humpback.casting): the admin's Cast app, a song's links for a Chromecast, and
the routes a Chromecast uses without logging in (a song, its cover; a game's pictures and
clips), by signed token."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.responses import Response as RawResponse
from pydantic import BaseModel, Field, StringConstraints

from humpback import casting, sharing
from humpback.api.deps import (
    AdminDep,
    CipherDep,
    DbDep,
    HttpDep,
    SettingsDep,
    StreamHttpDep,
    UserDep,
)
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import connection_client, get_connection, playing_client
from humpback.api.routes.library.base import IMAGE_PATH
from humpback.api.routes.library.images import library_picture
from humpback.api.routes.player import AUDIO_TYPES, serve_file, stream_file
from humpback.api.routes.previews import load_clip, preview_out, visible_track
from humpback.config import Settings
from humpback.db import release
from humpback.db.models import Album, Artist, LibraryConnection, Track, User
from humpback.errors import LibraryError
from humpback.player import screen
from humpback.player.transcode import TranscodeError
from humpback.server_stats.playing import metered

router = APIRouter(prefix="/api", tags=["cast"])
public_router = APIRouter(
    prefix="/api/cast",
    tags=["cast"],
    dependencies=[rate_limit("cast-public", limit=600, window=60)],
)


class CastOut(BaseModel):
    app_id: str | None = Field(description="The receiver app to start (None: Google's default).")
    receiver: casting.Receiver = Field(description="Whose receiver is chosen.")
    own_app_id: str | None = Field(description="The admin's own app, if they registered one.")
    hosted: str = Field(description="The receiver at plekstender.com's address.")
    hosted_ready: bool = Field(description="plekstender.com's receiver is registered with Google.")
    receivers: list[str] = Field(
        description="This app's own receiver at each of its https addresses (to register)."
    )


class CastMediaIn(BaseModel):
    item_key: int


class CastMediaOut(BaseModel):
    url: str = Field(description="The song, for the Chromecast (a signed link, for 12 hours).")
    cover: str | None
    content_type: str


@router.get("/cast", response_model=CastOut)
async def get_cast(db: DbDep, _: UserDep, settings: SettingsDep) -> CastOut:
    return _out(await casting.get_settings(db), settings)


def _out(s: casting.CastSettings, settings: Settings) -> CastOut:
    return CastOut(
        app_id=s.effective_app_id(),
        receiver=s.receiver,
        own_app_id=s.app_id,
        hosted=casting.HOSTED_RECEIVER,
        hosted_ready=casting.HOSTED_APP_ID is not None,
        receivers=[a + casting.RECEIVER_PATH for a in sharing.link_addresses(settings)],
    )


@router.put("/admin/cast", response_model=CastOut)
async def put_cast(
    body: casting.CastSettings, db: DbDep, _: AdminDep, settings: SettingsDep
) -> CastOut:
    if body.receiver == "own" and not body.app_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Your own receiver needs its application ID."
        )
    await casting.set_settings(db, body)
    await db.commit()
    return _out(body, settings)


@router.post("/libraries/{library_id}/cast/media", response_model=CastMediaOut)
async def cast_media(
    library_id: int,
    body: CastMediaIn,
    request: Request,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
) -> CastMediaOut:
    """A song's links for a Chromecast, at the address the app was opened at (the Chromecast
    fetches them itself, so that address has to be one it can reach)."""
    conn = await get_connection(db, user, library_id)
    track = await visible_track(db, user, conn, body.item_key)
    token = casting.sign(settings, conn.id, track.item_key)
    base = str(request.base_url).rstrip("/")
    album = (
        await db.get(Album, (conn.library_id, track.album_item_key))
        if track.album_item_key
        else None
    )
    suffix = (track.part_key or "").rsplit(".", 1)[-1].lower()
    return CastMediaOut(
        url=f"{base}/api/cast/s/{token}",
        cover=f"{base}/api/cast/c/{token}" if (album and album.thumb) or track.thumb else None,
        content_type=AUDIO_TYPES.get(suffix, "audio/mpeg"),
    )


async def _song(
    db: DbDep, settings: SettingsDep, token: str
) -> tuple[LibraryConnection, User, Track]:
    found = casting.verify(settings, token)
    gone = HTTPException(status.HTTP_404_NOT_FOUND, "This link doesn't work any more")
    if found is None:
        raise gone
    conn = await db.get(LibraryConnection, found[0])
    user = await db.get(User, conn.user_id) if conn else None
    if conn is None or user is None:
        raise gone
    return conn, user, await visible_track(db, user, conn, found[1])


@public_router.get("/s/{token}", response_class=StreamingResponse)
async def cast_stream(
    token: str,
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: StreamHttpDep,
    cipher: CipherDep,
) -> StreamingResponse:
    """The song, for a Chromecast, in ranges."""
    conn, user, track = await _song(db, settings, token)
    await release(db)
    resp = await stream_file(
        playing_client(conn, cipher, settings, http), track, request.headers.get("range"), None
    )
    resp.body_iterator = metered(resp.body_iterator, user.id)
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
    conn, _, track = await _song(db, settings, token)
    album = (
        await db.get(Album, (conn.library_id, track.album_item_key))
        if track.album_item_key
        else None
    )
    thumb = (album.thumb if album else None) or track.thumb
    if not thumb:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No cover")
    try:
        body, media_type = await connection_client(conn, cipher, settings, http).photo(thumb, size)
    except LibraryError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No cover") from exc
    return RawResponse(
        body,
        media_type=media_type,
        headers={"Cache-Control": "private, max-age=3600", "Access-Control-Allow-Origin": "*"},
    )


# --- AirPlay to an Apple TV: the now-playing screen ------------------------------------------


class AirPlayOut(BaseModel):
    base: str = Field(
        description="Where a track's screen is: {base}/{item_key}.mp4 (?l=1 for a lossless "
        "file), for 12 hours, at the address the app was opened at."
    )


@router.post("/libraries/{library_id}/airplay", response_model=AirPlayOut)
async def airplay_grant(
    library_id: int, request: Request, db: DbDep, user: UserDep, settings: SettingsDep
) -> AirPlayOut:
    """A key for the Apple TV to fetch the person's tracks as now-playing screens with."""
    conn = await get_connection(db, user, library_id)
    base = str(request.base_url).rstrip("/")
    return AirPlayOut(base=f"{base}/api/cast/tv/{casting.sign_grant(settings, conn.id)}")


@public_router.get("/tv/{grant}/{item_key}.mp4", response_class=StreamingResponse)
async def airplay_screen(
    grant: str,
    item_key: int,
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    http: StreamHttpDep,
    cipher: CipherDep,
    lossless: Annotated[bool, Query(alias="l")] = False,
) -> StreamingResponse:
    """A track as a still now-playing video, for an Apple TV, in ranges."""
    found = casting.verify_grant(settings, grant)
    conn = await db.get(LibraryConnection, found) if found is not None else None
    user = await db.get(User, conn.user_id) if conn else None
    if conn is None or user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link doesn't work any more")
    track = await visible_track(db, user, conn, item_key)
    album = (
        await db.get(Album, (conn.library_id, track.album_item_key))
        if track.album_item_key
        else None
    )
    artist = (
        await db.get(Artist, (conn.library_id, track.artist_item_key))
        if track.artist_item_key
        else None
    )
    await release(db)  # (the cover from Plex, then the video made: seconds, the first time)
    client = playing_client(conn, cipher, settings, http)
    cover: bytes | None = None
    if thumb := (album.thumb if album else None) or track.thumb:
        try:
            cover, _ = await client.photo(thumb, 1200)
        except LibraryError:
            cover = None
    # (A compilation's track has its own artist.)
    by = track.original_title or (artist.title if artist else None)
    byline = " · ".join(x for x in (by, album.title if album else None) if x)
    try:
        path = await screen.screen_video(
            settings, http, client, track, cover, track.title, byline, lossless
        )
    except TranscodeError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    resp = await serve_file(path, "video/mp4", request.headers.get("range"))
    resp.headers.update({"X-Robots-Tag": "noindex, nofollow"})
    return resp


# --- A game on the TV: its pictures and clips ------------------------------------------------


class CastPicturesIn(BaseModel):
    paths: list[Annotated[str, StringConstraints(max_length=200)]] = Field(
        max_length=64, description="The library's pictures, as the game has them."
    )


class CastPicturesOut(BaseModel):
    urls: list[str | None] = Field(
        description="Each picture's link for the Chromecast, for 12 hours (add ?size=); None "
        "for a path that isn't one of the library's pictures."
    )


@router.post("/libraries/{library_id}/cast/pictures", response_model=CastPicturesOut)
async def cast_pictures(
    library_id: int,
    body: CastPicturesIn,
    request: Request,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
) -> CastPicturesOut:
    """Links a Chromecast can show a game's pictures from (covers, artists' photos): it can't
    sign in. Each shows the picture as the person who asked sees it."""
    conn = await get_connection(db, user, library_id)
    base = str(request.base_url).rstrip("/")
    return CastPicturesOut(
        urls=[
            f"{base}/api/cast/p/{casting.sign_picture(settings, conn.id, path)}"
            if IMAGE_PATH.match(path)
            else None
            for path in body.paths
        ]
    )


@public_router.get(
    "/p/{token}",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {}},
)
async def cast_picture(
    token: str,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    size: Annotated[int, Query(ge=16, le=2000)] = 256,
) -> RawResponse:
    """One of a game's pictures, for a Chromecast."""
    found = casting.verify_picture(settings, token)
    conn = await db.get(LibraryConnection, found[0]) if found else None
    user = await db.get(User, conn.user_id) if conn else None
    if found is None or conn is None or user is None or not IMAGE_PATH.match(found[1]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link doesn't work any more")
    picture = await library_picture(db, user, conn, found[1], size, settings, cipher, http)
    picture.headers["Cache-Control"] = "private, max-age=3600"
    picture.headers["Access-Control-Allow-Origin"] = "*"
    return picture


class CastClipIn(BaseModel):
    item_key: int


class CastClipOut(BaseModel):
    url: str = Field(description="The track's clip (AAC in MP4), for 12 hours.")
    start_ms: int = Field(description="Where the music starts in the clip (after silence).")


@router.post(
    "/libraries/{library_id}/cast/clip",
    response_model=CastClipOut,
    dependencies=[rate_limit("cast-clip", limit=60, window=60)],
)
async def cast_clip(
    library_id: int,
    body: CastClipIn,
    request: Request,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> CastClipOut:
    """A track's clip for a Chromecast to play in a game (Six degrees' music, on the TV): made
    first if it isn't yet, so the TV can start it at once."""
    conn = await get_connection(db, user, library_id)
    track = await visible_track(db, user, conn, body.item_key)
    clip = await load_clip(db, user, conn, track, settings, http, cipher)
    base = str(request.base_url).rstrip("/")
    token = casting.sign(settings, conn.id, track.item_key)
    return CastClipOut(
        url=f"{base}/api/cast/k/{token}",
        start_ms=preview_out(library_id, track.item_key, clip).start_ms,
    )


@public_router.get(
    "/k/{token}", response_class=FileResponse, responses={200: {"content": {"audio/mp4": {}}}}
)
async def cast_clip_file(
    token: str, db: DbDep, settings: SettingsDep, http: HttpDep, cipher: CipherDep
) -> FileResponse:
    """A track's clip, for a Chromecast, in ranges."""
    conn, user, track = await _song(db, settings, token)
    clip = await load_clip(db, user, conn, track, settings, http, cipher)
    return FileResponse(
        clip.path,
        media_type="audio/mp4",
        headers={"Cache-Control": "private, max-age=86400", "Access-Control-Allow-Origin": "*"},
    )
