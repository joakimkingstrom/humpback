"""Browse the mirrored library, and an image proxy for Plex artwork.

Every query joins the current user's `user_item_state` rows, so people only see items
their own Plex account can access, in the music libraries they selected.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal, cast
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import ColumnElement, and_, func, literal, or_, select, text, true, tuple_
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import aliased

from plekstender import band_members, musicbrainz, plex_images
from plekstender.api.deps import AdminDep, CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from plekstender.api.ratelimit import rate_limit
from plekstender.api.routes.servers import get_user_server, server_client
from plekstender.api.schemas import (
    AlbumDetail,
    AlbumIndexEntry,
    AlbumListPage,
    AlbumLyricsOut,
    AlbumSummary,
    AlbumTracklist,
    AppearsOnAlbum,
    AppearsOnOut,
    AppearsOnSong,
    ArtistCover,
    ArtistCoversOut,
    ArtistDetail,
    ArtistFanartOut,
    ArtistLinksOut,
    ArtistNeighbourOut,
    ArtistNeighboursOut,
    ArtistPage,
    ArtistSummary,
    BandMemberOut,
    BandMembersOut,
    CollectionDetailOut,
    CollectionItemOut,
    CollectionOut,
    CoveredSong,
    CoverOf,
    CoverOriginalIn,
    CoverOriginalsOut,
    HeardSoFarOut,
    ItemListensOut,
    LibrarySearchOut,
    RecentItem,
    SameTitleSong,
    SearchHit,
    SimilarArtistOut,
    SongListens,
    SongSource,
    SongVersion,
    SongVersionsOut,
    SourceSong,
    TagAlbum,
    TagDetail,
    TagOut,
    TracklistsOut,
    TracklistTrack,
    TrackOut,
    YearListens,
)
from plekstender.appears_on import credits
from plekstender.artist_countries import ArtistKey, artist_country, countries_for
from plekstender.countries import NAMES as COUNTRY_NAMES
from plekstender.db.instance import get_fanart_api_key
from plekstender.db.models import (
    Album,
    Artist,
    ArtistArtwork,
    BandMembers,
    FolderVideo,
    ItemTag,
    MediaFile,
    SimilarArtist,
    SongCover,
    Tag,
    Track,
    User,
    UserItemState,
    UserServer,
)
from plekstender.gigs.seen_live import seen_live, times_seen
from plekstender.history import heard, stats
from plekstender.plex.tv import PlexError
from plekstender.sync.parse import core_title, normalise_artist, normalise_title, without_suffixes
from plekstender.tags.lyrics_kinds import Kind, best
from plekstender.tags.read import LYRICS_READER
from plekstender.tags.scan import video_folder
from plekstender.worker import enqueue_band_members

router = APIRouter(prefix="/api/servers/{server_id}", tags=["library"])
photos_router = APIRouter(prefix="/api/band-member-photos", tags=["library"])

ArtistSort = Literal["title", "popularity", "plays", "rating", "added", "country"]
AlbumSort = Literal["artist", "title", "newest", "oldest", "added", "rating", "plays", "popularity"]
# (composite: a Plex mix's picture, its covers together)
IMAGE_PATH = re.compile(
    r"^/(?:library/metadata/\d+/(?:thumb|art|composite)|playlists/\d+/composite)(?:/\d+)?$"
)
IMAGE_SIZES = (64, 128, 256, 400, 600, 1000)


def visible(model: type[Artist] | type[Album] | type[Track], user_id: int, us: UserServer) -> Any:
    """Join condition: the item is in the user's libraries and their token can see it."""
    state = aliased(UserItemState)
    condition = and_(
        state.user_id == user_id,
        state.server_id == model.server_id,
        state.rating_key == model.rating_key,
    )
    where = (model.server_id == us.server_id, model.section_key.in_(us.music_section_keys))
    return state, condition, where


def plays_of(state: Any) -> Any:
    """Plays shown for an item: Plex's own count or the listens in the user's history
    (Plex plays plus imported Last.fm / ListenBrainz scrobbles), whichever is higher.
    Plex only knows plays from when it was in use; the history usually goes further back."""
    return func.greatest(state.view_count, state.listens)


def _like(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _album_count(user_id: int, us: UserServer) -> Any:
    state, cond, where = visible(Album, user_id, us)
    return (
        select(func.count())
        .select_from(Album)
        .join(state, cond)
        .where(*where, Album.artist_rating_key == Artist.rating_key)
        .scalar_subquery()
    )


def _artist_summary(row: Any) -> ArtistSummary:
    artist, user_rating, plays, album_count = row
    return ArtistSummary(
        rating_key=artist.rating_key,
        title=artist.title,
        thumb=artist.thumb,
        popularity=artist.popularity,
        user_rating=user_rating,
        plays=plays,
        album_count=album_count,
    )


@router.get("/library/artists", response_model=ArtistPage)
async def list_artists(
    server_id: int,
    db: DbDep,
    user: UserDep,
    q: str | None = Query(default=None, max_length=200),
    tag: int | None = None,
    sort: ArtistSort = "title",
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=60, ge=1, le=200),
) -> ArtistPage:
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Artist, user.id, us)
    filters: list[ColumnElement[bool]] = list(where)
    if q:
        filters.append(Artist.title.ilike(_like(q), escape="\\"))
    if tag is not None:
        filters.append(artist_has_tag(us.server_id, tag))

    if sort == "country":
        return await _artists_by_country(db, user.id, us, filters, offset, limit)

    orders: dict[str, list[Any]] = {
        "title": [func.lower(func.coalesce(Artist.title_sort, Artist.title))],
        "popularity": [Artist.popularity.desc().nulls_last()],
        "plays": [plays_of(state).desc()],
        "rating": [state.user_rating.desc().nulls_last()],
        "added": [Artist.added_at.desc().nulls_last()],
    }
    order = orders[sort]

    total = await db.scalar(
        select(func.count()).select_from(Artist).join(state, cond).where(*filters)
    )
    rows = await db.execute(
        select(Artist, state.user_rating, plays_of(state), _album_count(user.id, us))
        .join(state, cond)
        .where(*filters)
        .order_by(*order, Artist.rating_key)
        .offset(offset)
        .limit(limit)
    )
    return ArtistPage(
        items=[_artist_summary(r) for r in rows.all()],
        total=total or 0,
        offset=offset,
        limit=limit,
    )


async def _artists_by_country(
    db: DbDep,
    user_id: int,
    us: UserServer,
    filters: list[ColumnElement[bool]],
    offset: int,
    limit: int,
) -> ArtistPage:
    """The artists by country, A to Z by its name (those with no country, not known yet, last),
    then by name. A country is Plex's, else MusicBrainz's, which isn't a column, so the order is
    worked out for the whole list (names only) and the page cut from it."""
    state, cond, _ = visible(Artist, user_id, us)
    name_order = func.lower(func.coalesce(Artist.title_sort, Artist.title))
    everyone = (
        await db.execute(
            select(Artist.rating_key, Artist.title, Artist.mbid, Artist.name_key)
            .join(state, cond)
            .where(*filters)
            .order_by(name_order, Artist.rating_key)
        )
    ).all()
    found, _pending = await countries_for(db, us.server_id, [ArtistKey(*r) for r in everyone])
    # The name order above is kept within a country (the sort is stable).
    ordered = sorted(
        (r[0] for r in everyone),
        key=lambda k: (
            k not in found,
            COUNTRY_NAMES.get(found.get(k, ""), found.get(k, "")).lower(),
        ),
    )
    page = ordered[offset : offset + limit]
    rows = await db.execute(
        select(Artist, state.user_rating, plays_of(state), _album_count(user_id, us))
        .join(state, cond)
        .where(*filters, Artist.rating_key.in_(page))
    )
    by_key = {r[0].rating_key: r for r in rows.all()}
    items = []
    for key in page:
        if key in by_key:
            item = _artist_summary(by_key[key])
            item.country_code = found.get(key)
            items.append(item)
    return ArtistPage(items=items, total=len(ordered), offset=offset, limit=limit)


def _release_type() -> Any:
    """An album's release type in SQL, as `_release_types` works it out: its Subformat
    (Compilation, Live…) if Plex set one, else its Format (Album, EP, Single), else Album."""

    def first(kind: str) -> Any:
        return (
            select(func.min(Tag.name))
            .select_from(ItemTag)
            .join(Tag, ItemTag.tag_id == Tag.id)
            .where(
                ItemTag.server_id == Album.server_id,
                ItemTag.rating_key == Album.rating_key,
                Tag.kind == kind,
            )
            .correlate(Album)
            .scalar_subquery()
        )

    return func.coalesce(first("subformat"), first("format"), literal("Album"))


def album_has_tag(server_id: int, tag_id: int) -> ColumnElement[bool]:
    """The album has the tag, or its artist has it."""
    tagged = select(ItemTag.rating_key).where(
        ItemTag.server_id == server_id, ItemTag.tag_id == tag_id
    )
    return Album.rating_key.in_(tagged) | Album.artist_rating_key.in_(tagged)


def _album_order(state: Any, sort: AlbumSort) -> list[Any]:
    """How Library → Albums orders its albums (the album's key then breaks ties)."""
    by_title = func.lower(func.coalesce(Album.title_sort, Album.title))
    orders: dict[str, list[Any]] = {
        "artist": [
            func.lower(func.coalesce(Artist.title_sort, Artist.title)),
            Album.year.nulls_last(),
            by_title,
        ],
        "title": [by_title],
        "newest": [Album.year.desc().nulls_last(), by_title],
        "oldest": [Album.year.nulls_last(), by_title],
        "added": [Album.added_at.desc().nulls_last()],
        "rating": [state.user_rating.desc().nulls_last(), by_title],
        "plays": [plays_of(state).desc(), by_title],
        "popularity": [Album.popularity.desc().nulls_last(), by_title],
    }
    return orders[sort]


def _album_filters(
    us: UserServer, where: list[ColumnElement[bool]], q: str | None, tag: int | None
) -> list[ColumnElement[bool]]:
    """The albums searched (by album or artist) and filtered by genre, style or mood."""
    filters: list[ColumnElement[bool]] = list(where)
    if q:
        like = _like(q)
        filters.append(
            or_(Album.title.ilike(like, escape="\\"), Artist.title.ilike(like, escape="\\"))
        )
    if tag is not None:
        filters.append(album_has_tag(us.server_id, tag))
    return filters


