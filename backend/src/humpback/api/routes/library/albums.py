"""Albums: the list and its index (letters, decades), recently added, an album's page and
its video."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal

from fastapi import HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.orm import aliased

from humpback.api.deps import DbDep, SettingsDep, UserDep
from humpback.api.routes.auth import load_preferences
from humpback.api.routes.libraries import get_connection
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
    with_credits,
)
from humpback.api.routes.library.versions import _is_compilation, _song_sources
from humpback.api.schemas import (
    AlbumDetail,
    AlbumIndexEntry,
    AlbumListPage,
    AlbumRatingOut,
    RecentItem,
    TagAlbum,
)
from humpback.db.fold import folded
from humpback.db.models import Album, Artist, LibraryConnection, Peer, Track
from humpback.history import stats
from humpback.library.queries import (
    album_has_tag,
    artist_sort_key,
    artist_sort_name,
    first_key,
    like_pattern,
    name_order,
    plays_of,
    visible,
)
from humpback.sync.parse import normalise_artist, normalise_title
from humpback.tags.scan import video_folder

Reverse = Annotated[
    bool,
    Query(
        description="The other way round: the sort's first key turned round (Z to A, least "
        "first, oldest first), what breaks ties as it was, and nothing (null) still last."
    ),
]


def _album_order(
    state: Any, sort: AlbumSort, ignore_articles: bool, reverse: bool = False
) -> list[Any]:
    """How Library → Albums orders its albums: each sort's first key, the way it runs (most
    first or not), turned round with `reverse`, then what breaks ties (and after them the
    album's key)."""
    title = func.coalesce(Album.title_sort, Album.title)
    by_title = name_order(title, key=Album.title_key)
    if sort == "artist":
        return [
            *name_order(
                artist_sort_name(ignore_articles), reverse, artist_sort_key(ignore_articles)
            ),
            Album.year.nulls_last(),
            *by_title,
        ]
    if sort == "title":
        return name_order(title, reverse, Album.title_key)
    orders: dict[str, tuple[Any, bool, list[Any]]] = {
        "newest": (Album.year, True, by_title),
        "oldest": (Album.year, False, by_title),
        "added": (Album.added_at, True, []),
        "rating": (state.user_rating, True, by_title),
        "plays": (plays_of(state), True, by_title),
        "popularity": (Album.score, True, by_title),
    }
    first, most_first, then = orders[sort]
    return [first_key(first, most_first, reverse), *then]


def _album_filters(
    conn: LibraryConnection, where: list[ColumnElement[bool]], q: str | None, tag: int | None
) -> list[ColumnElement[bool]]:
    """The albums searched (by album or artist) and filtered by genre, style or mood."""
    filters: list[ColumnElement[bool]] = list(where)
    if q:
        like = like_pattern(q)
        other = aliased(Artist)
        filters.append(
            or_(
                Album.title.ilike(like, escape="\\"),
                Artist.title.ilike(like, escape="\\"),
                # (A split release's other artists.)
                exists().where(
                    other.library_id == Album.library_id,
                    other.item_key == Album.other_artist_keys.any_(),
                    other.title.ilike(like, escape="\\"),
                ),
            )
        )
    if tag is not None:
        filters.append(album_has_tag(conn.library_id, tag))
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
    reverse: Reverse = False,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=60, ge=1, le=200),
) -> AlbumListPage:
    """Every album, with its artist: searched (by album or artist), filtered by genre, style,
    or mood (the album's or its artist's) and by release type, and sorted."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Album, user.id, conn, mine=True)
    kind = Album.release_type
    filters = _album_filters(conn, where, q, tag)

    def query(*columns: Any) -> Any:
        return (
            select(*columns)
            .select_from(Album)
            .join(state, cond)
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Album.library_id,
                    Artist.item_key == Album.artist_item_key,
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
            query(Album.item_key, Artist.item_key, Artist.title)
            .where(*filters)
            .order_by(
                *_album_order(state, sort, load_preferences(user).ignore_articles, reverse),
                Album.item_key,
            )
            .offset(offset)
            .limit(limit)
        )
    ).all()
    keys = [key for key, _, _ in rows]
    summaries = {
        a.item_key: a
        for a in await _albums_with_lyrics(
            db, user, conn.library_id, await _albums(db, user.id, conn, Album.item_key.in_(keys))
        )
    }
    return AlbumListPage(
        items=[
            TagAlbum(**summaries[key].model_dump(), artist_item_key=artist_key, artist_title=artist)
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

    items = [(p, folded(n).upper()) for p, n in names]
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
    """The letter a name is listed under: the first of its letters and digits, without
    accents (so "(What's the Story)" is under W, as it's sorted); "#" for a number, or for a
    name with no letter of A to Z (symbols, other scripts)."""
    first = folded(name)[:1].upper()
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
    reverse: Reverse = False,
) -> list[AlbumIndexEntry]:
    """Where each letter (by artist or by title) or decade (newest or oldest) starts in
    Library → Albums, for the same search, filters and sort: its position in the list, and how
    many albums are under it. Nothing for the other sorts (they have no such order)."""
    conn = await get_connection(db, user, library_id)
    if sort not in (*LETTER_SORTS, *DECADE_SORTS):
        return []
    state, cond, where = visible(Album, user.id, conn, mine=True)
    filters = _album_filters(conn, where, q, tag)
    if release_type:
        filters.append(Album.release_type == release_type)
    name = {
        "artist": artist_sort_name(load_preferences(user).ignore_articles),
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
                    Artist.item_key == Album.artist_item_key,
                ),
            )
            .where(*filters)
            .order_by(
                *_album_order(state, sort, load_preferences(user).ignore_articles, reverse),
                Album.item_key,
            )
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
    """Albums or artists most recently added (that you can see)."""
    conn = await get_connection(db, user, library_id)
    if kind == "artist":
        state, cond, where = visible(Artist, user.id, conn, mine=True)
        artists = await db.scalars(
            select(Artist)
            .join(state, cond)
            .where(*where, Artist.added_at.is_not(None))
            .order_by(Artist.added_at.desc(), Artist.item_key.desc())
            .limit(limit)
        )
        return [
            RecentItem(
                item_key=a.item_key,
                title=a.title,
                subtitle=None,
                thumb=a.thumb,
                added_at=a.added_at,
            )
            for a in artists
        ]
    state, cond, where = visible(Album, user.id, conn, mine=True)
    owner = aliased(Artist)
    rows = await db.execute(
        select(Album, owner.title)
        .join(state, cond)
        .outerjoin(
            owner,
            and_(owner.library_id == Album.library_id, owner.item_key == Album.artist_item_key),
        )
        .where(*where, Album.added_at.is_not(None))
        .order_by(Album.added_at.desc(), Album.item_key.desc())
        .limit(limit)
    )
    return [
        RecentItem(
            item_key=a.item_key,
            title=a.title,
            subtitle=artist,
            thumb=a.thumb,
            added_at=a.added_at,
        )
        for a, artist in rows.all()
    ]


@router.get("/library/albums/{item_key}", response_model=AlbumDetail)
async def get_album(
    library_id: int, item_key: int, db: DbDep, user: UserDep, tz: TzQuery = "UTC"
) -> AlbumDetail:
    conn = await get_connection(db, user, library_id)
    found = await _albums_with_lyrics(
        db, user, conn.library_id, await _albums(db, user.id, conn, Album.item_key == item_key)
    )
    if not found:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    album = await db.get(Album, (conn.library_id, item_key))
    assert album is not None
    artist = (
        await db.get(Artist, (conn.library_id, album.artist_item_key))
        if album.artist_item_key is not None
        else None
    )
    state, cond, where = visible(Track, user.id, conn)
    rows = await db.execute(
        select(Track, state.user_rating, plays_of(state))
        .join(state, cond)
        .where(*where, Track.album_item_key == item_key)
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
    await _with_covers(db, user.id, conn, tracks)
    await with_credits(db, user.id, conn, tracks)
    live = found[0].release_type == "Live"
    compilation = not live and _is_compilation(found[0].release_type, artist)
    sources, unmatched = (
        await _song_sources(
            db, user.id, conn, album, [t for t, _, _ in track_rows], own_artist=live
        )
        if live or compilation
        else ([], 0)
    )
    found[0].plays = max(found[0].plays, listens.listens)
    about, about_looking = await about_for(
        db, "album", album.mbid, album.summary, (album.library_id, album.item_key)
    )
    return AlbumDetail(
        **found[0].model_dump(),
        summary=album.summary,
        about=about,
        about_looking=about_looking,
        ratings=await _ratings(db, album.mbid, asked=about_looking),
        released=album.released,
        studio=album.studio,
        artist_item_key=album.artist_item_key,
        artist_title=artist.title if artist else None,
        tags=await _tags_for(db, conn.library_id, item_key),
        tracks=await _with_lyrics(
            db,
            user,
            conn.library_id,
            await _with_seen_live(
                db,
                user.id,
                _with_listens(
                    tracks, {t.item_key: t.title_norm for t, _, _ in track_rows}, listens
                ),
                artist.title if artist else None,
            ),
        ),
        your_listens=_listens_out(listens),
        song_sources=sources if live or compilation else None,
        sources_unmatched=unmatched,
    )


@router.get(
    "/library/albums/{item_key}/video",
    response_class=FileResponse,
    responses={200: {"content": {"video/mp4": {}}}},
)
async def album_video(
    library_id: int, item_key: int, db: DbDep, user: UserDep, settings: SettingsDep
) -> FileResponse:
    """The album's video cover (a copy the scan keeps), streamed with range requests."""
    conn = await get_connection(db, user, library_id)
    if not await _albums(db, user.id, conn, Album.item_key == item_key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    video = (await album_videos(db, conn.library_id, [item_key])).get(item_key)
    path = (
        video_folder(settings.data_dir, conn.library_id) / video.stored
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
    from humpback.federation import friends
    from humpback.plugins import store as plugin_store

    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return []
    if not asked and await album_ratings.due(db, mbid, dt.datetime.now(dt.UTC)):
        await worker.enqueue_about("album", mbid)
    held = await album_ratings.held(db, mbid)
    plugin_names = (
        await plugin_store.names(db) if any(r.source.startswith("plugin:") for r in held) else {}
    )
    given = {p for r in held if r.given_by and (p := friends.peer_of(r.given_by)) is not None}
    names = (
        {
            friends.giver(peer_id): name
            for peer_id, name in await db.execute(
                select(Peer.id, Peer.name).where(Peer.id.in_(given))
            )
        }
        if given
        else {}
    )
    return [
        AlbumRatingOut(
            source=about.NAMES.get(r.source) or plugin_names.get(r.source, r.source),
            rating=r.rating or 0.0,
            votes=r.votes or 0,
            url=r.url,
            network=r.network and r.given_by is None,
            friend=names.get(r.given_by or ""),
        )
        for r in held
    ]
