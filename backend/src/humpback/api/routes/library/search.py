"""Searching the library."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Query
from sqlalchemy import and_, func, null, select, true
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import aliased

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.auth import load_preferences
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.base import router
from humpback.api.schemas import LibrarySearchOut, SearchHit
from humpback.db.models import Album, Artist, Track
from humpback.federation.shared import FRIENDS
from humpback.library.queries import in_my_library, like_pattern, visible

SEARCH_EACH = 6  # results of each kind


@router.get("/library/search", response_model=LibrarySearchOut)
async def search_library(
    library_id: int,
    db: DbDep,
    user: UserDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    shared: bool | None = None,
    whole: Annotated[
        bool,
        Query(
            description="While My library is what you see: look in the whole server's, each "
            "result saying whether it's in yours."
        ),
    ] = False,
) -> LibrarySearchOut:
    """Artists, albums and songs whose names contain the text (names starting with it first,
    then the most popular), for the header's search. Friends' libraries are looked in with
    `shared` (not given: as the person's preference says, only their own music to start
    with); in one friend's library on its own, that's what's looked in. While
    My library is what they see, it's looked in alone, unless `whole` asks for the server's."""
    conn = await get_connection(db, user, library_id)
    if shared is None:
        shared = load_preferences(user).search_shared
    # (Only ours: what's in our own sections, the albums and artists both have among it.)
    ours = not shared and conn.shared_peer_id is None
    like = like_pattern(q.strip())
    starts = f"{like[1:]}"  # the text, then anything

    def ranked(column: Any, popularity: Any) -> tuple[Any, ...]:
        return (
            (func.lower(column) == q.strip().lower()).desc(),
            column.ilike(starts, escape="\\").desc(),
            popularity.desc().nulls_last(),
            column,
        )

    def own(model: Any) -> tuple[Any, ...]:
        return (model.section_key.not_in(FRIENDS),) if ours else ()

    def inside(model: Any) -> Any:
        """Whether it's in My library (nothing to say while that isn't what they see)."""
        if not conn.my_library_on:
            return null()
        return in_my_library(model, user.id, conn.library_id) if whole else true()

    a_state, a_cond, a_where = visible(Artist, user.id, conn, mine=not whole)
    artists = (
        await db.execute(
            select(Artist, inside(Artist))
            .join(a_state, a_cond)
            .where(*a_where, *own(Artist), Artist.title.ilike(like, escape="\\"))
            .order_by(*ranked(Artist.title, Artist.popularity))
            .limit(SEARCH_EACH)
        )
    ).all()
    owner = aliased(Artist)
    al_state, al_cond, al_where = visible(Album, user.id, conn, mine=not whole)
    albums = (
        await db.execute(
            select(Album, owner.title, inside(Album))
            .join(al_state, al_cond)
            .outerjoin(
                owner,
                and_(
                    owner.library_id == Album.library_id,
                    owner.item_key == Album.artist_item_key,
                ),
            )
            .where(*al_where, *own(Album), Album.title.ilike(like, escape="\\"))
            .order_by(*ranked(Album.title, Album.popularity))
            .limit(SEARCH_EACH)
        )
    ).all()
    t_state, t_cond, t_where = visible(Track, user.id, conn, mine=not whole)
    song_artist = aliased(Artist)
    song_album = aliased(Album)
    # One release a song (the most popular).
    songs = (
        await db.execute(
            select(Track, song_artist.title, song_album, inside(Track))
            .ext(distinct_on(Track.artist_key, Track.title_norm))
            .join(t_state, t_cond)
            .outerjoin(
                song_artist,
                and_(
                    song_artist.library_id == Track.library_id,
                    song_artist.item_key == Track.artist_item_key,
                ),
            )
            .outerjoin(
                song_album,
                and_(
                    song_album.library_id == Track.library_id,
                    song_album.item_key == Track.album_item_key,
                ),
            )
            .where(*t_where, *own(Track), Track.title.ilike(like, escape="\\"))
            .order_by(Track.artist_key, Track.title_norm, Track.popularity.desc().nulls_last())
            .limit(200)
        )
    ).all()
    songs = sorted(
        songs,
        key=lambda r: (
            r[0].title.lower() != q.strip().lower(),
            not r[0].title.lower().startswith(q.strip().lower()),
            -(r[0].popularity or 0),
            r[0].title,
        ),
    )[:SEARCH_EACH]
    return LibrarySearchOut(
        artists=[
            SearchHit(
                item_key=a.item_key,
                title=a.title,
                thumb=a.thumb,
                subtitle=None,
                in_my_library=here,
                artist_item_key=a.item_key,
            )
            for a, here in artists
        ],
        albums=[
            SearchHit(
                item_key=a.item_key,
                title=a.title,
                thumb=a.thumb,
                subtitle=artist,
                in_my_library=here,
                artist_item_key=a.artist_item_key,
            )
            for a, artist, here in albums
        ],
        songs=[
            SearchHit(
                item_key=t.item_key,
                title=t.title,
                thumb=album.thumb if album else None,
                subtitle=" · ".join(
                    x for x in (t.original_title or artist, album.title if album else None) if x
                )
                or None,
                album_item_key=t.album_item_key,
                in_my_library=here,
                artist_item_key=t.artist_item_key,
            )
            for t, artist, album, here in songs
        ],
    )
