"""Genres, styles and moods: the list, and a tag's page."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import HTTPException, Query, status
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import aliased

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.albums import Reverse
from humpback.api.routes.library.base import artist_summary, router
from humpback.api.schemas import TagAlbum, TagDetail, TagOut
from humpback.db.fold import letters_first
from humpback.db.models import Album, Artist, ItemTag, LibraryConnection, Tag, UserItemState
from humpback.library.queries import (
    album_count,
    artist_has_tag,
    first_key,
    in_my_library,
    plays_of,
    visible,
)

TagKind = Literal["genre", "mood", "style", "country"]
TAG_KINDS: tuple[str, ...] = ("genre", "style", "mood", "country")


@router.get("/library/tags", response_model=list[TagOut])
async def list_tags(
    library_id: int,
    db: DbDep,
    user: UserDep,
    kind: TagKind = "genre",
    limit: int = Query(default=100, ge=1, le=500),
) -> list[TagOut]:
    """Tags of the artists in your libraries (on the artist or one of their albums),
    counted by artist, most common first."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Artist, user.id, conn, mine=True)
    # Each artist's own tags, plus their albums' tags, as (artist, tag) pairs.
    own = select(ItemTag.item_key.label("artist_key"), ItemTag.tag_id).where(
        ItemTag.library_id == conn.library_id
    )
    via_albums = (
        select(Album.artist_item_key.label("artist_key"), ItemTag.tag_id)
        .join(
            ItemTag,
            and_(ItemTag.library_id == Album.library_id, ItemTag.item_key == Album.item_key),
        )
        .where(Album.library_id == conn.library_id, Album.artist_item_key.is_not(None))
    )
    pairs = own.union(via_albums).subquery()
    count = func.count(Artist.item_key)
    rows = await db.execute(
        select(Tag.id, Tag.kind, Tag.name, count)
        .join(pairs, pairs.c.tag_id == Tag.id)
        .join(
            Artist,
            and_(Artist.library_id == Tag.library_id, Artist.item_key == pairs.c.artist_key),
        )
        .join(state, cond)
        .where(*where, Tag.library_id == conn.library_id, Tag.kind == kind)
        .group_by(Tag.id)
        .order_by(count.desc(), Tag.name)
        .limit(limit)
    )
    return [TagOut(id=i, kind=k, name=n, count=c) for i, k, n, c in rows.all()]


TagSort = Literal["plays", "rating", "year", "name"]
TAG_PAGE_LIMIT = 240


