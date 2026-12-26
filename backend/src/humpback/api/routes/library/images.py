"""The library's pictures, through here (sized, and kept: see library_images)."""

from __future__ import annotations

import httpx
from fastapi import HTTPException, Query, Response, status
from sqlalchemy import literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import library_images
from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.routes.libraries import connection_client, get_connection
from humpback.api.routes.library.base import IMAGE_PATH, IMAGE_SIZES, router
from humpback.config import Settings
from humpback.db.models import LibraryConnection, User, UserItemState
from humpback.errors import LibraryError
from humpback.security.crypto import TokenCipher


@router.get(
    "/image",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
async def image(
    library_id: int,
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
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a picture's path")
    conn = await get_connection(db, user, library_id)
    return await library_picture(db, user, conn, path, size, settings, cipher, http)


async def library_picture(
    db: AsyncSession,
    user: User,
    conn: LibraryConnection,
    path: str,
    size: int,
    settings: Settings,
    cipher: TokenCipher,
    http: httpx.AsyncClient,
) -> Response:
    """One of the library's pictures (a path IMAGE_PATH allows), as `user` sees it, sized."""
    snapped = next((s for s in IMAGE_SIZES if s >= size), IMAGE_SIZES[-1])
    client = connection_client(conn, cipher, settings, http)
    # A copy kept on disk is served without asking Plex, so only for an item their own
    # account can see (as the mirror has it); anything else is Plex's to decide, as before.
    key = library_images.item_key(path)
    theirs = key is not None and await db.scalar(
        select(literal(True)).where(
            UserItemState.user_id == user.id,
            UserItemState.library_id == conn.library_id,
            UserItemState.item_key == key,
        )
    )
    await db.commit()  # (the connection goes back before any wait on Plex)
    try:
        if theirs:
            content, content_type = await library_images.photo(
                settings, client, conn.library_id, path, snapped
            )
        else:
            content, content_type = await client.photo(path, snapped)
    except LibraryError as exc:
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
