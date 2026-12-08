"""Plekstender's own sonic analysis (plekstender.sonic_file), as far as it's got: how much of
a library is analysed, what's known about a track, and the tracks that sound most like it."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import and_, select

from plekstender import sonic_compare, sonic_file
from plekstender.api.deps import DbDep, SettingsDep, UserDep
from plekstender.api.routes.servers import get_user_server
from plekstender.api.schemas import (
    SonicCompareOut,
    SonicGenreOut,
    SonicStatusOut,
    SoundsLikeOut,
    TrackSoundOut,
    TrackStyleOut,
)
from plekstender.db.models import Album, Artist, SonicImport, Track, TrackAnalysis
from plekstender.library.queries import visible

router = APIRouter(prefix="/api/servers/{server_id}/sonic", tags=["sonic"])

Kind = Literal["effnet_track", "effnet", "clap"]


@router.get("", response_model=SonicStatusOut)
async def sonic_status(server_id: int, db: DbDep, user: UserDep) -> SonicStatusOut:
    us = await get_user_server(db, user, server_id)
    found = await db.get(SonicImport, us.server_id)
    if found is None:
        return SonicStatusOut(available=False)
    return SonicStatusOut(
        available=found.problem is None,
        imported_at=found.imported_at,
        tracks=found.tracks,
        matched=found.matched,
        in_file=found.in_file,
        unreadable=found.unreadable,
        problem=found.problem,
    )


@router.get("/tracks/{rating_key}", response_model=TrackSoundOut)
async def track_sound(server_id: int, rating_key: int, db: DbDep, user: UserDep) -> TrackSoundOut:
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Track, user.id, us)
    found = await db.scalar(
        select(TrackAnalysis)
        .join(
            Track,
            and_(
                Track.server_id == TrackAnalysis.server_id,
                Track.rating_key == TrackAnalysis.rating_key,
            ),
        )
        .join(state, cond)
        .where(*where, Track.rating_key == rating_key)
    )
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not analysed")
    return TrackSoundOut(
        audio_id=found.audio_id,
        measures=found.measures,
        styles=[TrackStyleOut(style=style, score=score) for style, score in found.styles],
    )


@router.get("/tracks/{rating_key}/sounds-like", response_model=list[SoundsLikeOut])
async def sounds_like(
    server_id: int,
    rating_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    by: Kind = "effnet_track",
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
) -> list[SoundsLikeOut]:
    """The library's tracks that sound most like this one, by our own analysis, the nearest
    first; none when the track isn't analysed. `by` picks which of the analysis's sets of
    numbers to compare with."""
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Track, user.id, us)
    if (
        await db.scalar(
            select(Track.rating_key).join(state, cond).where(*where, Track.rating_key == rating_key)
        )
        is None
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    # (Some may be out of this person's sight: more are asked for than shown.)
    near = await sonic_file.sounds_like(
        db, settings.data_dir, us.server_id, rating_key, by, limit * 2
    )
    scores = dict(near)
    rows = await db.execute(
        select(
            Track.rating_key,
            Track.title,
            Track.original_title,
            Artist.title,
            Album.title,
            Album.thumb,
        )
        .join(state, cond)
        .outerjoin(
            Album,
            and_(Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key),
        )
        .outerjoin(
            Artist,
            and_(Artist.server_id == Track.server_id, Artist.rating_key == Track.artist_rating_key),
        )
        .where(*where, Track.rating_key.in_(scores))
    )
    out = [
        SoundsLikeOut(
            rating_key=key,
            title=title,
            artist=track_artist or artist,
            album=album,
            thumb=thumb,
            score=round(scores[key], 4),
        )
        for key, title, track_artist, artist, album, thumb in rows
    ]
    out.sort(key=lambda item: -item.score)
    return out[:limit]


@router.get("/compare", response_model=SonicCompareOut)
async def compare_with_plex(
    server_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    by: Kind = "effnet_track",
    depth: Annotated[int, Query(ge=1, le=40)] = 20,
    sample: Annotated[int, Query(ge=1, le=5000)] = 500,
) -> SonicCompareOut:
    """How many of Plex's nearest tracks are also ours (plekstender.sonic_compare), overall
    and by genre: for the server's owner."""
    us = await get_user_server(db, user, server_id)
    if not us.is_owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the server's owner")
    found = await sonic_compare.compare(
        db, settings.data_dir, us.server_id, by, depth=depth, sample=sample
    )
    return SonicCompareOut(
        by=by,
        depth=depth,
        tracks=found.tracks,
        overlap=found.overlap,
        plex_same_artist=found.plex_same_artist,
        ours_same_artist=found.ours_same_artist,
        genres=[SonicGenreOut(genre=g, tracks=n, overlap=o) for g, n, o in found.genres],
    )
