"""Mix tapes and CDs kept to come back to (Play → Playlists → Your mix tapes): as they were
left (their look, their songs in order, their picture, the playlist they came from, if
any), and a search for songs to put on one."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import Response as RawResponse
from sqlalchemy import func, select
from sqlalchemy.orm import undefer

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.servers import get_connection
from humpback.api.routes.sharing import mix_picture, mix_songs
from humpback.api.schemas import MixDetail, MixIn, MixLook, MixOut, MixSongOut, SeedTrack
from humpback.db.models import Album, Artist, LibraryConnection, Mix, Playlist, Track
from humpback.library.queries import visible
from humpback.playlists import builder

router = APIRouter(prefix="/api/libraries/{library_id}/mixes", tags=["mixes"])
MOST_MIXES = 200


def _out(m: Mix, picture: bool) -> MixOut:
    return MixOut(
        id=m.id,
        kind="cd" if m.kind == "cd" else "tape",
        title=m.title,
        look=MixLook.model_validate(m.look),
        count=len(m.songs),
        playlist_id=m.playlist_id,
        picture=picture,
        updated_at=m.updated_at,
    )


async def _get(db: DbDep, us: LibraryConnection, mix_id: int) -> Mix:
    mix = await db.get(Mix, mix_id)
    if mix is None or mix.connection_id != us.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mix not found")
    return mix


async def _has_picture(db: DbDep, mix_id: int) -> bool:
    return bool(await db.scalar(select(Mix.picture.is_not(None)).where(Mix.id == mix_id)))


async def _detail(db: DbDep, user: UserDep, us: LibraryConnection, mix: Mix) -> MixDetail:
    state, cond, where = visible(Track, user.id, us)
    rows = await db.execute(
        select(
            Track.rating_key,
            Track.title,
            func.coalesce(Track.original_title, Artist.title),
            Album.thumb,
            Track.duration_ms,
        )
        .join(state, cond)
        .outerjoin(
            Album,
            (Album.library_id == Track.library_id) & (Album.rating_key == Track.album_rating_key),
        )
        .outerjoin(
            Artist,
            (Artist.library_id == Track.library_id)
            & (Artist.rating_key == Track.artist_rating_key),
        )
        .where(*where, Track.rating_key.in_(mix.songs))
    )
    found = {
        key: MixSongOut(rating_key=key, title=title, artist=artist, thumb=thumb, duration_ms=ms)
        for key, title, artist, thumb, ms in rows
    }
    out = _out(mix, await _has_picture(db, mix.id))
    return MixDetail(**out.model_dump(), songs=[found[k] for k in mix.songs if k in found])


async def _apply(db: DbDep, user: UserDep, us: LibraryConnection, mix: Mix, body: MixIn) -> None:
    if body.playlist_id is not None:
        playlist = await db.get(Playlist, body.playlist_id)
        if playlist is None or playlist.connection_id != us.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Playlist not found")
    songs = (
        await mix_songs(db, user, us, body.kind, body.songs, body.look.side_a) if body.songs else []
    )
    mix.kind = body.kind
    mix.title = body.look.title
    mix.look = body.look.model_dump()
    mix.songs = songs
    mix.playlist_id = body.playlist_id
    if body.picture is not None:
        mix.picture = await mix_picture(body.picture) if body.picture else None


@router.get("", response_model=list[MixOut])
async def list_mixes(library_id: int, db: DbDep, user: UserDep) -> list[MixOut]:
    """The person's mixes, the latest changed first."""
    us = await get_connection(db, user, library_id)
    rows = await db.execute(
        select(Mix, Mix.picture.is_not(None))
        .where(Mix.connection_id == us.id)
        .order_by(Mix.updated_at.desc())
    )
    return [_out(m, has) for m, has in rows]


@router.post("", response_model=MixDetail, status_code=status.HTTP_201_CREATED)
async def keep_mix(library_id: int, body: MixIn, db: DbDep, user: UserDep) -> MixDetail:
    """Keep a mix, to come back to."""
    us = await get_connection(db, user, library_id)
    count = await db.scalar(select(func.count()).where(Mix.connection_id == us.id)) or 0
    if count >= MOST_MIXES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"At most {MOST_MIXES} mixes are kept")
    mix = Mix(connection_id=us.id, kind=body.kind, title="", look={}, songs=[])
    await _apply(db, user, us, mix, body)
    db.add(mix)
    await db.commit()
    await db.refresh(mix)
    return await _detail(db, user, us, mix)


@router.get("/search", response_model=list[SeedTrack])
async def search_songs(
    library_id: int,
    db: DbDep,
    user: UserDep,
    q: Annotated[str, Query(min_length=1, max_length=100)],
) -> list[SeedTrack]:
    """Songs to put on a mix, by title or artist, the most popular first, with their lengths."""
    us = await get_connection(db, user, library_id)
    _, tracks = await builder.search(
        db,
        user_id=us.user_id,
        library_id=us.library_id,
        sections=list(us.music_section_keys),
        q=q.strip(),
        artists_too=True,
        limit=20,
    )
    return [
        SeedTrack(
            rating_key=t.rating_key,
            title=t.title,
            artist=t.artist,
            thumb=t.thumb,
            duration_ms=t.duration_ms,
        )
        for t in tracks
    ]


@router.get("/{mix_id}", response_model=MixDetail)
async def get_mix(library_id: int, mix_id: int, db: DbDep, user: UserDep) -> MixDetail:
    us = await get_connection(db, user, library_id)
    return await _detail(db, user, us, await _get(db, us, mix_id))


@router.put("/{mix_id}", response_model=MixDetail)
async def change_mix(
    library_id: int, mix_id: int, body: MixIn, db: DbDep, user: UserDep
) -> MixDetail:
    us = await get_connection(db, user, library_id)
    mix = await _get(db, us, mix_id)
    await _apply(db, user, us, mix, body)
    await db.commit()
    await db.refresh(mix)
    return await _detail(db, user, us, mix)


@router.delete("/{mix_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_mix(library_id: int, mix_id: int, db: DbDep, user: UserDep) -> Response:
    """Throw a mix away (a link already made from it keeps working)."""
    us = await get_connection(db, user, library_id)
    await db.delete(await _get(db, us, mix_id))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{mix_id}/picture",
    response_class=RawResponse,
    responses={200: {"content": {"image/jpeg": {}}}, 404: {}},
)
async def mix_picture_file(library_id: int, mix_id: int, db: DbDep, user: UserDep) -> RawResponse:
    us = await get_connection(db, user, library_id)
    mix = await db.scalar(
        select(Mix)
        .options(undefer(Mix.picture))
        .where(Mix.id == mix_id, Mix.connection_id == us.id)
    )
    if mix is None or mix.picture is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No picture")
    return RawResponse(
        mix.picture, media_type="image/jpeg", headers={"Cache-Control": "private, no-cache"}
    )
