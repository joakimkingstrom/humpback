"""An artist's fanart.tv background and logo (Play mode's artist pages)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import Response as RawResponse

from plekstender import artist_art, discover_art
from plekstender.api.deps import DbDep, HttpDep, SettingsDep, UserDep
from plekstender.api.routes.artwork import get_artist
from plekstender.api.routes.servers import get_user_server

router = APIRouter(prefix="/api/servers/{server_id}/library/artists", tags=["library"])


@router.get(
    "/{rating_key}/fanart/{kind}",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}, 404: {}},
)
async def artist_fanart(
    server_id: int,
    rating_key: int,
    kind: artist_art.Kind,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
) -> RawResponse:
    """The artist's most liked fanart.tv background, or its HD logo (404: none, or fanart.tv
    isn't set up)."""
    us = await get_user_server(db, user, server_id)
    artist = await get_artist(db, user, us, rating_key)
    body = await artist_art.picture(db, http, settings, artist, kind)
    if body is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
    return RawResponse(
        body,
        media_type=discover_art.media_type(body),
        headers={"Cache-Control": "private, max-age=86400"},
    )