@router.get("/library/albums", response_model=AlbumListPage)
async def list_albums(
    server_id: int,
    db: DbDep,
    user: UserDep,
    q: str | None = Query(default=None, max_length=200),
    tag: int | None = None,
    release_type: str | None = Query(default=None, max_length=40),
    sort: AlbumSort = "artist",
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=60, ge=1, le=200),
) -> AlbumListPage:
    """Every album, with its artist: searched (by album or artist), filtered by genre, style,
    or mood (the album's or its artist's) and by release type, and sorted."""
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Album, user.id, us)
    kind = _release_type()
    filters = _album_filters(us, where, q, tag)

    def query(*columns: Any) -> Any:
        return (
            select(*columns)
            .select_from(Album)
            .join(state, cond)
            .outerjoin(
                Artist,
                and_(
                    Artist.server_id == Album.server_id,
                    Artist.rating_key == Album.artist_rating_key,
                ),
            )
        )

    types = {
        name: n
        for name, n in (
            await db.execute(query(kind, func.count()).where(*filters).group_by(kind))
        ).all()
    }
    if release_type:
        filters.append(kind == release_type)
    total = await db.scalar(query(func.count()).where(*filters)) or 0
    rows = (
        await db.execute(
            query(Album.rating_key, Artist.rating_key, Artist.title)
            .where(*filters)
            .order_by(*_album_order(state, sort), Album.rating_key)
            .offset(offset)
            .limit(limit)
        )
    ).all()
    keys = [key for key, _, _ in rows]
    summaries = {
        a.rating_key: a
        for a in await _albums_with_lyrics(
            db, user, us.server_id, await _albums(db, user.id, us, Album.rating_key.in_(keys))
        )
    }
    return AlbumListPage(
        items=[
            TagAlbum(
                **summaries[key].model_dump(), artist_rating_key=artist_key, artist_title=artist
            )
            for key, artist_key, artist in rows
            if key in summaries
        ],
        total=total,
        offset=offset,
        limit=limit,
        types=types,
    )


LETTER_SORTS = ("artist", "title")
DECADE_SORTS = ("newest", "oldest")


# A letter with at least this many albums gets narrower jumps (at most this many of them).
PARTS_FROM = 20
MOST_PARTS = 10


def _folded(name: object) -> str:
    """A name's letters and digits, upper case and without accents ("Lá Roux" -> "LAROUX")."""
    plain = unicodedata.normalize("NFKD", str(name or "")).upper()
    return "".join(c for c in plain if "A" <= c <= "Z" or "0" <= c <= "9")


def letter_parts(names: list[tuple[int, object]]) -> list[AlbumIndexEntry]:
    """The narrower jumps under one letter, from its albums' names (with their positions, in
    order): by their first two letters; one of those holding over half of them is split by the
    first three instead. At most the ten biggest, in order; none for a letter with few albums,
    or when there'd be only one."""
    if len(names) < PARTS_FROM:
        return []

    def group(items: list[tuple[int, str]], depth: int) -> dict[str, list[tuple[int, str]]]:
        found: dict[str, list[tuple[int, str]]] = {}
        for position, name in items:
            found.setdefault(name[:depth] or name, []).append((position, name))
        return found

    items = [(p, _folded(n)) for p, n in names]
    groups = group(items, 2)
    big = max(groups, key=lambda k: len(groups[k]))
    if len(groups[big]) * 2 > len(items) and len(big) == 2:
        deeper = group(groups.pop(big), 3)
        if len(deeper) > 1:
            groups.update(deeper)
        else:
            groups[big] = next(iter(deeper.values()))
    if len(groups) < 2:
        return []
    kept = sorted(groups.items(), key=lambda kv: -len(kv[1]))[:MOST_PARTS]
    return [
        AlbumIndexEntry(label=label, position=found[0][0], count=len(found))
        for label, found in sorted(kept, key=lambda kv: kv[1][0][0])
    ]


def _letter(name: object) -> str:
    """The letter a name is listed under: its first, without accents; "#" for a number or
    anything else (symbols, other scripts)."""
    first = unicodedata.normalize("NFKD", str(name or "").strip()[:1]).upper()[:1]
    return first if "A" <= first <= "Z" else "#"


@router.get("/library/albums/index", response_model=list[AlbumIndexEntry])
async def album_index(
    server_id: int,
    db: DbDep,
    user: UserDep,
    q: str | None = Query(default=None, max_length=200),
    tag: int | None = None,
    release_type: str | None = Query(default=None, max_length=40),
    sort: AlbumSort = "artist",
) -> list[AlbumIndexEntry]:
    """Where each letter (by artist or by title) or decade (newest or oldest) starts in
    Library → Albums, for the same search, filters and sort: its position in the list, and how
    many albums are under it. Nothing for the other sorts (they have no such order)."""
    us = await get_user_server(db, user, server_id)
    if sort not in (*LETTER_SORTS, *DECADE_SORTS):
        return []
    state, cond, where = visible(Album, user.id, us)
    filters = _album_filters(us, where, q, tag)
    if release_type:
        filters.append(_release_type() == release_type)
    name = {
        "artist": func.coalesce(Artist.title_sort, Artist.title),
        "title": func.coalesce(Album.title_sort, Album.title),
    }.get(sort, Album.year)
    rows = (
        await db.execute(
            select(name)
            .select_from(Album)
            .join(state, cond)
            .outerjoin(
                Artist,
                and_(
                    Artist.server_id == Album.server_id,
                    Artist.rating_key == Album.artist_rating_key,
                ),
            )
            .where(*filters)
            .order_by(*_album_order(state, sort), Album.rating_key)
        )
    ).all()
    # Each label where its first album is (one that comes up again, as "#" can, counts for
    # the first).
    entries: dict[str, AlbumIndexEntry] = {}
    names: dict[str, list[tuple[int, object]]] = {}
    for position, (value,) in enumerate(rows):
        if sort in LETTER_SORTS:
            label = _letter(value)
            names.setdefault(label, []).append((position, value))
        else:
            label = f"{value // 10 * 10}s" if isinstance(value, int) and value else "?"
        if label in entries:
            entries[label].count += 1
        else:
            entries[label] = AlbumIndexEntry(label=label, position=position, count=1)
    # A letter with many albums: narrower jumps under it (not "#": numbers and symbols).
    for label, found in names.items():
        if label != "#":
            entries[label].parts = letter_parts(found)
    return list(entries.values())


def artist_has_tag(server_id: int, tag_id: int) -> ColumnElement[bool]:
    """The artist has the tag, or one of their albums has it. Plex puts most styles and
    moods on albums, so an artist's own tags alone would miss them."""
    tagged = select(ItemTag.rating_key).where(
        ItemTag.server_id == server_id, ItemTag.tag_id == tag_id
    )
    return Artist.rating_key.in_(tagged) | Artist.rating_key.in_(
        select(Album.artist_rating_key).where(
            Album.server_id == server_id, Album.rating_key.in_(tagged)
        )
    )


TagKind = Literal["genre", "mood", "style", "country"]
TAG_KINDS: tuple[str, ...] = ("genre", "style", "mood", "country")


@router.get("/library/tags", response_model=list[TagOut])
async def list_tags(
    server_id: int,
    db: DbDep,
    user: UserDep,
    kind: TagKind = "genre",
    limit: int = Query(default=100, ge=1, le=500),
) -> list[TagOut]:
    """Tags of the artists in your libraries (on the artist or one of their albums),
    counted by artist, most common first."""
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Artist, user.id, us)
    # Each artist's own tags, plus their albums' tags, as (artist, tag) pairs.
    own = select(ItemTag.rating_key.label("artist_key"), ItemTag.tag_id).where(
        ItemTag.server_id == us.server_id
    )
    via_albums = (
        select(Album.artist_rating_key.label("artist_key"), ItemTag.tag_id)
        .join(
            ItemTag,
            and_(ItemTag.server_id == Album.server_id, ItemTag.rating_key == Album.rating_key),
        )
        .where(Album.server_id == us.server_id, Album.artist_rating_key.is_not(None))
    )
    pairs = own.union(via_albums).subquery()
    count = func.count(Artist.rating_key)
    rows = await db.execute(
        select(Tag.id, Tag.kind, Tag.name, count)
        .join(pairs, pairs.c.tag_id == Tag.id)
        .join(
            Artist, and_(Artist.server_id == Tag.server_id, Artist.rating_key == pairs.c.artist_key)
        )
        .join(state, cond)
        .where(*where, Tag.server_id == us.server_id, Tag.kind == kind)
        .group_by(Tag.id)
        .order_by(count.desc(), Tag.name)
        .limit(limit)
    )
    return [TagOut(id=i, kind=k, name=n, count=c) for i, k, n, c in rows.all()]


@router.get("/library/recent", response_model=list[RecentItem])
async def recently_added(
    server_id: int,
    db: DbDep,
    user: UserDep,
    kind: Literal["album", "artist"] = "album",
    limit: int = Query(default=12, ge=1, le=60),
) -> list[RecentItem]:
    """Albums or artists most recently added to Plex (that you can see)."""
    us = await get_user_server(db, user, server_id)
    if kind == "artist":
        state, cond, where = visible(Artist, user.id, us)
        artists = await db.scalars(
            select(Artist)
            .join(state, cond)
            .where(*where, Artist.added_at.is_not(None))
            .order_by(Artist.added_at.desc(), Artist.rating_key.desc())
            .limit(limit)
        )
        return [
            RecentItem(
                rating_key=a.rating_key,
                title=a.title,
                subtitle=None,
                thumb=a.thumb,
                added_at=a.added_at,
            )
            for a in artists
        ]
    state, cond, where = visible(Album, user.id, us)
    owner = aliased(Artist)
    rows = await db.execute(
        select(Album, owner.title)
        .join(state, cond)
        .outerjoin(
            owner,
            and_(owner.server_id == Album.server_id, owner.rating_key == Album.artist_rating_key),
        )
        .where(*where, Album.added_at.is_not(None))
        .order_by(Album.added_at.desc(), Album.rating_key.desc())
        .limit(limit)
    )
    return [
        RecentItem(
            rating_key=a.rating_key,
            title=a.title,
            subtitle=artist,
            thumb=a.thumb,
            added_at=a.added_at,
        )
        for a, artist in rows.all()
    ]


