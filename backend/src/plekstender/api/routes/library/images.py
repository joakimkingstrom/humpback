"""Plex's pictures, through here (sized, and kept: see plex_images)."""

from __future__ import annotations

import httpx
from fastapi import HTTPException, Query, Response, status
from sqlalchemy import literal, select

from plekstender import plex_images
from plekstender.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from plekstender.api.routes.library.base import IMAGE_PATH, IMAGE_SIZES, router
from plekstender.api.routes.servers import get_user_server, server_client
from plekstender.db.models import UserItemState
from plekstender.plex.tv import PlexError


@router.get(
    "/image",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
async def image(
    server_id: int,
    db: DbDep,
    user: UserDep,
    cipher: CipherDep,
    settings: SettingsDep,
    http: HttpDep,
    path: str = Query(max_length=200),
    size: int = Query(default=256, ge=16, le=2000),
) -> Response:
    """Artwork from Plex, resized by Plex, fetched with the user's own token.

    Only Plex library artwork paths are accepted; this is not a general-purpose proxy.
    """
    if not IMAGE_PATH.match(path):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a Plex artwork path")
    us = await get_user_server(db, user, server_id)
    snapped = next((s for s in IMAGE_SIZES if s >= size), IMAGE_SIZES[-1])
    client = server_client(us, cipher, settings, http)
    # A copy kept on disk is served without asking Plex, so only for an item their own
    # account can see (as the mirror has it); anything else is Plex's to decide, as before.
    key = plex_images.rating_key(path)
    theirs = key is not None and await db.scalar(
        select(literal(True)).where(
            UserItemState.user_id == user.id,
            UserItemState.server_id == us.server_id,
            UserItemState.rating_key == key,
        )
    )
    await db.commit()  # (the connection goes back before any wait on Plex)
    try:
        if theirs:
            content, content_type = await plex_images.photo(
                settings, client, us.server_id, path, snapped
            )
        else:
            content, content_type = await client.photo(path, snapped)
    except PlexError as exc:
        code = status.HTTP_404_NOT_FOUND if exc.status == 404 else status.HTTP_502_BAD_GATEWAY
        raise HTTPException(code, "Image unavailable") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Image unavailable") from exc
    return Response(
        content,
        media_type=content_type,
        # Plex artwork paths end in a version number, so a cached copy stays correct.
        headers={"Cache-Control": "private, max-age=604800"},
    )
