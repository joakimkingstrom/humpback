"""Merging two artists or two albums of the library by hand (humpback.own_merges), for an
admin: who it could be merged with, the merge itself, what's been merged, and taking one
back. The library is read again after each change, in the background."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import ColumnElement, func, or_, select

from humpback import own_library, own_merges
from humpback.api.deps import AdminDep, DbDep
from humpback.api.schemas import MergeCandidatesOut, MergeIn, MergeOut, MergeSide, MergesOut
from humpback.db.models import Album, Artist, Library, OwnMerge, Track
from humpback.federation import shared
from humpback.library.queries import like_pattern
from humpback.sync.parse import normalise_artist, normalise_title

router = APIRouter(prefix="/api/merges", tags=["library"])

MOST = 30


async def _library(db: DbDep) -> Library:
    own = await own_library.find(db)
    if own is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There's no library of Humpback's own.")
    return own


async def _artists(db: DbDep, sid: int, where: list[ColumnElement[bool]]) -> list[MergeSide]:
    albums = (
        select(func.count())
        .where(Album.library_id == sid, Album.artist_item_key == Artist.item_key)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(Artist, albums)
        .where(Artist.library_id == sid, Artist.section_key.not_in(shared.FRIENDS), *where)
        .order_by(Artist.title, Artist.item_key)
        .limit(MOST)
    )
    return [
        MergeSide(item_key=a.item_key, title=a.title, thumb=a.thumb, mbid=a.mbid, albums=n)
        for a, n in rows
    ]


async def _albums(db: DbDep, sid: int, where: list[ColumnElement[bool]]) -> list[MergeSide]:
    tracks = (
        select(func.count())
        .where(Track.library_id == sid, Track.album_item_key == Album.item_key)
        .scalar_subquery()
    )
    path = (
        select(func.min(Track.file_path))
        .where(Track.library_id == sid, Track.album_item_key == Album.item_key)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(Album, Artist.title, tracks, path)
        .outerjoin(
            Artist,
            (Artist.library_id == Album.library_id) & (Artist.item_key == Album.artist_item_key),
        )
        .where(Album.library_id == sid, Album.section_key.not_in(shared.FRIENDS), *where)
        .order_by(Album.title, Album.year, Album.item_key)
        .limit(MOST)
    )
    return [
        MergeSide(
            item_key=a.item_key,
            title=a.title,
            artist=artist,
            year=a.year,
            thumb=a.thumb,
            mbid=a.mbid,
            tracks=n,
            folder=first.rsplit("/", 1)[0] if first and "/" in first else None,
        )
        for a, artist, n, first in rows
    ]


@router.get("/candidates", response_model=MergeCandidatesOut)
async def candidates(
    db: DbDep,
    _: AdminDep,
    kind: Literal["artist", "album"],
    key: int,
    q: Annotated[str, Query(max_length=200)] = "",
) -> MergeCandidatesOut:
    """What an artist or an album could be merged with: those of the same name (an album's
    by the same artist too), or those matching a search."""
    own = await _library(db)
    sid = own.id
    search = q.strip()
    if kind == "artist":
        found = await _artists(db, sid, [Artist.item_key == key])
        if not found:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That isn't in the library.")
        where: list[ColumnElement[bool]] = [Artist.item_key != key]
        where.append(
            Artist.title.ilike(like_pattern(search))
            if search
            else Artist.name_key == normalise_artist(found[0].title)
        )
        return MergeCandidatesOut(item=found[0], candidates=await _artists(db, sid, where))
    found = await _albums(db, sid, [Album.item_key == key])
    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That isn't in the library.")
    where = [Album.item_key != key]
    if search:
        where.append(Album.title.ilike(like_pattern(search)))
    else:
        artist = await db.scalar(
            select(Album.artist_item_key).where(Album.library_id == sid, Album.item_key == key)
        )
        where.append(
            or_(
                Album.title_norm == normalise_title(found[0].title),
                Album.artist_item_key == artist,
            )
        )
    return MergeCandidatesOut(item=found[0], candidates=await _albums(db, sid, where))


def _out(row: OwnMerge) -> MergeOut:
    return MergeOut(
        id=row.id,
        kind=row.kind,
        title=row.title,
        into_title=row.into_title,
        created_at=row.created_at,
    )


@router.get("", response_model=MergesOut)
async def merges(db: DbDep, _: AdminDep) -> MergesOut:
    own = await _library(db)
    rows = await db.scalars(
        select(OwnMerge).where(OwnMerge.library_id == own.id).order_by(OwnMerge.id.desc())
    )
    return MergesOut(merges=[_out(row) for row in rows])


@router.post("", response_model=MergeOut, status_code=status.HTTP_201_CREATED)
async def merge(body: MergeIn, db: DbDep, _: AdminDep) -> MergeOut:
    """The one is part of the other from now on. The files aren't changed."""
    from humpback.worker import enqueue_retake_metadata

    own = await _library(db)
    try:
        row = await own_merges.merge(db, own.id, body.kind, body.away, body.keep)
    except own_merges.CantMerge as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await db.refresh(row)
    out = _out(row)
    await db.commit()
    await enqueue_retake_metadata()
    return out


@router.delete("/{merge_id}", status_code=status.HTTP_204_NO_CONTENT)
async def take_back(merge_id: int, db: DbDep, _: AdminDep) -> None:
    """The two are two again, as the files say."""
    from humpback.worker import enqueue_retake_metadata

    own = await _library(db)
    if not await own_merges.take_back(db, own.id, merge_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That merge isn't there.")
    await db.commit()
    await enqueue_retake_metadata()