TagSort = Literal["plays", "rating", "year", "name"]
TAG_PAGE_LIMIT = 240


@router.get("/library/tags/{tag_id}", response_model=TagDetail)
async def get_tag(
    server_id: int, tag_id: int, db: DbDep, user: UserDep, sort: TagSort = "plays"
) -> TagDetail:
    """A genre's, style's or mood's page: the artists and albums with it, and the tags
    most often found with it."""
    us = await get_user_server(db, user, server_id)
    tag = await db.get(Tag, tag_id)
    if tag is None or tag.server_id != us.server_id or tag.kind not in TAG_KINDS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tag not found")

    # Artists: tagged themselves or on an album.
    state, cond, where = visible(Artist, user.id, us)
    artist_filters = (*where, artist_has_tag(us.server_id, tag_id))
    name = func.lower(func.coalesce(Artist.title_sort, Artist.title))
    artist_orders: dict[str, list[Any]] = {
        "plays": [plays_of(state).desc(), Artist.popularity.desc().nulls_last()],
        "rating": [state.user_rating.desc().nulls_last(), plays_of(state).desc()],
        "year": [name],
        "name": [name],
    }
    artist_total = await db.scalar(
        select(func.count()).select_from(Artist).join(state, cond).where(*artist_filters)
    )
    artist_rows = await db.execute(
        select(Artist, state.user_rating, plays_of(state), _album_count(user.id, us))
        .join(state, cond)
        .where(*artist_filters)
        .order_by(*artist_orders[sort], Artist.rating_key)
        .limit(TAG_PAGE_LIMIT)
    )

    # Albums: tagged themselves.
    a_state, a_cond, a_where = visible(Album, user.id, us)
    album_filters = (
        *a_where,
        Album.rating_key.in_(
            select(ItemTag.rating_key).where(
                ItemTag.server_id == us.server_id, ItemTag.tag_id == tag_id
            )
        ),
    )
    album_orders: dict[str, list[Any]] = {
        "plays": [plays_of(a_state).desc(), Album.popularity.desc().nulls_last()],
        "rating": [a_state.user_rating.desc().nulls_last(), plays_of(a_state).desc()],
        "year": [Album.year.desc().nulls_last(), Album.title],
        "name": [func.lower(func.coalesce(Album.title_sort, Album.title))],
    }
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
                    owner.server_id == Album.server_id,
                    owner.rating_key == Album.artist_rating_key,
                ),
            )
            .where(*album_filters)
            .order_by(*album_orders[sort], Album.rating_key)
            .limit(TAG_PAGE_LIMIT)
        )
    ).all()
    types = await _release_types(db, us.server_id, [a.rating_key for a, *_ in album_rows])

    return TagDetail(
        id=tag.id,
        kind=tag.kind,
        name=tag.name,
        artist_count=artist_total or 0,
        album_count=album_total or 0,
        artists=[_artist_summary(r) for r in artist_rows.all()],
        albums=[
            TagAlbum(
                rating_key=a.rating_key,
                title=a.title,
                year=a.year,
                thumb=a.thumb,
                popularity=a.popularity,
                critic_rating=a.critic_rating,
                track_count=a.track_count,
                user_rating=rating,
                plays=plays,
                release_type=types.get(a.rating_key, "Album"),
                artist_rating_key=a.artist_rating_key,
                artist_title=artist_title,
            )
            for a, rating, plays, artist_title in album_rows
        ],
        related=await _related_tags(db, user.id, us, tag_id),
    )


async def _related_tags(
    db: DbDep, user_id: int, us: UserServer, tag_id: int, limit: int = 16
) -> list[TagOut]:
    """Genres, styles and moods most often on the same artists and albums as this tag
    (the ones you can see), with how many items share them."""
    other = aliased(ItemTag)
    mine = aliased(ItemTag)
    shared = func.count(other.rating_key)
    rows = await db.execute(
        select(Tag.id, Tag.kind, Tag.name, shared)
        .select_from(mine)
        .join(
            other,
            and_(other.server_id == mine.server_id, other.rating_key == mine.rating_key),
        )
        .join(Tag, Tag.id == other.tag_id)
        .join(
            UserItemState,
            and_(
                UserItemState.user_id == user_id,
                UserItemState.server_id == mine.server_id,
                UserItemState.rating_key == mine.rating_key,
                UserItemState.section_key.in_(us.music_section_keys),
            ),
        )
        .where(
            mine.server_id == us.server_id,
            mine.tag_id == tag_id,
            other.tag_id != tag_id,
            Tag.kind.in_(("genre", "style", "mood")),
        )
        .group_by(Tag.id)
        .order_by(shared.desc(), Tag.name)
        .limit(limit)
    )
    return [TagOut(id=i, kind=k, name=n, count=c) for i, k, n, c in rows.all()]


RELEASE_KINDS = ("format", "subformat")


async def _tags_for(db: DbDep, server_id: int, rating_key: int) -> list[TagOut]:
    """Genres, moods, styles and countries (release formats are shown as a type instead)."""
    rows = await db.execute(
        select(Tag.id, Tag.kind, Tag.name)
        .join(ItemTag, ItemTag.tag_id == Tag.id)
        .where(
            ItemTag.server_id == server_id,
            ItemTag.rating_key == rating_key,
            Tag.kind.not_in(RELEASE_KINDS),
        )
        .order_by(Tag.kind, Tag.name)
    )
    return [TagOut(id=i, kind=k, name=n) for i, k, n in rows.all()]


async def _release_types(db: DbDep, server_id: int, keys: list[int]) -> dict[int, str]:
    """Each album's release type: its Subformat (Compilation, Live…) if Plex set one,
    else its Format (Album, EP, Single)."""
    if not keys:
        return {}
    rows = await db.execute(
        select(ItemTag.rating_key, Tag.kind, Tag.name)
        .join(Tag, ItemTag.tag_id == Tag.id)
        .where(
            ItemTag.server_id == server_id,
            ItemTag.rating_key.in_(keys),
            Tag.kind.in_(RELEASE_KINDS),
        )
        .order_by(Tag.name)
    )
    found: dict[int, dict[str, str]] = {}
    for key, kind, name in rows.all():
        found.setdefault(key, {}).setdefault(kind, name)
    return {
        key: tags.get("subformat") or tags.get("format") or "Album" for key, tags in found.items()
    }


VIDEO_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}


async def album_videos(db: DbDep, server_id: int, album_keys: list[int]) -> dict[int, FolderVideo]:
    """Each album's video cover (copied by the scan): one in the folder its songs are in, else
    in the folder above (an album split into CD1, CD2...)."""
    if not album_keys:
        return {}
    videos: dict[str, FolderVideo] = {}
    for video in await db.scalars(
        select(FolderVideo).where(
            FolderVideo.server_id == server_id, FolderVideo.stored.is_not(None)
        )
    ):
        videos.setdefault(str(PurePosixPath(video.path).parent), video)
    if not videos:
        return {}
    rows = await db.execute(
        select(Track.album_rating_key, MediaFile.path)
        .join(
            Track,
            and_(Track.server_id == MediaFile.server_id, Track.rating_key == MediaFile.rating_key),
        )
        .where(MediaFile.server_id == server_id, Track.album_rating_key.in_(album_keys))
    )
    found: dict[int, FolderVideo] = {}
    for album_key, path in rows.all():
        if album_key is None or album_key in found:
            continue
        folder = PurePosixPath(path).parent
        match = videos.get(str(folder)) or (
            videos.get(str(folder.parent)) if str(folder.parent) != "." else None
        )
        if match is not None:
            found[album_key] = match
    return found


async def play_ranks(db: DbDep, user_id: int, us: UserServer, keys: list[int]) -> dict[int, float]:
    """Where each of these albums stands among the albums the person has played: 0 for the
    least played to 1 for the most (the same plays share a rank, so the many albums played
    once all come first). Albums with no plays aren't ranked."""
    if not keys:
        return {}
    state, cond, where = visible(Album, user_id, us)
    ranked = (
        select(
            Album.rating_key.label("key"),
            func.percent_rank().over(order_by=plays_of(state)).label("rank"),
        )
        .select_from(Album)
        .join(state, cond)
        .where(*where, plays_of(state) > 0)
        .subquery()
    )
    rows = await db.execute(select(ranked.c.key, ranked.c.rank).where(ranked.c.key.in_(keys)))
    return {key: float(rank) for key, rank in rows.all()}


async def _albums(db: DbDep, user_id: int, us: UserServer, *filters: Any) -> list[AlbumSummary]:
    state, cond, where = visible(Album, user_id, us)
    rows = await db.execute(
        select(Album, state.user_rating, plays_of(state))
        .join(state, cond)
        .where(*where, *filters)
        .order_by(Album.year.nulls_last(), Album.title)
    )
    found = rows.all()
    types = await _release_types(db, us.server_id, [a.rating_key for a, _, _ in found])
    videos = await album_videos(db, us.server_id, [a.rating_key for a, _, _ in found])
    ranks = await play_ranks(db, user_id, us, [a.rating_key for a, _, _ in found])
    return [
        AlbumSummary(
            rating_key=a.rating_key,
            title=a.title,
            year=a.year,
            thumb=a.thumb,
            popularity=a.popularity,
            critic_rating=a.critic_rating,
            track_count=a.track_count,
            user_rating=rating,
            plays=plays,
            play_rank=ranks.get(a.rating_key),
            release_type=types.get(a.rating_key, "Album"),
            video=(
                f"/api/servers/{us.id}/library/albums/{a.rating_key}/video"
                if a.rating_key in videos
                else None
            ),
        )
        for a, rating, plays in found
    ]


# --- which songs have lyrics (a preference: small icons on rows) ---------------------------

# The music files that have been read for lyrics (the same as the Lyrics page counts).
_READ_FOR_LYRICS = (MediaFile.reader >= LYRICS_READER, MediaFile.error.is_(None))


def wants_lyrics_icons(user: User) -> bool:
    return (user.preferences or {}).get("lyrics_icons") is True