@router.get("/library/tags/{tag_id}", response_model=TagDetail)
async def get_tag(
    library_id: int,
    tag_id: int,
    db: DbDep,
    user: UserDep,
    sort: TagSort = "plays",
    reverse: Reverse = False,
) -> TagDetail:
    """A genre's, style's or mood's page: the artists and albums with it, and the tags
    most often found with it."""
    conn = await get_connection(db, user, library_id)
    tag = await db.get(Tag, tag_id)
    if tag is None or tag.library_id != conn.library_id or tag.kind not in TAG_KINDS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tag not found")

    # Artists: tagged themselves or on an album.
    state, cond, where = visible(Artist, user.id, conn, mine=True)
    artist_filters = (*where, artist_has_tag(conn.library_id, tag_id))
    name = func.coalesce(Artist.title_sort, Artist.title)
    # Each sort's first key, whether it runs most first, and what breaks ties.
    artist_orders: dict[str, tuple[Any, bool, list[Any]]] = {
        "plays": (plays_of(state), True, [Artist.popularity.desc().nulls_last()]),
        "rating": (state.user_rating, True, [plays_of(state).desc()]),
        "year": (Artist.title_key, False, [func.lower(name)]),
        "name": (Artist.title_key, False, [func.lower(name)]),
    }
    first, most_first, then = artist_orders[sort]
    artist_order = [first_key(first, most_first, reverse), *then]
    if sort in ("year", "name"):
        artist_order.insert(0, first_key(letters_first(first), False, reverse))
    artist_total = await db.scalar(
        select(func.count()).select_from(Artist).join(state, cond).where(*artist_filters)
    )
    artist_rows = await db.execute(
        select(Artist, state.user_rating, plays_of(state), album_count(user.id, conn))
        .join(state, cond)
        .where(*artist_filters)
        .order_by(*artist_order, Artist.item_key)
        .limit(TAG_PAGE_LIMIT)
    )

    # Albums: tagged themselves.
    a_state, a_cond, a_where = visible(Album, user.id, conn, mine=True)
    album_filters = (
        *a_where,
        Album.item_key.in_(
            select(ItemTag.item_key).where(
                ItemTag.library_id == conn.library_id, ItemTag.tag_id == tag_id
            )
        ),
    )
    album_orders: dict[str, tuple[Any, bool, list[Any]]] = {
        "plays": (plays_of(a_state), True, [Album.popularity.desc().nulls_last()]),
        "rating": (a_state.user_rating, True, [plays_of(a_state).desc()]),
        "year": (Album.year, True, [Album.title]),
        "name": (
            Album.title_key,
            False,
            [func.lower(func.coalesce(Album.title_sort, Album.title))],
        ),
    }
    first, most_first, then = album_orders[sort]
    album_order = [first_key(first, most_first, reverse), *then]
    if sort == "name":
        album_order.insert(0, first_key(letters_first(first), False, reverse))
    album_total = await db.scalar(
        select(func.count()).select_from(Album).join(a_state, a_cond).where(*album_filters)
    )
    owner = aliased(Artist)
    album_rows = (
        await db.execute(
            select(Album, a_state.user_rating, plays_of(a_state), owner.title)
            .join(a_state, a_cond)
            .outerjoin(
                owner,
                and_(
                    owner.library_id == Album.library_id,
                    owner.item_key == Album.artist_item_key,
                ),
            )
            .where(*album_filters)
            .order_by(*album_order, Album.item_key)
            .limit(TAG_PAGE_LIMIT)
        )
    ).all()

    return TagDetail(
        id=tag.id,
        kind=tag.kind,
        name=tag.name,
        artist_count=artist_total or 0,
        album_count=album_total or 0,
        artists=[artist_summary(r) for r in artist_rows.all()],
        albums=[
            TagAlbum(
                item_key=a.item_key,
                title=a.title,
                year=a.year,
                thumb=a.thumb,
                popularity=a.popularity,
                critic_rating=a.critic_rating,
                track_count=a.track_count,
                user_rating=rating,
                plays=plays,
                release_type=a.release_type,
                artist_item_key=a.artist_item_key,
                artist_title=artist_title,
            )
            for a, rating, plays, artist_title in album_rows
        ],
        related=await _related_tags(db, user.id, conn, tag_id),
    )


async def _related_tags(
    db: DbDep, user_id: int, conn: LibraryConnection, tag_id: int, limit: int = 16
) -> list[TagOut]:
    """Genres, styles and moods most often on the same artists and albums as this tag
    (the ones you can see), with how many items share them."""
    other = aliased(ItemTag)
    mine = aliased(ItemTag)
    shared = func.count(other.item_key)
    yours: list[ColumnElement[bool]] = []
    if conn.my_library_on:  # (only what's in the person's own part of the library)
        artists = select(Artist.item_key).where(
            Artist.library_id == conn.library_id, in_my_library(Artist, user_id, conn.library_id)
        )
        albums = select(Album.item_key).where(
            Album.library_id == conn.library_id, in_my_library(Album, user_id, conn.library_id)
        )
        yours.append(or_(mine.item_key.in_(artists), mine.item_key.in_(albums)))
    rows = await db.execute(
        select(Tag.id, Tag.kind, Tag.name, shared)
        .select_from(mine)
        .join(
            other,
            and_(other.library_id == mine.library_id, other.item_key == mine.item_key),
        )
        .join(Tag, Tag.id == other.tag_id)
        .join(
            UserItemState,
            and_(
                UserItemState.user_id == user_id,
                UserItemState.library_id == mine.library_id,
                UserItemState.item_key == mine.item_key,
                UserItemState.section_key.in_(conn.music_section_keys),
            ),
        )
        .where(
            mine.library_id == conn.library_id,
            mine.tag_id == tag_id,
            other.tag_id != tag_id,
            Tag.kind.in_(("genre", "style", "mood")),
            *yours,
        )
        .group_by(Tag.id)
        .order_by(shared.desc(), Tag.name)
        .limit(limit)
    )
    return [TagOut(id=i, kind=k, name=n, count=c) for i, k, n, c in rows.all()]
