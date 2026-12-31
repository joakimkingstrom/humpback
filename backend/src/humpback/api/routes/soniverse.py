"""The soniverse (Explore → Library → Soniverse): a library's artists placed by what they
sound like, worked out with the sonic neighbours (humpback.soniverse)."""

from __future__ import annotations

import random
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.api.deps import DbDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas import (
    SoniverseArtistOut,
    SoniverseOut,
    SoniverseTracksIn,
    SoniverseTracksOut,
)
from humpback.artist_countries import VARIOUS
from humpback.db.models import (
    Artist,
    Library,
    LibraryConnection,
    SonicNeighbour,
    SonicScan,
    SoniversePoint,
    Track,
)
from humpback.library.queries import visible
from humpback.playlists.definition import Definition
from humpback.playlists.service import select_songs

router = APIRouter(prefix="/api/libraries/{library_id}/soniverse", tags=["soniverse"])

# How many of the artists each one sounds most like come along.
NEAR = 8
PLAY_MOST = 500


@router.get("", response_model=SoniverseOut)
async def soniverse(
    library_id: int,
    db: DbDep,
    user: UserDep,
    whole: Annotated[
        bool, Query(description="The whole server's, also while My library is what you see.")
    ] = False,
) -> SoniverseOut:
    """Every artist you can see on the map, where they are, their genre and style, and who
    they sound most like."""
    conn = await get_connection(db, user, library_id)
    return await soniverse_of(db, user.id, conn, mine=not whole)


async def soniverse_of(
    db: AsyncSession, user_id: int, conn: LibraryConnection, *, mine: bool = False
) -> SoniverseOut:
    """The soniverse as the person sees it (their own artists only): for them, or for a
    link of theirs. `mine`: only My library's, while that's what they see."""
    kind = await db.scalar(select(Library.kind).where(Library.id == conn.library_id))
    if kind != "own":
        return SoniverseOut(state="unavailable")
    state, cond, where = visible(Track, user_id, conn, mine=mine)
    counts = dict(
        (
            await db.execute(
                select(Track.artist_item_key, func.count())
                .join(state, cond)
                .where(*where, Track.artist_item_key.is_not(None))
                .group_by(Track.artist_item_key)
            )
        ).all()
    )
    a_state, a_cond, a_where = visible(Artist, user_id, conn, mine=mine)
    names = dict(
        (
            await db.execute(
                select(Artist.item_key, Artist.title).join(a_state, a_cond).where(*a_where)
            )
        ).all()
    )
    # (Various Artists is what compilations go under, not somebody to place by their sound.)
    theirs = {k for k in counts if k in names and names[k].strip().casefold() not in VARIOUS}
    points = (
        (
            await db.execute(
                select(SoniversePoint).where(SoniversePoint.library_id == conn.library_id)
            )
        )
        .scalars()
        .all()
    )
    shown = {p.artist_item_key for p in points if p.artist_item_key in theirs}
    near: dict[int, list[int]] = {}
    links = await db.execute(
        select(SonicNeighbour.artist_item_key, SonicNeighbour.neighbour_item_key)
        .where(
            SonicNeighbour.library_id == conn.library_id,
            SonicNeighbour.artist_item_key.in_(shown),
        )
        .order_by(SonicNeighbour.artist_item_key, SonicNeighbour.rank)
    )
    for artist, neighbour in links:
        closest = near.setdefault(artist, [])
        if neighbour in shown and len(closest) < NEAR:
            closest.append(neighbour)
    made_at = await db.scalar(
        select(SonicScan.scanned_at).where(SonicScan.library_id == conn.library_id)
    )
    artists = [
        SoniverseArtistOut(
            key=p.artist_item_key,
            name=names[p.artist_item_key],
            tracks=counts[p.artist_item_key],
            genre=p.genre,
            style=p.style,
            p3=[p.x, p.y, p.z],
            p2=[p.u, p.v],
            crowd3=p.crowd3,
            crowd2=p.crowd2,
            near=near.get(p.artist_item_key, []),
        )
        for p in points
        if p.artist_item_key in shown
    ]
    artists.sort(key=lambda a: a.key)
    return SoniverseOut(
        state="ready" if artists else "waiting",
        artists=artists,
        missing=len(theirs - shown),
        made_at=made_at if artists else None,
    )


@router.post(
    "/tracks",
    response_model=SoniverseTracksOut,
    dependencies=[rate_limit("soniverse-tracks", limit=60, window=60)],
)
async def tracks_of(
    library_id: int, body: SoniverseTracksIn, db: DbDep, user: UserDep
) -> SoniverseTracksOut:
    """The chosen artists' tracks, shuffled (at most 500), for playing them."""
    conn = await get_connection(db, user, library_id)
    definition = Definition(artists=body.artists, limit=PLAY_MOST, order="random")
    songs, _ = await select_songs(db, conn, definition, random.Random())  # noqa: S311
    return SoniverseTracksOut(item_keys=[s.item_key for s in songs])