async def _with_lyrics(
    db: DbDep, user: User, server_id: int, tracks: list[TrackOut]
) -> list[TrackOut]:
    """Marks each song with the best lyrics its files have (when the user wants the icons).
    Songs without a file read for lyrics are left unmarked."""
    if not tracks or not wants_lyrics_icons(user):
        return tracks
    rows = await db.execute(
        select(MediaFile.rating_key, MediaFile.lyrics).where(
            MediaFile.server_id == server_id,
            MediaFile.rating_key.in_([t.rating_key for t in tracks]),
            *_READ_FOR_LYRICS,
        )
    )
    found: dict[int, Kind | None] = {}
    for key, kind in rows.all():
        if key is not None:
            found[key] = best(found.get(key), cast("Kind | None", kind))
    for track in tracks:
        if track.rating_key in found:
            track.lyrics = found[track.rating_key] or "none"
    return tracks


async def _albums_with_lyrics(
    db: DbDep, user: User, server_id: int, albums: list[AlbumSummary]
) -> list[AlbumSummary]:
    """How many of each album's songs have lyrics in their files (when the user wants the
    icons). Albums none of whose files have been read are left unmarked."""
    if not albums or not wants_lyrics_icons(user):
        return albums
    read = (
        select(MediaFile.rating_key, func.bool_or(MediaFile.lyrics.is_not(None)).label("has"))
        .where(MediaFile.server_id == server_id, *_READ_FOR_LYRICS)
        .group_by(MediaFile.rating_key)
        .subquery()
    )
    rows = await db.execute(
        select(
            Track.album_rating_key,
            func.count(),
            func.count(read.c.rating_key),
            func.count().filter(read.c.has),
        )
        .outerjoin(read, read.c.rating_key == Track.rating_key)
        .where(
            Track.server_id == server_id,
            Track.album_rating_key.in_([a.rating_key for a in albums]),
        )
        .group_by(Track.album_rating_key)
    )
    counts = {key: (songs, known, has) for key, songs, known, has in rows.all()}
    for album in albums:
        songs, known, has = counts.get(album.rating_key, (0, 0, 0))
        if known:
            album.lyrics = AlbumLyricsOut(songs=songs, with_lyrics=has)
    return albums


def _track_out(track: Track, rating: float | None, plays: int, album: Album | None) -> TrackOut:
    return TrackOut(
        rating_key=track.rating_key,
        title=track.title,
        original_title=track.original_title,
        disc=track.disc,
        number=track.number,
        duration_ms=track.duration_ms,
        popularity=track.popularity,
        user_rating=rating,
        plays=plays,
        album_rating_key=track.album_rating_key,
        album_title=album.title if album else None,
        album_thumb=album.thumb if album else None,
        artist_rating_key=track.artist_rating_key,
    )


async def _top_tracks(
    db: DbDep, user_id: int, us: UserServer, artist_key: int, limit: int = 10
) -> list[TrackOut]:
    """Most popular songs, with releases of the same song (remasters...) listed once."""
    state, cond, where = visible(Track, user_id, us)
    ranked = (
        select(
            Track.rating_key.label("rating_key"),
            func.row_number()
            .over(
                partition_by=Track.title_norm,
                order_by=(Track.popularity.desc().nulls_last(), Track.rating_key),
            )
            .label("rn"),
        )
        .join(state, cond)
        .where(*where, Track.artist_rating_key == artist_key)
        .subquery()
    )
    state2, cond2, _ = visible(Track, user_id, us)
    rows = await db.execute(
        select(Track, state2.user_rating, plays_of(state2), Album)
        .join(ranked, and_(ranked.c.rating_key == Track.rating_key, ranked.c.rn == 1))
        .join(state2, cond2)
        .outerjoin(
            Album,
            and_(Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key),
        )
        .where(Track.server_id == us.server_id)
        .order_by(Track.popularity.desc().nulls_last(), Track.title)
        .limit(limit)
    )
    return [_track_out(t, r, p, a) for t, r, p, a in rows.all()]


TzQuery = Annotated[str, Query(max_length=64, description="IANA time zone for yearly counts")]


def _zone(name: str) -> ZoneInfo:
    try:
        return stats.zone(name)
    except stats.StatsError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def _listens_out(found: stats.ItemListens) -> ItemListensOut:
    return ItemListensOut(
        listens=found.listens,
        first_at=found.first_at,
        last_at=found.last_at,
        years=[YearListens(year=y, listens=n) for y, n in found.years],
        songs=[SongListens(name=name, listens=n) for name, n in found.songs],
        artist_keys=found.artist_keys,
        album_key=found.album_key,
    )


def _with_listens(
    tracks: list[TrackOut], titles: dict[int, str], found: stats.ItemListens
) -> list[TrackOut]:
    for track in tracks:
        track.listens = found.by_track_key.get(titles.get(track.rating_key, ""), 0)
    return tracks


@dataclass
class _Original:
    """A cover's original in the library: its artist, and the song's releases there."""

    artist_rating_key: int | None
    rating_key: int | None  # its oldest release
    album_rating_key: int | None
    versions: int


async def _originals(
    db: DbDep, user_id: int, us: UserServer, wanted: set[tuple[str, str | None]]
) -> dict[tuple[str, str | None], _Original]:
    """For (original artist, original title) pairs: the artist in the library (by normalised
    name), and the song by them there (by the title without "(Remastered)"-style suffixes,
    as Song versions counts its releases)."""
    keys = {normalise_artist(name) for name, _ in wanted}
    if not keys:
        return {}
    a_state, a_cond, a_where = visible(Artist, user_id, us)
    artists = {
        key: rk
        for key, rk in (
            await db.execute(
                select(Artist.name_key, Artist.rating_key)
                .join(a_state, a_cond)
                .where(*a_where, Artist.name_key.in_(keys))
                .order_by(Artist.rating_key)
            )
        ).all()
        if key is not None
    }
    t_state, t_cond, t_where = visible(Track, user_id, us)
    rows = await db.execute(
        select(Track.rating_key, Track.title, Track.artist_key, Track.album_rating_key, Album.year)
        .join(t_state, t_cond)
        .outerjoin(
            Album,
            and_(Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key),
        )
        .where(*t_where, Track.artist_key.in_(keys))
    )
    songs: dict[tuple[str | None, str], list[tuple[int, int, int | None]]] = {}
    for rk, track_title, artist_key, album_key, year in rows.all():
        songs.setdefault((artist_key, core_title(track_title)), []).append(
            (year if year is not None else 9999, rk, album_key)
        )
    out: dict[tuple[str, str | None], _Original] = {}
    for name, title in wanted:
        key = normalise_artist(name)
        releases = sorted(songs.get((key, core_title(title)), [])) if title else []
        oldest = releases[0] if releases else None
        out[(name, title)] = _Original(
            artists.get(key),
            oldest[1] if oldest else None,
            oldest[2] if oldest else None,
            len(releases),
        )
    return out


def _cover_of(cover: SongCover, original: _Original | None) -> CoverOf:
    return CoverOf(
        artist=cover.original_artist,
        title=cover.original_title,
        url=cover.original_url,
        cover_url=cover.performance_url,
        source=cover.source,
        artist_rating_key=original.artist_rating_key if original else None,
        original_rating_key=original.rating_key if original else None,
        original_album_rating_key=original.album_rating_key if original else None,
        original_versions=original.versions if original else 0,
    )


async def _with_covers(db: DbDep, user_id: int, us: UserServer, tracks: list[TrackOut]) -> None:
    """Marks the songs that are covers (SecondHandSongs or MusicBrainz: looked up by the
    worker when an admin turned it on), with whose song they are and where that is in the
    library."""
    if not tracks:
        return
    rows = await db.execute(
        select(Track.rating_key, SongCover)
        .join(
            SongCover,
            and_(
                SongCover.artist_key == Track.artist_key, SongCover.title_norm == Track.title_norm
            ),
        )
        .where(
            Track.server_id == us.server_id,
            Track.rating_key.in_([t.rating_key for t in tracks]),
            SongCover.status == "cover",
            SongCover.original_url.is_not(None),  # not still waiting to hear whose song
        )
    )
    covers = {key: cover for key, cover in rows.all()}
    originals = await _originals(
        db,
        user_id,
        us,
        {(c.original_artist, c.original_title) for c in covers.values() if c.original_artist},
    )
    for track in tracks:
        if cover := covers.get(track.rating_key):
            original = (
                originals.get((cover.original_artist, cover.original_title))
                if cover.original_artist
                else None
            )
            track.cover_of = _cover_of(cover, original)


async def _with_seen_live(
    db: DbDep, user_id: int, tracks: list[TrackOut], artist: str | None
) -> list[TrackOut]:
    """Marks the songs played at gigs the user went to (by the album's or the song's artist)."""
    seen = await seen_live(db, user_id)
    if seen:
        for track in tracks:
            track.seen_live = times_seen(seen, [artist, track.original_title], track.title)
    return tracks


async def _title_norms(db: DbDep, server_id: int, keys: list[int]) -> dict[int, str]:
    if not keys:
        return {}
    rows = await db.execute(
        select(Track.rating_key, Track.title_norm).where(
            Track.server_id == server_id, Track.rating_key.in_(keys)
        )
    )
    return {k: t for k, t in rows.all()}


SEARCH_EACH = 6  # results of each kind


