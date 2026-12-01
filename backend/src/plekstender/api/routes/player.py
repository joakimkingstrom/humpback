"""The player (Play mode): songs streamed through Plekstender.

The browser never gets the Plex token: files come through here, with byte ranges for seeking.
Each browser is a player of its own to Plex (`player`, an id the browser makes and keeps),
so Plex shows it in Now Playing and counts its plays as it does Plexamp's.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from plekstender.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from plekstender.api.routes.previews import visible_track
from plekstender.api.routes.servers import get_user_server, server_client
from plekstender.api.schemas import PLAYER_ID
from plekstender.db.models import UserServer
from plekstender.plex.server import PlexServerClient
from plekstender.plex.tv import PlexError
from plekstender.security.crypto import TokenCipher

router = APIRouter(prefix="/api/servers/{server_id}/player", tags=["player"])

RANGE = re.compile(r"^bytes=\d*-\d*$")
AUDIO_TYPES = {
    "flac": "audio/flac",
    "mp3": "audio/mpeg",
    "m4a": "audio/mp4",
    "mp4": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "opus": "audio/ogg",
    "wav": "audio/wav",
    "aif": "audio/aiff",
    "aiff": "audio/aiff",
}


async def _client(
    db: DbDep,
    user: UserDep,
    server_id: int,
    settings: SettingsDep,
    http: HttpDep,
    cipher: TokenCipher,
) -> tuple[UserServer, PlexServerClient]:
    us = await get_user_server(db, user, server_id)
    return us, server_client(us, cipher, settings, http)


# --- the stream -------------------------------------------------------------------------


@router.get("/tracks/{rating_key}/stream", response_class=StreamingResponse)
async def stream(
    server_id: int,
    rating_key: int,
    request: Request,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
    player: Annotated[str, Query(pattern=PLAYER_ID)],
) -> StreamingResponse:
    """A song's file as it is (FLAC, MP3, …), with byte ranges for seeking."""
    us, client = await _client(db, user, server_id, settings, http, cipher)
    track = await visible_track(db, user, us, rating_key)
    if not track.part_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This song has no file")
    byte_range = request.headers.get("range")
    if byte_range and not RANGE.match(byte_range):
        raise HTTPException(status.HTTP_416_RANGE_NOT_SATISFIABLE, "Bad range")
    try:
        cm = client.stream_part(track.part_key, byte_range=byte_range, player=player)
    except PlexError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This song has no file") from exc
    try:
        resp: httpx.Response = await cm.__aenter__()
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Plex couldn't be reached") from exc

    closed = False

    async def close() -> None:
        nonlocal closed
        if not closed:
            closed = True
            await cm.__aexit__(None, None, None)

    if resp.status_code not in (200, 206):
        await close()
        if resp.status_code == 416:
            raise HTTPException(status.HTTP_416_RANGE_NOT_SATISFIABLE, "Bad range")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Plex returned HTTP {resp.status_code}")

    async def body() -> Any:
        try:
            async for chunk in resp.aiter_raw(64 * 1024):
                yield chunk
        finally:
            await close()

    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-transform"}
    for name in ("content-length", "content-range"):
        if name in resp.headers:
            headers[name] = resp.headers[name]
    suffix = PurePosixPath(track.part_key).suffix.lstrip(".").lower()
    media_type = AUDIO_TYPES.get(suffix) or resp.headers.get("content-type", "audio/mpeg")
    return StreamingResponse(
        body(),
        status_code=resp.status_code,
        headers=headers,
        media_type=media_type,
        background=BackgroundTask(close),  # (also when the browser goes before it starts)
    )
