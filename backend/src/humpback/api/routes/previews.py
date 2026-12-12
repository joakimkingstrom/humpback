"""Song previews (40-second clips) for the signed-in user's libraries."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.servers import get_connection, playing_client
from humpback.api.schemas import PreviewOut
from humpback.db.models import LibraryConnection, Track, User
from humpback.library.queries import visible
from humpback.previews import Clip, PreviewError, get_clip

router = APIRouter(prefix="/api/libraries/{library_id}/tracks", tags=["previews"])

# Clips are 40 s: start no later than this, so there's always something to hear.
LATEST_START_MS = 25_000


async def visible_track(
    db: AsyncSession, user: User, us: LibraryConnection, rating_key: int
) -> Track:
    state, cond, where = visible(Track, user.id, us)
    track = await db.scalar(
        select(Track).join(state, cond).where(*where, Track.rating_key == rating_key)
    )
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    return track


def clip_url(library_id: int, rating_key: int) -> str:
    return f"/api/libraries/{library_id}/tracks/{rating_key}/preview.m4a"


def preview_out(library_id: int, rating_key: int, clip: Clip) -> PreviewOut:
    # Start just before the music does, skipping any silence (but leave at least 15 s).
    start = max(0, min(clip.intro_ms - 300, LATEST_START_MS))
    return PreviewOut(
        rating_key=rating_key,
        url=clip_url(library_id, rating_key),
        start_ms=start,
        quiet_intro=clip.quiet_intro,
    )


async def load_clip(
    db: AsyncSession,
    user: User,
    us: LibraryConnection,
    track: Track,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> Clip:
    try:
        return await get_clip(db, settings, playing_client(us, cipher, settings, http), track)
    except PreviewError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


@router.get(
    "/{rating_key}/preview",
    response_model=PreviewOut,
    dependencies=[rate_limit("preview", limit=60, window=60)],
)
async def preview_info(
    library_id: int,
    rating_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> PreviewOut:
    """Prepare a song's preview clip (the first time takes a few seconds) and say where to
    play it from: where the music starts, after any silence."""
    us = await get_connection(db, user, library_id)
    track = await visible_track(db, user, us, rating_key)
    clip = await load_clip(db, user, us, track, settings, http, cipher)
    return preview_out(library_id, rating_key, clip)


@router.get(
    "/{rating_key}/preview.m4a",
    response_class=FileResponse,
    responses={200: {"content": {"audio/mp4": {}}}},
)
async def preview_file(
    library_id: int,
    rating_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> FileResponse:
    """The clip itself (AAC, 40 s), with byte ranges for the audio player."""
    us = await get_connection(db, user, library_id)
    track = await visible_track(db, user, us, rating_key)
    clip = await load_clip(db, user, us, track, settings, http, cipher)
    return FileResponse(
        clip.path,
        media_type="audio/mp4",
        headers={"Cache-Control": "private, max-age=86400"},
    )