@router.get("/library/search", response_model=LibrarySearchOut)
async def search_library(
    server_id: int,
    db: DbDep,
    user: UserDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
) -> LibrarySearchOut:
    """Artists, albums and songs whose names contain the text (names starting with it first,
    then the most popular), for the header's search."""
    us = await get_user_server(db, user, server_id)
    like = _like(q.strip())
    starts = f"{like[1:]}"  # the text, then anything

    def ranked(column: Any, popularity: Any) -> tuple[Any, ...]:
        return (
            (func.lower(column) == q.strip().lower()).desc(),
            column.ilike(starts, escape="\\").desc(),
            popularity.desc().nulls_last(),
            column,
        )

    a_state, a_cond, a_where = visible(Artist, user.id, us)
    artists = (
        await db.scalars(
            select(Artist)
            .join(a_state, a_cond)
            .where(*a_where, Artist.title.ilike(like, escape="\\"))
            .order_by(*ranked(Artist.title, Artist.popularity))
            .limit(SEARCH_EACH)
        )
    ).all()
    owner = aliased(Artist)
    al_state, al_cond, al_where = visible(Album, user.id, us)
    albums = (
        await db.execute(
            select(Album, owner.title)
            .join(al_state, al_cond)
            .outerjoin(
                owner,
                and_(
                    owner.server_id == Album.server_id, owner.rating_key == Album.artist_rating_key
                ),
            )
            .where(*al_where, Album.title.ilike(like, escape="\\"))
            .order_by(*ranked(Album.title, Album.popularity))
            .limit(SEARCH_EACH)
        )
    ).all()
    t_state, t_cond, t_where = visible(Track, user.id, us)
    song_artist = aliased(Artist)
    song_album = aliased(Album)
    # One release a song (the most popular).
    songs = (
        await db.execute(
            select(Track, song_artist.title, song_album)
            .ext(distinct_on(Track.artist_key, Track.title_norm))
            .join(t_state, t_cond)
            .outerjoin(
                song_artist,
                and_(
                    song_artist.server_id == Track.server_id,
                    song_artist.rating_key == Track.artist_rating_key,
                ),
            )
            .outerjoin(
                song_album,
                and_(
                    song_album.server_id == Track.server_id,
                    song_album.rating_key == Track.album_rating_key,
                ),
            )
            .where(*t_where, Track.title.ilike(like, escape="\\"))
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
            SearchHit(rating_key=a.rating_key, title=a.title, thumb=a.thumb, subtitle=None)
            for a in artists
        ],
        albums=[
            SearchHit(rating_key=a.rating_key, title=a.title, thumb=a.thumb, subtitle=artist)
            for a, artist in albums
        ],
        songs=[
            SearchHit(
                rating_key=t.rating_key,
                title=t.title,
                thumb=album.thumb if album else None,
                subtitle=" · ".join(
                    x for x in (t.original_title or artist, album.title if album else None) if x
                )
                or None,
                album_rating_key=t.album_rating_key,
            )
            for t, artist, album in songs
        ],
    )


@router.get("/library/artists/{rating_key}/neighbours", response_model=ArtistNeighboursOut)
async def artist_neighbours(
    server_id: int, rating_key: int, db: DbDep, user: UserDep
) -> ArtistNeighboursOut:
    """The artists just before and after this one, by name as the library lists them (to
    step through artist pages)."""
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Artist, user.id, us)
    name = func.lower(func.coalesce(Artist.title_sort, Artist.title))
    here = (
        await db.execute(
            select(name, Artist.rating_key)
            .join(state, cond)
            .where(*where, Artist.rating_key == rating_key)
        )
    ).first()
    if here is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    key = tuple_(name, Artist.rating_key)
    at = tuple_(literal(here[0]), literal(here[1]))

    async def one(before: bool) -> ArtistNeighbourOut | None:
        order = (name.desc(), Artist.rating_key.desc()) if before else (name, Artist.rating_key)
        row = (
            await db.execute(
                select(Artist.rating_key, Artist.title)
                .join(state, cond)
                .where(*where, key < at if before else key > at)
                .order_by(*order)
                .limit(1)
            )
        ).first()
        return ArtistNeighbourOut(rating_key=row[0], title=row[1]) if row else None

    return ArtistNeighboursOut(previous=await one(True), next=await one(False))


@router.get("/library/artists/{rating_key}/appears-on", response_model=AppearsOnOut)
async def get_artist_appears_on(
    server_id: int, rating_key: int, db: DbDep, user: UserDep
) -> AppearsOnOut:
    """Others' albums the artist is on: compilations of several artists, and songs that credit
    them as a guest (in the track artist, or in the title: "Song (feat. Them)")."""
    us = await get_user_server(db, user, server_id)
    a_state, a_cond, a_where = visible(Artist, user.id, us)
    artist = await db.scalar(
        select(Artist).join(a_state, a_cond).where(*a_where, Artist.rating_key == rating_key)
    )
    if artist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    key = normalise_artist(artist.title)
    # A rough match in SQL (the name's longest word), then the exact one.
    words = sorted(re.findall(r"\w+", artist.title.lower()), key=len, reverse=True)
    rough: list[ColumnElement[bool]] = [Track.artist_key == key]
    if words:
        like = _like(words[0])
        rough += [
            Track.original_title.ilike(like, escape="\\"),
            Track.title.ilike(like, escape="\\"),
        ]
    t_state, t_cond, t_where = visible(Track, user.id, us)
    rows = (
        await db.execute(
            select(
                Track.rating_key,
                Track.title,
                Track.artist_key,
                Track.original_title,
                Track.album_rating_key,
                Track.disc,
                Track.number,
            )
            .join(t_state, t_cond)
            .where(
                *t_where,
                Track.album_rating_key.is_not(None),
                # Not on their own albums.
                or_(Track.artist_rating_key.is_(None), Track.artist_rating_key != rating_key),
                or_(*rough),
            )
        )
    ).all()
    # The library's artists, whose names aren't split: "Simon & Garfunkel" isn't "Simon".
    known = frozenset(
        k
        for k in await db.scalars(
            select(Artist.name_key).where(Artist.server_id == us.server_id).distinct()
        )
        if k
    )
    songs: dict[int, list[Any]] = {}
    for row in rows:
        if credits(key, row.artist_key, row.original_title, row.title, known):
            songs.setdefault(row.album_rating_key, []).append(row)
    if not songs:
        return AppearsOnOut(albums=[])
    summaries = {
        a.rating_key: a for a in await _albums(db, user.id, us, Album.rating_key.in_(list(songs)))
    }
    album_artists = (
        await db.execute(
            select(Album.rating_key, Album.artist_rating_key, Artist.title)
            .outerjoin(
                Artist,
                and_(
                    Artist.server_id == Album.server_id,
                    Artist.rating_key == Album.artist_rating_key,
                ),
            )
            .where(Album.server_id == us.server_id, Album.rating_key.in_(list(songs)))
        )
    ).all()
    albums = [
        AppearsOnAlbum(
            **summaries[album_key].model_dump(),
            artist_rating_key=artist_key,
            artist_title=artist_title,
            songs=[
                AppearsOnSong(rating_key=r.rating_key, title=r.title)
                for r in sorted(songs[album_key], key=lambda r: (r.disc or 1, r.number or 0))
            ],
        )
        for album_key, artist_key, artist_title in album_artists
        if album_key in summaries
    ]
    albums.sort(key=lambda a: (-(a.year or 0), a.title.lower()))
    return AppearsOnOut(albums=albums)


@router.get("/library/artists/{rating_key}/covers", response_model=ArtistCoversOut)
async def get_artist_covers(
    server_id: int, rating_key: int, db: DbDep, user: UserDep
) -> ArtistCoversOut:
    """The artist's covers of other people's songs, and their songs others covered, as Cover
    songs found them in the library."""
    us = await get_user_server(db, user, server_id)
    a_state, a_cond, a_where = visible(Artist, user.id, us)
    artist = await db.scalar(
        select(Artist).join(a_state, a_cond).where(*a_where, Artist.rating_key == rating_key)
    )
    if artist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    key = normalise_artist(artist.title)
    t_state, t_cond, t_where = visible(Track, user.id, us)
    with_album = and_(
        Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key
    )
    decided = (SongCover.status == "cover", SongCover.original_url.is_not(None))

    def oldest(rows: Any, song: Any) -> list[Any]:
        """One row per song: its oldest release."""
        firsts: dict[Any, Any] = {}
        for row in sorted(rows, key=lambda r: (r.year if r.year is not None else 9999, r.rk)):
            firsts.setdefault(song(row), row)
        return list(firsts.values())

    # Their covers.
    mine = oldest(
        (
            await db.execute(
                select(
                    Track.rating_key.label("rk"),
                    Track.title,
                    Track.title_norm,
                    Track.artist_key,
                    Track.original_title.label("track_artist"),
                    Track.album_rating_key,
                    Album.title.label("album_title"),
                    Album.year,
                    SongCover,
                )
                .join(t_state, t_cond)
                .join(
                    SongCover,
                    and_(
                        SongCover.artist_key == Track.artist_key,
                        SongCover.title_norm == Track.title_norm,
                    ),
                )
                .outerjoin(Album, with_album)
                # Their songs: on their albums, whoever the track credits ("Elvis Presley & the
                # Jordanaires"), or credited to them on others' (a compilation).
                .where(
                    *t_where,
                    or_(Track.artist_rating_key == rating_key, Track.artist_key == key),
                    *decided,
                )
            )
        ).all(),
        lambda r: r.title_norm,
    )
    # Their songs, covered: covers whose original artist is them (a rough match in SQL, then
    # the exact one), and those covers' recordings in the library.
    words = sorted(re.findall(r"\w+", artist.title.lower()), key=len, reverse=True)
    theirs = []
    if words:
        theirs = [
            c
            for c in await db.scalars(
                select(SongCover).where(
                    *decided, SongCover.original_artist.ilike(_like(words[0]), escape="\\")
                )
            )
            if c.original_artist and normalise_artist(c.original_artist) == key
        ]
    by_song = {(c.artist_key, c.title_norm): c for c in theirs if c.artist_key != key}
    covered = []
    if by_song:
        covered = (
            oldest(
                (
                    await db.execute(
                        select(
                            Track.rating_key.label("rk"),
                            Track.title,
                            Track.title_norm,
                            Track.artist_key,
                            Track.original_title.label("track_artist"),
                            Track.artist_rating_key,
                            Track.album_rating_key,
                            Album.title.label("album_title"),
                            Album.year,
                        )
                        .join(t_state, t_cond)
                        .outerjoin(Album, with_album)
                        .where(
                            *t_where, tuple_(Track.artist_key, Track.title_norm).in_(list(by_song))
                        )
                    )
                ).all(),
                lambda r: (r.artist_key, r.title_norm),
            )
            if by_song
            else []
        )
    # Who covered them, and who the covers credit when it isn't the page's artist (Various
    # Artists, "Radiohead & Friends"): the artists in the library, by name.
    names: dict[str, tuple[int, str]] = {}
    credited = {r.artist_key for r in covered} | {r.artist_key for r in mine if r.artist_key != key}
    if credited:
        names = {
            k: (rk, title)
            for k, rk, title in (
                await db.execute(
                    select(Artist.name_key, Artist.rating_key, Artist.title)
                    .join(a_state, a_cond)
                    .where(*a_where, Artist.name_key.in_(credited))
                )
            ).all()
            if k is not None
        }
    originals = await _originals(
        db,
        user.id,
        us,
        {
            (r.SongCover.original_artist, r.SongCover.original_title)
            for r in mine
            if r.SongCover.original_artist
        }
        | {(artist.title, by_song[(r.artist_key, r.title_norm)].original_title) for r in covered},
    )
    out_mine = [
        ArtistCover(
            rating_key=r.rk,
            title=r.title,
            artist=(r.track_artist or (names[r.artist_key][1] if r.artist_key in names else None))
            if r.artist_key != key
            else None,
            artist_rating_key=names[r.artist_key][0]
            if r.artist_key != key and r.artist_key in names
            else None,
            album_rating_key=r.album_rating_key,
            album_title=r.album_title,
            year=r.year,
            cover_of=_cover_of(
                r.SongCover,
                originals.get((r.SongCover.original_artist, r.SongCover.original_title))
                if r.SongCover.original_artist
                else None,
            ),
        )
        for r in mine
    ]
    out_covered = []
    for r in covered:
        cover = by_song[(r.artist_key, r.title_norm)]
        own = originals.get((artist.title, cover.original_title))
        who = names.get(r.artist_key)
        out_covered.append(
            CoveredSong(
                rating_key=r.rk,
                title=r.title,
                artist=r.track_artist or (who[1] if who else None),
                artist_rating_key=who[0] if who else None,
                album_rating_key=r.album_rating_key,
                album_title=r.album_title,
                year=r.year,
                original_title=cover.original_title,
                original_rating_key=own.rating_key if own else None,
                original_album_rating_key=own.album_rating_key if own else None,
                original_versions=own.versions if own else 0,
                cover_url=cover.performance_url,
                source=cover.source,
            )
        )
    return ArtistCoversOut(covers=out_mine, covered=out_covered)


