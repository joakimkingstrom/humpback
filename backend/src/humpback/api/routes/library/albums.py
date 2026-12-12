"""Albums: the list and its index (letters, decades), recently added, an album's page and
its video."""

from __future__ import annotations

import datetime as dt
import unicodedata
from typing import Any, Literal

from fastapi import HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.orm import aliased

from humpback.api.deps import DbDep, SettingsDep, UserDep
from humpback.api.routes.library.base import AlbumSort, router
from humpback.api.routes.library.parts import (
    VIDEO_TYPES,
    TzQuery,
    _albums,
    _albums_with_lyrics,
    _listens_out,
    _tags_for,
    _track_out,
    _with_covers,
    _with_listens,
    _with_lyrics,
    _with_seen_live,
    _zone,
    about_for,
    album_videos,
)
from humpback.api.routes.library.versions import _is_compilation, _song_sources
from humpback.api.routes.servers import get_connection
from humpback.api.schemas import (
    AlbumDetail,
    AlbumIndexEntry,
    AlbumListPage,
    AlbumRatingOut,
    RecentItem,
    TagAlbum,
)
from humpback.db.models import Album, Artist, LibraryConnection, Track
from humpback.history import stats
from humpback.library.queries import album_has_tag, like_pattern, plays_of, visible
from humpback.sync.parse import normalise_artist, normalise_title
from humpback.tags.scan import video_folder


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
    us: LibraryConnection, where: list[ColumnElement[bool]], q: str | None, tag: int | None
) -> list[ColumnElement[bool]]:
    """The albums searched (by album or artist) and filtered by genre, style or mood."""
    filters: list[ColumnElement[bool]] = list(where)
    if q:
        like = like_pattern(q)
        filters.append(
            or_(Album.title.ilike(like, escape="\\"), Artist.title.ilike(like, escape="\\"))
        )
    if tag is not None:
        filters.append(album_has_tag(us.library_id, tag))
    return filters


@router.get("/library/albums", response_model=AlbumListPage)
async def list_albums(
    library_id: int,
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
    us = await get_connection(db, user, library_id)
    state, cond, where = visible(Album, user.id, us)
    kind = Album.release_type
    filters = _album_filters(us, where, q, tag)

    def query(*columns: Any) -> Any:
        return (
            select(*columns)
            .select_from(Album)
            .join(state, cond)
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Album.library_id,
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
            db, user, us.library_id, await _albums(db, user.id, us, Album.rating_key.in_(keys))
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


def index_entries(values: list[Any], *, letters: bool) -> list[AlbumIndexEntry]:
    """Where each letter (or decade, of years) starts in a list of names in its order."""
    # Each label where its first is (one that comes up again, as "#" can, counts for the
    # first).
    entries: dict[str, AlbumIndexEntry] = {}
    names: dict[str, list[tuple[int, object]]] = {}
    for position, value in enumerate(values):
        if letters:
            label = _letter(value)
            names.setdefault(label, []).append((position, value))
        else:
            label = f"{value // 10 * 10}s" if isinstance(value, int) and value else "?"
        if label in entries:
            entries[label].count += 1
        else:
            entries[label] = AlbumIndexEntry(label=label, position=position, count=1)
    # A letter with many: narrower jumps under it (not "#": numbers and symbols).
    for label, found in names.items():
        if label != "#":
            entries[label].parts = letter_parts(found)
    return list(entries.values())


@router.get("/library/albums/index", response_model=list[AlbumIndexEntry])
async def album_index(
    library_id: int,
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
    us = await get_connection(db, user, library_id)
    if sort not in (*LETTER_SORTS, *DECADE_SORTS):
        return []
    state, cond, where = visible(Album, user.id, us)
    filters = _album_filters(us, where, q, tag)
    if release_type:
        filters.append(Album.release_type == release_type)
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
                    Artist.library_id == Album.library_id,
                    Artist.rating_key == Album.artist_rating_key,
                ),
            )
            .where(*filters)
            .order_by(*_album_order(state, sort), Album.rating_key)
        )
    ).all()
    return index_entries([value for (value,) in rows], letters=sort in LETTER_SORTS)


@router.get("/library/recent", response_model=list[RecentItem])
async def recently_added(
    library_id: int,
    db: DbDep,
    user: UserDep,
    kind: Literal["album", "artist"] = "album",
    limit: int = Query(default=12, ge=1, le=60),
) -> list[RecentItem]:
    """Albums or artists most recently added to Plex (that you can see)."""
    us = await get_connection(db, user, library_id)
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
            and_(owner.library_id == Album.library_id, owner.rating_key == Album.artist_rating_key),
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


@router.get("/library/albums/{rating_key}", response_model=AlbumDetail)
async def get_album(
    library_id: int, rating_key: int, db: DbDep, user: UserDep, tz: TzQuery = "UTC"
) -> AlbumDetail:
    us = await get_connection(db, user, library_id)
    found = await _albums_with_lyrics(
        db, user, us.library_id, await _albums(db, user.id, us, Album.rating_key == rating_key)
    )
    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    album = await db.get(Album, (us.library_id, rating_key))
    assert album is not None
    artist = (
        await db.get(Artist, (us.library_id, album.artist_rating_key))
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
    about, about_looking = await about_for(
        db, "album", album.mbid, album.summary, (album.library_id, album.rating_key)
    )
    return AlbumDetail(
        **found[0].model_dump(),
        summary=album.summary,
        about=about,
        about_looking=about_looking,
        ratings=await _ratings(db, album.mbid, asked=about_looking),
        released=album.released,
        studio=album.studio,
        artist_rating_key=album.artist_rating_key,
        artist_title=artist.title if artist else None,
        tags=await _tags_for(db, us.library_id, rating_key),
        tracks=await _with_lyrics(
            db,
            user,
            us.library_id,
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


@router.get(
    "/library/albums/{rating_key}/video",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}}}},
)
async def album_video(
    library_id: int, rating_key: int, db: DbDep, user: UserDep, settings: SettingsDep
) -> FileResponse:
    """The album's video cover (a copy the scan keeps), streamed with range requests."""
    us = await get_connection(db, user, library_id)
    if not await _albums(db, user.id, us, Album.rating_key == rating_key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    video = (await album_videos(db, us.library_id, [rating_key])).get(rating_key)
    path = (
        video_folder(settings.data_dir, us.library_id) / video.stored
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


async def _ratings(db: DbDep, mbid: str | None, *, asked: bool) -> list[AlbumRatingOut]:
    """How sources rate the album; the worker is asked to look when that's due (`asked`:
    it has been already, for the album's text)."""
    from humpback import about, album_ratings, musicbrainz, worker

    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return []
    if not asked and await album_ratings.due(db, mbid, dt.datetime.now(dt.UTC)):
        await worker.enqueue_about("album", mbid)
    return [
        AlbumRatingOut(
            source=about.NAMES.get(r.source, r.source),
            rating=r.rating or 0.0,
            votes=r.votes or 0,
            url=r.url,
        )
        for r in await album_ratings.held(db, mbid)
    ]