@router.get("/library/artists/{rating_key}/members", response_model=BandMembersOut)
async def get_artist_members(
    server_id: int, rating_key: int, db: DbDep, user: UserDep
) -> BandMembersOut:
    """A band's members, current ones first, with a short Wikipedia summary and photo each.
    Looked up by the worker the first time (and once a month): "looking" until then."""
    us = await get_user_server(db, user, server_id)
    a_state, a_cond, a_where = visible(Artist, user.id, us)
    artist = await db.scalar(
        select(Artist).join(a_state, a_cond).where(*a_where, Artist.rating_key == rating_key)
    )
    if artist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    if not artist.mbid or not musicbrainz.MBID.fullmatch(artist.mbid):
        return BandMembersOut(status="none", members=[])
    row = await db.get(BandMembers, artist.mbid)
    if band_members.due(row, dt.datetime.now(dt.UTC)):
        await enqueue_band_members(artist.mbid)
    if row is None:
        return BandMembersOut(status="looking", members=[])
    if not row.is_group:
        return BandMembersOut(status="none", members=[])
    # Members who are artists in the library too (by MusicBrainz ID, else by name).
    mbids = [m["mbid"] for m in row.members]
    names = [normalise_artist(m["name"]) for m in row.members]
    in_library: dict[str, int] = {}
    for key, mbid, name_key in await db.execute(
        select(Artist.rating_key, Artist.mbid, Artist.name_key)
        .join(a_state, a_cond)
        .where(*a_where, or_(Artist.mbid.in_(mbids), Artist.name_key.in_(names)))
    ):
        if mbid:
            in_library.setdefault(mbid, key)
        if name_key:
            in_library.setdefault(f"name:{name_key}", key)
    return BandMembersOut(
        status="done",
        members=[
            BandMemberOut(
                mbid=m["mbid"],
                name=m["name"],
                instruments=m.get("instruments") or [],
                begin=m.get("begin"),
                end=m.get("end"),
                current=bool(m.get("current")),
                founder=bool(m.get("founder")),
                rating_key=in_library.get(m["mbid"])
                or in_library.get(f"name:{normalise_artist(m['name'])}"),
                bio=m.get("bio"),
                page_url=m.get("page_url"),
                photo=f"/api/band-member-photos/{m['mbid']}" if m.get("photo") else None,
                photo_page=m.get("photo_page"),
            )
            for m in row.members
        ],
    )


@photos_router.get(
    "/{mbid}",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}, 404: {}},
    dependencies=[rate_limit("band-member-photos", limit=600, window=60)],
)
async def band_member_photo(mbid: str, user: UserDep, settings: SettingsDep) -> Response:
    """A band member's photo, as Plekstender keeps it (from Wikimedia Commons)."""
    if not musicbrainz.MBID.fullmatch(mbid):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    try:
        body = await asyncio.to_thread(band_members.photo_path(settings, mbid).read_bytes)
    except OSError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from exc
    kind = "image/png" if body.startswith(b"\x89PNG") else "image/jpeg"
    return Response(body, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})


@router.get("/library/artists/{rating_key}", response_model=ArtistDetail)
async def get_artist(
    server_id: int,
    rating_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    tz: TzQuery = "UTC",
) -> ArtistDetail:
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Artist, user.id, us)
    row = (
        await db.execute(
            select(Artist, state.user_rating, plays_of(state), _album_count(user.id, us))
            .join(state, cond)
            .where(*where, Artist.rating_key == rating_key)
        )
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    artist = row[0]

    names = list(
        await db.scalars(
            select(SimilarArtist.name)
            .where(
                SimilarArtist.server_id == us.server_id,
                SimilarArtist.artist_rating_key == rating_key,
            )
            .order_by(SimilarArtist.position)
        )
    )
    in_library: dict[str, int] = {}
    if names:
        s2, c2, w2 = visible(Artist, user.id, us)
        matches = await db.execute(
            select(func.lower(Artist.title), Artist.rating_key)
            .join(s2, c2)
            .where(*w2, func.lower(Artist.title).in_([n.lower() for n in names]))
        )
        in_library = {name: key for name, key in matches.all()}

    listens = await stats.item_listens(db, user.id, _zone(tz), {normalise_artist(artist.title)})
    top_tracks = await _top_tracks(db, user.id, us, rating_key)
    titles = await _title_norms(db, us.server_id, [t.rating_key for t in top_tracks])
    await _with_covers(db, user.id, us, top_tracks)
    summary = _artist_summary(row)
    summary.plays = max(summary.plays, listens.listens)
    # What fanart.tv has for it, as far as is known (Play's header: drawn only with a picture).
    from plekstender import artist_art  # (here: it imports the artwork code, which imports this)

    fanart: ArtistFanartOut | None
    if not (await get_fanart_api_key(db, settings))[0]:
        fanart = ArtistFanartOut(background=False, logo=False)
    else:
        mbid = artist.mbid
        if not mbid:
            found = await db.get(ArtistArtwork, (artist.server_id, artist.rating_key))
            mbid = found.mbid if found else None
        seen = artist_art.known(settings, mbid)
        fanart = ArtistFanartOut(**seen) if seen is not None else None
    return ArtistDetail(
        **summary.model_dump(),
        summary=artist.summary,
        art=artist.art,
        fanart=fanart,
        country=await artist_country(
            db,
            us.server_id,
            ArtistKey(artist.rating_key, artist.title, artist.mbid, artist.name_key),
        ),
        tags=await _tags_for(db, us.server_id, rating_key),
        similar=[SimilarArtistOut(name=n, rating_key=in_library.get(n.lower())) for n in names],
        albums=await _albums_with_lyrics(
            db,
            user,
            us.server_id,
            await _albums(db, user.id, us, Album.artist_rating_key == rating_key),
        ),
        top_tracks=await _with_lyrics(
            db,
            user,
            us.server_id,
            await _with_seen_live(
                db, user.id, _with_listens(top_tracks, titles, listens), artist.title
            ),
        ),
        your_listens=_listens_out(listens),
    )


# Where a live album's or a compilation's songs first came out: albums and EPs before singles,
# then the oldest. (Other compilations, live albums and soundtracks don't count.)
_SOURCE_TYPES = {"Album": 0, "EP": 0, "Single": 1}
_VARIOUS = {"various artists", "various", "va"}


def _is_compilation(release_type: str | None, artist: Artist | None) -> bool:
    various = artist is not None and artist.title.strip().lower() in _VARIOUS
    return release_type == "Compilation" or various


async def _song_sources(
    db: DbDep,
    user_id: int,
    us: UserServer,
    album: Album,
    tracks: list[Track],
    *,
    own_artist: bool,
) -> tuple[list[SongSource], int]:
    """The releases (albums, EPs, singles) each of the album's songs first came out on, by the
    title without "(Live)"- or "(Remastered)"-style suffixes, with how many songs each, oldest
    first; and how many songs weren't found on any. `own_artist` (live albums): the album
    artist's releases. Otherwise (compilations): each song's own artist's."""
    state, cond, where = visible(Album, user_id, us)
    query = (
        select(Track.title, Track.artist_key, Album)
        .join(
            Album,
            and_(Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key),
        )
        .join(state, cond)
        .where(*where, Track.server_id == us.server_id, Album.rating_key != album.rating_key)
    )
    if own_artist:
        if album.artist_rating_key is None:
            return [], len(tracks)
        query = query.where(Album.artist_rating_key == album.artist_rating_key)
    else:
        artist_keys = {t.artist_key for t in tracks if t.artist_key}
        if not artist_keys:
            return [], len(tracks)
        query = query.where(Track.artist_key.in_(artist_keys))

    def song(title: str, artist_key: str | None) -> tuple[str | None, str]:
        return (None if own_artist else artist_key, core_title(title))

    rows = (await db.execute(query)).all()
    albums = {a.rating_key: a for _, _, a in rows}
    types = await _release_types(db, us.server_id, list(albums))

    def kind(a: Album) -> str:
        return types.get(a.rating_key, "Album")

    def rank(a: Album) -> tuple[int, int, int]:
        return (_SOURCE_TYPES[kind(a)], a.year if a.year is not None else 9999, a.rating_key)

    first: dict[tuple[str | None, str], Album] = {}
    for title, artist_key, candidate in rows:
        if kind(candidate) not in _SOURCE_TYPES:
            continue
        key = song(title, artist_key)
        if key not in first or rank(candidate) < rank(first[key]):
            first[key] = candidate
    counts: dict[int, list[Track]] = {}
    unmatched = 0
    for track in tracks:
        source = first.get(song(track.title, track.artist_key))
        if source is None:
            unmatched += 1
        else:
            counts.setdefault(source.rating_key, []).append(track)
    if not counts:
        return [], unmatched
    artist_names = {
        key: title
        for key, title in (
            await db.execute(
                select(Artist.rating_key, Artist.title).where(
                    Artist.server_id == us.server_id,
                    Artist.rating_key.in_({albums[k].artist_rating_key for k in counts} - {None}),
                )
            )
        ).all()
    }
    sources = sorted(
        (albums[key] for key in counts),
        key=lambda a: (a.year if a.year is not None else 9999, a.title),
    )
    return [
        SongSource(
            rating_key=a.rating_key,
            title=a.title,
            artist=artist_names.get(a.artist_rating_key) if a.artist_rating_key else None,
            year=a.year,
            thumb=a.thumb,
            release_type=kind(a),
            songs=len(counts[a.rating_key]),
            tracks=[
                SourceSong(rating_key=t.rating_key, title=t.title, disc=t.disc, number=t.number)
                for t in counts[a.rating_key]
            ],
        )
        for a in sources
    ], unmatched


@router.get("/library/tracklists", response_model=TracklistsOut)
async def tracklists(
    server_id: int,
    db: DbDep,
    user: UserDep,
    albums: Annotated[list[int], Query(max_length=60)],
) -> TracklistsOut:
    """The track lists of these albums (titles, lengths, disc and number) and their record
    labels, in album order:
    the backs of the sleeves in Library → Albums' and the artist page's crate (a song on a
    flipped album's back plays)."""
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Track, user.id, us)
    rows = await db.execute(
        select(
            Track.album_rating_key,
            Track.rating_key,
            Track.title,
            Track.duration_ms,
            Track.disc,
            Track.number,
        )
        .join(state, cond)
        .where(*where, Track.album_rating_key.in_(albums))
        .order_by(
            Track.album_rating_key, Track.disc.nulls_last(), Track.number.nulls_last(), Track.title
        )
    )
    found: dict[int, list[TracklistTrack]] = {}
    for album, key, title, duration_ms, disc, number in rows:
        if album is None:
            continue
        found.setdefault(album, []).append(
            TracklistTrack(
                rating_key=key, title=title, duration_ms=duration_ms, disc=disc, number=number
            )
        )
    # (The record label too, for the back.)
    labels = await db.execute(
        select(Album.rating_key, Album.studio).where(
            Album.server_id == us.server_id, Album.rating_key.in_(list(found))
        )
    )
    studios: dict[int, str | None] = {key: studio for key, studio in labels}
    return TracklistsOut(
        albums=[
            AlbumTracklist(rating_key=k, studio=studios.get(k) or None, tracks=found[k])
            for k in dict.fromkeys(albums)
            if k in found
        ]
    )


@router.get("/library/heard", response_model=HeardSoFarOut)
async def heard_so_far(server_id: int, db: DbDep, user: UserDep) -> HeardSoFarOut:
    """Heard so far: the songs in the libraries you use that you've played (Plex's count or
    your history's, scrobbles included), each song once."""
    us = await get_user_server(db, user, server_id)
    sections = us.music_section_keys
    done, songs = await heard.heard_so_far(db, user.id, us.server_id, sections)
    artists_heard, artists = await heard.heard_items(db, user.id, us.server_id, sections, "artist")
    albums_heard, albums = await heard.heard_items(db, user.id, us.server_id, sections, "album")
    return HeardSoFarOut(
        heard=done,
        songs=songs,
        share=heard.share(done, songs),
        artists_heard=artists_heard,
        artists=artists,
        albums_heard=albums_heard,
        albums=albums,
    )


_COLLECTS = {"9": "artist", "8": "artist", "10": "track"}


def _collection_out(c: dict[str, Any]) -> CollectionOut:
    # (Plex says what a collection holds as its subtype, or as the type number of its items.)
    sub = c.get("subtype") or _COLLECTS.get(str(c.get("collectionSubtype", "")), "album")
    kind = sub if sub in ("album", "artist", "track") else "album"
    return CollectionOut(
        rating_key=int(c["ratingKey"]),
        title=str(c.get("title") or ""),
        thumb=c.get("thumb") or c.get("composite"),
        kind=kind,
        count=int(c.get("childCount") or c.get("leafCount") or 0),
        summary=c.get("summary") or None,
    )


@router.get("/library/collections", response_model=list[CollectionOut])
async def list_collections(
    server_id: int,
    db: DbDep,
    user: UserDep,
    cipher: CipherDep,
    settings: SettingsDep,
    http: HttpDep,
) -> list[CollectionOut]:
    """Plex's collections in the music libraries you use, by title (made and changed in Plex)."""
    us = await get_user_server(db, user, server_id)
    client = server_client(us, cipher, settings, http)
    out: list[CollectionOut] = []
    try:
        for section in us.music_section_keys:
            out.extend(
                _collection_out(c) for c in await client.collections(section) if c.get("ratingKey")
            )
    except (httpx.HTTPError, PlexError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach the server") from exc
    return sorted(out, key=lambda c: c.title.lower())


@router.get("/library/collections/{rating_key}", response_model=CollectionDetailOut)
async def get_collection(
    server_id: int,
    rating_key: int,
    db: DbDep,
    user: UserDep,
    cipher: CipherDep,
    settings: SettingsDep,
    http: HttpDep,
) -> CollectionDetailOut:
    """A collection and what's in it (its albums, artists or tracks, in its order)."""
    us = await get_user_server(db, user, server_id)
    client = server_client(us, cipher, settings, http)
    try:
        about, items = await client.collection(rating_key)
    except PlexError as exc:
        if exc.status == 404:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such collection") from exc
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach the server") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach the server") from exc
    if about is None or about.get("type") != "collection":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such collection")
    if str(about.get("librarySectionID", "")) not in us.music_section_keys:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such collection")

    def item(i: dict[str, Any]) -> CollectionItemOut:
        artist = (
            i.get("grandparentRatingKey") if i.get("type") == "track" else i.get("parentRatingKey")
        )
        return CollectionItemOut(
            rating_key=int(i["ratingKey"]),
            title=str(i.get("title") or ""),
            thumb=i.get("thumb") or i.get("parentThumb"),
            subtitle=(
                i.get("grandparentTitle") if i.get("type") == "track" else i.get("parentTitle")
            )
            or None,
            artist_rating_key=int(artist) if artist else None,
            year=int(i["year"]) if i.get("year") else None,
        )

    found = _collection_out({**about, "childCount": about.get("childCount") or len(items)})
    return CollectionDetailOut(
        collection=found, items=[item(i) for i in items if i.get("ratingKey")]
    )


# Each of the user's artists, and the distinct other artists of theirs it's linked to by
# Plex's similar lists (it lists them, or they list it) or its sonic analysis (sounds like:
# either way). Only artists Plex has either for (an artist it knows nothing about isn't an
# island).
_ARTIST_LINKS = text(
    """
    WITH mine AS (
        SELECT a.rating_key, a.title, lower(a.title) AS name, a.thumb,
               greatest(s.view_count, s.listens) AS plays
        FROM artists a
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.server_id = a.server_id AND s.rating_key = a.rating_key
        WHERE a.server_id = :server_id AND a.section_key = ANY(:sections)
    ),
    edges AS (
        SELECT sa.artist_rating_key AS a, m.rating_key AS b
        FROM similar_artists sa
        JOIN mine m ON m.name = lower(sa.name)
        WHERE sa.server_id = :server_id
          AND sa.artist_rating_key IN (SELECT rating_key FROM mine)
          AND m.rating_key <> sa.artist_rating_key
    ),
    sonic AS (
        SELECT n.artist_rating_key AS a, n.neighbour_rating_key AS b
        FROM sonic_neighbours n
        WHERE n.server_id = :server_id
          AND n.artist_rating_key IN (SELECT rating_key FROM mine)
          AND n.neighbour_rating_key IN (SELECT rating_key FROM mine)
    ),
    links AS (
        SELECT a AS k, b AS other FROM edges UNION SELECT b, a FROM edges
        UNION SELECT a, b FROM sonic UNION SELECT b, a FROM sonic
    )
    SELECT m.rating_key, m.title, m.thumb, coalesce(m.plays, 0) AS plays,
           count(DISTINCT l.other) AS links
    FROM mine m
    LEFT JOIN links l ON l.k = m.rating_key
    WHERE EXISTS (
        SELECT 1 FROM similar_artists x
        WHERE x.server_id = :server_id AND x.artist_rating_key = m.rating_key
    ) OR EXISTS (
        -- (A server with sonic analysis knows every artist: one with no links is an island.)
        SELECT 1 FROM sonic_scans x WHERE x.server_id = :server_id AND x.links > 0
    )
    GROUP BY m.rating_key, m.title, m.thumb, m.plays
    """
)


@router.get("/library/artist-links", response_model=list[ArtistLinksOut])
async def artist_links(
    server_id: int,
    db: DbDep,
    user: UserDep,
    order: Literal["islands", "hubs"] = "hubs",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ArtistLinksOut]:
    """Islands: the artists with the fewest similar artists in the library (the ones played
    most first); hubs: the most. For Play's home."""
    us = await get_user_server(db, user, server_id)
    rows = list(
        (
            await db.execute(
                _ARTIST_LINKS,
                {"user_id": user.id, "server_id": us.server_id, "sections": us.music_section_keys},
            )
        ).all()
    )
    if order == "islands":
        rows.sort(key=lambda r: (r.links, -r.plays, r.title.lower()))
    else:
        rows.sort(key=lambda r: (-r.links, -r.plays, r.title.lower()))
    return [
        ArtistLinksOut(
            rating_key=r.rating_key, title=r.title, thumb=r.thumb, links=r.links, plays=r.plays
        )
        for r in rows[:limit]
    ]


@router.get("/library/artists/{rating_key}/sounds-like", response_model=list[SimilarArtistOut])
async def sounds_like(
    server_id: int,
    rating_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> list[SimilarArtistOut]:
    """Artists in the library that sound like this one, by Plex's sonic analysis (Plex Pass),
    closest first; none without it. (Similar artists, by listeners, are the artist's own.)"""
    us = await get_user_server(db, user, server_id)
    try:
        found = await server_client(us, cipher, settings, http).nearest(rating_key, limit=40)
    except PlexError, httpx.HTTPError:
        return []
    keys: list[int] = []
    for item in found:
        try:
            key = int(item["ratingKey"])
        except KeyError, TypeError, ValueError:
            continue
        if item.get("type") == "artist" and key != rating_key and key not in keys:
            keys.append(key)
    if not keys:
        return []
    state, cond, where = visible(Artist, user.id, us)
    rows = await db.execute(
        select(Artist.rating_key, Artist.title)
        .join(state, cond)
        .where(*where, Artist.rating_key.in_(keys))
    )
    names: dict[int, str] = {key: title for key, title in rows}
    return [SimilarArtistOut(name=names[k], rating_key=k) for k in keys if k in names][:20]


@router.get("/library/albums/{rating_key}", response_model=AlbumDetail)
async def get_album(
    server_id: int, rating_key: int, db: DbDep, user: UserDep, tz: TzQuery = "UTC"
) -> AlbumDetail:
    us = await get_user_server(db, user, server_id)
    found = await _albums_with_lyrics(
        db, user, us.server_id, await _albums(db, user.id, us, Album.rating_key == rating_key)
    )
    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    album = await db.get(Album, (us.server_id, rating_key))
    assert album is not None
    artist = (
        await db.get(Artist, (us.server_id, album.artist_rating_key))
        if album.artist_rating_key is not None
        else None
    )
    state, cond, where = visible(Track, user.id, us)
    rows = await db.execute(
        select(Track, state.user_rating, plays_of(state))
        .join(state, cond)
        .where(*where, Track.album_rating_key == rating_key)
        .order_by(Track.disc.nulls_last(), Track.number.nulls_last(), Track.title)
    )
    track_rows = rows.all()
    # Compilations: listens are stored under each track's own artist.
    artist_keys = {normalise_artist(artist.title)} if artist else set()
    artist_keys |= {
        normalise_artist(t.original_title) for t, _, _ in track_rows if t.original_title
    }
    listens = await stats.item_listens(
        db, user.id, _zone(tz), artist_keys, normalise_title(album.title)
    )
    tracks = [_track_out(t, r, p, album) for t, r, p in track_rows]
    await _with_covers(db, user.id, us, tracks)
    live = found[0].release_type == "Live"
    compilation = not live and _is_compilation(found[0].release_type, artist)
    sources, unmatched = (
        await _song_sources(db, user.id, us, album, [t for t, _, _ in track_rows], own_artist=live)
        if live or compilation
        else ([], 0)
    )
    found[0].plays = max(found[0].plays, listens.listens)
    return AlbumDetail(
        **found[0].model_dump(),
        summary=album.summary,
        released=album.released,
        studio=album.studio,
        artist_rating_key=album.artist_rating_key,
        artist_title=artist.title if artist else None,
        tags=await _tags_for(db, us.server_id, rating_key),
        tracks=await _with_lyrics(
            db,
            user,
            us.server_id,
            await _with_seen_live(
                db,
                user.id,
                _with_listens(
                    tracks, {t.rating_key: t.title_norm for t, _, _ in track_rows}, listens
                ),
                artist.title if artist else None,
            ),
        ),
        your_listens=_listens_out(listens),
        song_sources=sources if live or compilation else None,
        sources_unmatched=unmatched,
    )


async def _cover_and_originals(
    db: DbDep, user: User, us: UserServer, rating_key: int
) -> tuple[Track, SongCover, str, list[tuple[Track, Album | None, str | None]]]:
    """A cover in the library, its song's title, and the library's songs of that title by
    other artists (each artist's oldest release), oldest first."""
    state, cond, where = visible(Track, user.id, us)
    track = await db.scalar(
        select(Track).join(state, cond).where(*where, Track.rating_key == rating_key)
    )
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    cover = await db.scalar(
        select(SongCover).where(
            SongCover.artist_key == track.artist_key,
            SongCover.title_norm == track.title_norm,
            SongCover.status == "cover",
        )
    )
    if cover is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a cover")
    title = cover.original_title or without_suffixes(track.title)
    core = core_title(title)
    words = sorted(re.findall(r"\w+", core), key=len, reverse=True)
    rows = (
        await db.execute(
            select(Track, Album, Artist.title)
            .join(state, cond)
            .outerjoin(
                Album,
                and_(
                    Album.server_id == Track.server_id, Album.rating_key == Track.album_rating_key
                ),
            )
            .outerjoin(
                Artist,
                and_(
                    Artist.server_id == Track.server_id,
                    Artist.rating_key == Track.artist_rating_key,
                ),
            )
            .where(
                *where,
                Track.artist_key != track.artist_key,
                Track.title.ilike(_like(words[0]), escape="\\") if words else true(),
            )
        )
    ).all()
    oldest: dict[str | None, tuple[Track, Album | None, str | None]] = {}
    for t, album, album_artist in sorted(
        rows, key=lambda r: (r[1].year if r[1] and r[1].year is not None else 9999, r[0].rating_key)
    ):
        if core_title(t.title) == core:
            oldest.setdefault(t.artist_key, (t, album, t.original_title or album_artist))
    return track, cover, title, list(oldest.values())


def _originals_out(
    title: str, cover: SongCover, songs: list[tuple[Track, Album | None, str | None]], user: User
) -> CoverOriginalsOut:
    chosen = normalise_artist(cover.original_artist) if cover.original_artist else None
    return CoverOriginalsOut(
        title=title,
        songs=[
            SameTitleSong(
                rating_key=t.rating_key,
                title=t.title,
                artist=artist,
                artist_rating_key=t.artist_rating_key,
                album_rating_key=t.album_rating_key,
                album_title=album.title if album else None,
                album_thumb=album.thumb if album else None,
                year=album.year if album else None,
                original=chosen is not None and t.artist_key == chosen,
            )
            for t, album, artist in songs
        ],
        can_choose=user.is_admin,
    )


@router.get("/library/tracks/{rating_key}/originals", response_model=CoverOriginalsOut)
async def cover_originals(
    server_id: int, rating_key: int, db: DbDep, user: UserDep
) -> CoverOriginalsOut:
    """For a cover: the library's songs with its song's title by other artists, any of which
    an admin can choose as its original (MusicBrainz covers don't name one)."""
    us = await get_user_server(db, user, server_id)
    _track, cover, title, songs = await _cover_and_originals(db, user, us, rating_key)
    return _originals_out(title, cover, songs, user)


@router.put("/library/tracks/{rating_key}/original", response_model=CoverOriginalsOut)
async def choose_cover_original(
    server_id: int, rating_key: int, body: CoverOriginalIn, db: DbDep, user: AdminDep
) -> CoverOriginalsOut:
    """Choose a cover's original among the library's songs of its title (admins), or none:
    for everyone, as Cover songs' answers are."""
    us = await get_user_server(db, user, server_id)
    _track, cover, title, songs = await _cover_and_originals(db, user, us, rating_key)
    if body.rating_key is None:
        cover.original_artist = None
        cover.original_artist_key = cover.original_title_norm = None
    else:
        picked = next((s for s in songs if s[0].rating_key == body.rating_key), None)
        if picked is None or not picked[2]:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Not one of this track's other versions"
            )
        cover.original_artist = picked[2]
        cover.original_title = without_suffixes(picked[0].title)
        # (The track chosen is the original: keyed as it is.)
        cover.original_artist_key = picked[0].artist_key
        cover.original_title_norm = picked[0].title_norm
    await db.commit()
    return _originals_out(title, cover, songs, user)


@router.get("/library/tracks/{rating_key}/versions", response_model=SongVersionsOut)
async def song_versions(
    server_id: int, rating_key: int, db: DbDep, user: UserDep
) -> SongVersionsOut:
    """Every release of the song by the same artist: remasters, live, demo and other
    versions (the same title without its bracketed or dashed suffix), oldest first."""
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Track, user.id, us)
    track = await db.scalar(
        select(Track).join(state, cond).where(*where, Track.rating_key == rating_key)
    )
    if track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Track not found")
    core = core_title(track.title)
    by_artist = (
        Track.artist_key == track.artist_key
        if track.artist_key
        else Track.artist_rating_key == track.artist_rating_key
    )
    rows = [
        row
        for row in (
            await db.execute(
                select(Track, state.user_rating, plays_of(state), Album)
                .join(state, cond)
                .outerjoin(
                    Album,
                    and_(
                        Album.server_id == Track.server_id,
                        Album.rating_key == Track.album_rating_key,
                    ),
                )
                .where(*where, by_artist)
            )
        ).all()
        if core_title(row[0].title) == core
    ]
    types = await _release_types(
        db, us.server_id, [a.rating_key for _, _, _, a in rows if a is not None]
    )
    rows.sort(
        key=lambda r: (
            r[3].year if r[3] is not None and r[3].year is not None else 9999,
            r[3].title if r[3] is not None else "",
            r[0].disc or 0,
            r[0].number or 0,
        )
    )
    artist = track.original_title
    if artist is None and track.artist_rating_key is not None:
        found = await db.get(Artist, (us.server_id, track.artist_rating_key))
        artist = found.title if found else None
    return SongVersionsOut(
        title=track.title,
        artist=artist,
        versions=[
            SongVersion(
                rating_key=t.rating_key,
                title=t.title,
                album_rating_key=t.album_rating_key,
                album_title=a.title if a else None,
                album_thumb=a.thumb if a else None,
                year=a.year if a else None,
                release_type=types.get(a.rating_key, "Album") if a else None,
                duration_ms=t.duration_ms,
                user_rating=rating,
                plays=plays,
                current=t.rating_key == rating_key,
            )
            for t, rating, plays, a in rows
        ],
    )


@router.get(
    "/library/albums/{rating_key}/video",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}}}},
)
async def album_video(
    server_id: int, rating_key: int, db: DbDep, user: UserDep, settings: SettingsDep
) -> FileResponse:
    """The album's video cover (a copy the scan keeps), streamed with range requests."""
    us = await get_user_server(db, user, server_id)
    if not await _albums(db, user.id, us, Album.rating_key == rating_key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    video = (await album_videos(db, us.server_id, [rating_key])).get(rating_key)
    path = (
        video_folder(settings.data_dir, us.server_id) / video.stored
        if video is not None and video.stored
        else None
    )
    if path is None or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No video cover")
    return FileResponse(
        path,
        media_type=VIDEO_TYPES.get(path.suffix.lower(), "video/mp4"),
        headers={"Cache-Control": "private, max-age=86400"},
    )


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
