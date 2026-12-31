"""Artists: the list, and an artist's page and its parts (neighbours, appears on, covers,
members, links, sounds like)."""

from __future__ import annotations

import asyncio
import datetime as dt
import re
from typing import Annotated, Any, Literal

from fastapi import HTTPException, Query, Response, status
from sqlalchemy import ColumnElement, and_, func, literal, or_, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import active_years, band_members, musicbrainz
from humpback.api.deps import DbDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.auth import load_preferences
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.albums import Reverse, index_entries
from humpback.api.routes.library.base import (
    ArtistSort,
    artist_summary,
    main_genres,
    photos_router,
    router,
)
from humpback.api.routes.library.parts import (
    Credit,
    TzQuery,
    _albums,
    _albums_with_lyrics,
    _cover_of,
    _listens_out,
    _originals,
    _tags_for,
    _title_norms,
    _top_tracks,
    _track_out,
    _with_covers,
    _with_listens,
    _with_lyrics,
    _with_seen_live,
    _zone,
    about_for,
    credited,
    with_credits,
)
from humpback.api.schemas import (
    ActivePeriodOut,
    AlbumIndexEntry,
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
    BandMemberOut,
    BandMembersOut,
    CoveredSong,
    SimilarArtistOut,
    TrackOut,
    YearsActiveOut,
)
from humpback.appears_on import credits, leads
from humpback.artist_countries import ArtistKey, artist_country, countries_for
from humpback.artist_flags import flag_of
from humpback.countries import NAMES as COUNTRY_NAMES
from humpback.cover_songs import settled
from humpback.db.fold import letters_first
from humpback.db.instance import get_fanart_api_key
from humpback.db.models import (
    Album,
    Artist,
    ArtistArtwork,
    ArtistYears,
    BandMembers,
    LibraryConnection,
    SimilarArtist,
    SongCover,
    SonicNeighbour,
    Track,
    User,
)
from humpback.history import stats
from humpback.library.queries import (
    album_count,
    artist_has_tag,
    artist_sort_key,
    artist_sort_name,
    by_artist,
    first_key,
    in_my_library,
    like_pattern,
    name_order,
    plays_of,
    visible,
)
from humpback.sync.parse import normalise_artist
from humpback.worker import enqueue_active_years, enqueue_band_members


@router.get("/library/artists", response_model=ArtistPage)
async def list_artists(
    library_id: int,
    db: DbDep,
    user: UserDep,
    q: str | None = Query(default=None, max_length=200),
    tag: int | None = None,
    sort: ArtistSort = "title",
    reverse: Reverse = False,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=60, ge=1, le=200),
) -> ArtistPage:
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Artist, user.id, conn, mine=True)
    filters: list[ColumnElement[bool]] = list(where)
    if q:
        filters.append(Artist.title.ilike(like_pattern(q), escape="\\"))
    if tag is not None:
        filters.append(artist_has_tag(conn.library_id, tag))

    if sort == "country":
        return await _artists_by_country(
            db,
            user.id,
            conn,
            filters,
            offset,
            limit,
            load_preferences(user).ignore_articles,
            reverse,
        )

    # Each sort's first key, and whether it runs most first.
    orders: dict[str, tuple[Any, bool]] = {
        "popularity": (Artist.score, True),
        "plays": (plays_of(state), True),
        "rating": (state.user_rating, True),
        "added": (Artist.added_at, True),
    }
    skip_articles = load_preferences(user).ignore_articles
    order = (
        name_order(artist_sort_name(skip_articles), reverse, artist_sort_key(skip_articles))
        if sort == "title"
        else [first_key(*orders[sort], reverse)]
    )

    total = await db.scalar(
        select(func.count()).select_from(Artist).join(state, cond).where(*filters)
    )
    rows = await db.execute(
        select(Artist, state.user_rating, plays_of(state), album_count(user.id, conn))
        .join(state, cond)
        .where(*filters)
        .order_by(*order, Artist.item_key)
        .offset(offset)
        .limit(limit)
    )
    found = rows.all()
    genres = await main_genres(db, [r[0] for r in found])
    items = []
    for r in found:
        item = artist_summary(r)
        item.genre = genres.get((r[0].library_id, r[0].item_key))
        items.append(item)
    return ArtistPage(items=items, total=total or 0, offset=offset, limit=limit)


async def _artists_by_country(
    db: DbDep,
    user_id: int,
    conn: LibraryConnection,
    filters: list[ColumnElement[bool]],
    offset: int,
    limit: int,
    ignore_articles: bool,
    reverse: bool = False,
) -> ArtistPage:
    """The artists by country, A to Z by its name (Z to A with `reverse`; those with no
    country, not known yet, last either way), then by name. A country is Plex's, else
    MusicBrainz's, which isn't a column, so the order is worked out for the whole list (names
    only) and the page cut from it."""
    state, cond, _ = visible(Artist, user_id, conn, mine=True)
    by_name = name_order(artist_sort_name(ignore_articles), key=artist_sort_key(ignore_articles))
    everyone = (
        await db.execute(
            select(Artist.item_key, Artist.title, Artist.mbid, Artist.name_key)
            .join(state, cond)
            .where(*filters)
            .order_by(*by_name, Artist.item_key)
        )
    ).all()
    found, _pending = await countries_for(db, conn.library_id, [ArtistKey(*r) for r in everyone])
    # The name order above is kept within a country (the sorts are stable): by country, then
    # the unknown ones moved last.
    by_country = sorted(
        (r[0] for r in everyone),
        key=lambda k: COUNTRY_NAMES.get(found.get(k, ""), found.get(k, "")).lower(),
        reverse=reverse,
    )
    ordered = sorted(by_country, key=lambda k: k not in found)
    page = ordered[offset : offset + limit]
    rows = await db.execute(
        select(Artist, state.user_rating, plays_of(state), album_count(user_id, conn))
        .join(state, cond)
        .where(*filters, Artist.item_key.in_(page))
    )
    by_key = {r[0].item_key: r for r in rows.all()}
    genres = await main_genres(db, [r[0] for r in by_key.values()])
    items = []
    for key in page:
        if key in by_key:
            artist = by_key[key][0]
            item = artist_summary(by_key[key])
            item.country_code = found.get(key)
            item.genre = genres.get((artist.library_id, artist.item_key))
            items.append(item)
    return ArtistPage(items=items, total=len(ordered), offset=offset, limit=limit)


@router.get("/library/artists/index", response_model=list[AlbumIndexEntry])
async def artist_index(
    library_id: int,
    db: DbDep,
    user: UserDep,
    q: str | None = Query(default=None, max_length=200),
    tag: int | None = None,
    sort: ArtistSort = "title",
    reverse: Reverse = False,
) -> list[AlbumIndexEntry]:
    """Where each letter starts in Library → Artists by name, for the same search and
    filter: its position in the list, and how many artists are under it. Nothing for the
    other sorts (they have no such order)."""
    conn = await get_connection(db, user, library_id)
    if sort != "title":
        return []
    state, cond, where = visible(Artist, user.id, conn, mine=True)
    filters: list[ColumnElement[bool]] = list(where)
    if q:
        filters.append(Artist.title.ilike(like_pattern(q), escape="\\"))
    if tag is not None:
        filters.append(artist_has_tag(conn.library_id, tag))
    skip_articles = load_preferences(user).ignore_articles
    name = artist_sort_name(skip_articles)
    rows = await db.execute(
        select(name)
        .join(state, cond)
        .where(*filters)
        .order_by(*name_order(name, reverse, artist_sort_key(skip_articles)), Artist.item_key)
    )
    return index_entries([value for (value,) in rows.all()], letters=True)


@router.get("/library/artists/{item_key}/neighbours", response_model=ArtistNeighboursOut)
async def artist_neighbours(
    library_id: int, item_key: int, db: DbDep, user: UserDep
) -> ArtistNeighboursOut:
    """The artists just before and after this one, by name as the library lists them (to
    step through artist pages)."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Artist, user.id, conn, mine=True)
    skip_articles = load_preferences(user).ignore_articles
    name = artist_sort_name(skip_articles)
    folded = artist_sort_key(skip_articles)
    key = tuple_(letters_first(folded), folded, func.lower(name), Artist.item_key)
    here = (
        await db.execute(
            select(*key.clauses).join(state, cond).where(*where, Artist.item_key == item_key)
        )
    ).first()
    if here is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    at = tuple_(*(literal(v) for v in here))

    async def one(before: bool) -> ArtistNeighbourOut | None:
        order = [c.desc() for c in key.clauses] if before else list(key.clauses)
        row = (
            await db.execute(
                select(Artist.item_key, Artist.title)
                .join(state, cond)
                .where(*where, key < at if before else key > at)
                .order_by(*order)
                .limit(1)
            )
        ).first()
        return ArtistNeighbourOut(item_key=row[0], title=row[1]) if row else None

    return ArtistNeighboursOut(previous=await one(True), next=await one(False))


@router.get("/library/artists/{item_key}/appears-on", response_model=AppearsOnOut)
async def get_artist_appears_on(
    library_id: int, item_key: int, db: DbDep, user: UserDep
) -> AppearsOnOut:
    """Others' albums the artist is on: compilations of several artists, and songs that credit
    them as a guest (in the track artist, or in the title: "Song (feat. Them)")."""
    conn = await get_connection(db, user, library_id)
    a_state, a_cond, a_where = visible(Artist, user.id, conn)
    artist = await db.scalar(
        select(Artist).join(a_state, a_cond).where(*a_where, Artist.item_key == item_key)
    )
    if artist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    key = normalise_artist(artist.title)
    # A rough match in SQL (the name's longest word), then the exact one.
    words = sorted(re.findall(r"\w+", artist.title.lower()), key=len, reverse=True)
    rough: list[ColumnElement[bool]] = [Track.artist_key == key]
    if words:
        like = like_pattern(words[0])
        rough += [
            Track.original_title.ilike(like, escape="\\"),
            Track.title.ilike(like, escape="\\"),
        ]
    t_state, t_cond, t_where = visible(Track, user.id, conn)
    rows = (
        await db.execute(
            select(
                Track.item_key,
                Track.title,
                Track.artist_key,
                Track.original_title,
                Track.album_item_key,
                Track.disc,
                Track.number,
            )
            .join(t_state, t_cond)
            .where(
                *t_where,
                Track.album_item_key.is_not(None),
                # Not on their own albums.
                or_(Track.artist_item_key.is_(None), Track.artist_item_key != item_key),
                or_(*rough),
            )
        )
    ).all()
    # The library's artists, whose names aren't split: "Simon & Garfunkel" isn't "Simon".
    known = frozenset(
        k
        for k in await db.scalars(
            select(Artist.name_key).where(Artist.library_id == conn.library_id).distinct()
        )
        if k
    )
    songs: dict[int, list[Any]] = {}
    guest: set[int] = set()
    for row in rows:
        if credits(key, row.artist_key, row.original_title, row.title, known):
            songs.setdefault(row.album_item_key, []).append(row)
            if not leads(key, row.artist_key, row.original_title, known):
                guest.add(row.item_key)
    if not songs:
        return AppearsOnOut(albums=[])
    summaries = {
        a.item_key: a for a in await _albums(db, user.id, conn, Album.item_key.in_(list(songs)))
    }
    album_artists = (
        await db.execute(
            select(Album.item_key, Album.artist_item_key, Artist.title)
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Album.library_id,
                    Artist.item_key == Album.artist_item_key,
                ),
            )
            .where(Album.library_id == conn.library_id, Album.item_key.in_(list(songs)))
        )
    ).all()
    albums = [
        AppearsOnAlbum(
            **summaries[album_key].model_dump(),
            artist_item_key=artist_key,
            artist_title=artist_title,
            songs=[
                AppearsOnSong(item_key=r.item_key, title=r.title, guest=r.item_key in guest)
                for r in sorted(songs[album_key], key=lambda r: (r.disc or 1, r.number or 0))
            ],
        )
        for album_key, artist_key, artist_title in album_artists
        if album_key in summaries
    ]
    albums.sort(key=lambda a: (-(a.year or 0), a.title.lower()))
    return AppearsOnOut(albums=albums, featured=await _featured(db, user, conn, guest))


async def _featured(
    db: AsyncSession, user: User, conn: LibraryConnection, keys: set[int]
) -> list[TrackOut]:
    """These tracks, by others with the artist as a guest: each song once (its most popular
    release), the most popular first."""
    if not keys:
        return []
    state, cond, where = visible(Track, user.id, conn)
    rows = (
        await db.execute(
            select(Track, state.user_rating, plays_of(state), Album, Artist.title)
            .join(state, cond)
            .outerjoin(
                Album,
                and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
            )
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Track.library_id,
                    Artist.item_key == Track.artist_item_key,
                ),
            )
            .where(*where, Track.item_key.in_(keys))
            .order_by(Track.score.desc().nulls_last(), Track.title, Track.item_key)
        )
    ).all()
    once: dict[tuple[str | None, str | None], TrackOut] = {}
    by: dict[int, Credit] = {}
    for track, rating, plays, album, artist in rows:
        shown = _track_out(track, rating, plays, album)
        if once.setdefault((track.artist_key, track.title_norm), shown) is shown:
            # (A guest named in the title only: the album's artist is who it's by.)
            by[track.item_key] = (track.original_title or artist, track.artist_item_key)
    tracks = list(once.values())
    found = await credited(db, user.id, conn, by.values())
    for shown in tracks:
        shown.artist_parts = found.get(by[shown.item_key], [])
    await _with_covers(db, user.id, conn, tracks)
    return await _with_lyrics(db, user, conn.library_id, tracks)


@router.get("/library/artists/{item_key}/covers", response_model=ArtistCoversOut)
async def get_artist_covers(
    library_id: int, item_key: int, db: DbDep, user: UserDep
) -> ArtistCoversOut:
    """The artist's covers of other people's songs, and their songs others covered, as Cover
    songs found them in the library."""
    conn = await get_connection(db, user, library_id)
    a_state, a_cond, a_where = visible(Artist, user.id, conn)
    artist = await db.scalar(
        select(Artist).join(a_state, a_cond).where(*a_where, Artist.item_key == item_key)
    )
    if artist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    key = normalise_artist(artist.title)
    t_state, t_cond, t_where = visible(Track, user.id, conn)
    with_album = and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key)
    decided = (SongCover.status == "cover", settled())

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
                    Track.item_key.label("rk"),
                    Track.title,
                    Track.title_norm,
                    Track.artist_key,
                    Track.original_title.label("track_artist"),
                    Track.album_item_key,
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
                    or_(Track.artist_item_key == item_key, Track.artist_key == key),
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
                    *decided, SongCover.original_artist.ilike(like_pattern(words[0]), escape="\\")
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
                            Track.item_key.label("rk"),
                            Track.title,
                            Track.title_norm,
                            Track.artist_key,
                            Track.original_title.label("track_artist"),
                            Track.artist_item_key,
                            Track.album_item_key,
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
                    select(Artist.name_key, Artist.item_key, Artist.title)
                    .join(a_state, a_cond)
                    .where(*a_where, Artist.name_key.in_(credited))
                )
            ).all()
            if k is not None
        }
    originals = await _originals(
        db,
        user.id,
        conn,
        {
            (r.SongCover.original_artist, r.SongCover.original_title)
            for r in mine
            if r.SongCover.original_artist
        }
        | {(artist.title, by_song[(r.artist_key, r.title_norm)].original_title) for r in covered},
    )
    out_mine = [
        ArtistCover(
            item_key=r.rk,
            title=r.title,
            artist=(r.track_artist or (names[r.artist_key][1] if r.artist_key in names else None))
            if r.artist_key != key
            else None,
            artist_item_key=names[r.artist_key][0]
            if r.artist_key != key and r.artist_key in names
            else None,
            album_item_key=r.album_item_key,
            album_title=r.album_title,
            year=r.year,
            cover_of=_cover_of(
                r.SongCover.original_artist,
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
                item_key=r.rk,
                title=r.title,
                artist=r.track_artist or (who[1] if who else None),
                artist_item_key=who[0] if who else None,
                album_item_key=r.album_item_key,
                album_title=r.album_title,
                year=r.year,
                original_title=cover.original_title,
                original_item_key=own.item_key if own else None,
                original_album_item_key=own.album_item_key if own else None,
                original_versions=own.versions if own else 0,
                cover_url=cover.performance_url,
                source=cover.source,
            )
        )
    return ArtistCoversOut(covers=out_mine, covered=out_covered)


_YEARS_SOURCES = {"wikipedia": "Wikipedia", "wikidata": "Wikidata", "musicbrainz": "MusicBrainz"}


async def _years_active(db: DbDep, mbid: str | None) -> tuple[YearsActiveOut | None, bool]:
    """The years an artist has been active, as far as is known, and whether they're being
    looked up now (the worker is asked when nothing is kept, or it's a month old)."""
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return None, False
    row = await db.get(ArtistYears, mbid)
    if active_years.due(row, dt.datetime.now(dt.UTC)):
        await enqueue_active_years(mbid)
    if row is None:
        return None, True
    if not row.periods or not row.source:
        return None, False
    return (
        YearsActiveOut(
            periods=[ActivePeriodOut(start=int(p[0] or 0), end=p[1]) for p in row.periods],
            source=_YEARS_SOURCES.get(row.source, row.source),
            url=row.url,
        ),
        False,
    )


@router.get("/library/artists/{item_key}/members", response_model=BandMembersOut)
async def get_artist_members(
    library_id: int, item_key: int, db: DbDep, user: UserDep
) -> BandMembersOut:
    """A band's members, current ones first, with a short Wikipedia summary and photo each.
    Looked up by the worker the first time (and once a month): "looking" until then."""
    conn = await get_connection(db, user, library_id)
    a_state, a_cond, a_where = visible(Artist, user.id, conn)
    artist = await db.scalar(
        select(Artist).join(a_state, a_cond).where(*a_where, Artist.item_key == item_key)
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
        select(Artist.item_key, Artist.mbid, Artist.name_key)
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
                item_key=in_library.get(m["mbid"])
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
    """A band member's photo, as Humpback keeps it (from Wikimedia Commons)."""
    if not musicbrainz.MBID.fullmatch(mbid):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    try:
        body = await asyncio.to_thread(band_members.photo_path(settings, mbid).read_bytes)
    except OSError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found") from exc
    kind = "image/png" if body.startswith(b"\x89PNG") else "image/jpeg"
    return Response(body, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})


@router.get("/library/artists/{item_key}", response_model=ArtistDetail)
async def get_artist(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    tz: TzQuery = "UTC",
) -> ArtistDetail:
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Artist, user.id, conn)
    row = (
        await db.execute(
            select(Artist, state.user_rating, plays_of(state), album_count(user.id, conn))
            .join(state, cond)
            .where(*where, Artist.item_key == item_key)
        )
    ).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
    artist = row[0]

    names = list(
        await db.scalars(
            select(SimilarArtist.name)
            .where(
                SimilarArtist.library_id == conn.library_id,
                SimilarArtist.artist_item_key == item_key,
            )
            .order_by(SimilarArtist.position)
        )
    )
    in_library: dict[str, int] = {}
    if names:
        s2, c2, w2 = visible(Artist, user.id, conn)
        matches = await db.execute(
            select(func.lower(Artist.title), Artist.item_key)
            .join(s2, c2)
            .where(*w2, func.lower(Artist.title).in_([n.lower() for n in names]))
        )
        in_library = {name: key for name, key in matches.all()}

    listens = await stats.item_listens(db, user.id, _zone(tz), {normalise_artist(artist.title)})
    top_tracks = await _top_tracks(db, user.id, conn, item_key)
    titles = await _title_norms(db, conn.library_id, [t.item_key for t in top_tracks])
    await _with_covers(db, user.id, conn, top_tracks)
    await with_credits(db, user.id, conn, top_tracks)
    summary = artist_summary(row)
    summary.plays = max(summary.plays, listens.listens)
    # What fanart.tv has for it, as far as is known (Play's header: drawn only with a picture).
    from humpback import artist_art  # (here: it imports the artwork code, which imports this)

    fanart: ArtistFanartOut | None
    mbid = artist.mbid
    if not mbid:
        found = await db.get(ArtistArtwork, (artist.library_id, artist.item_key))
        mbid = found.mbid if found else None
    real = bool(mbid)
    mbid = artist_art.key_of(artist, mbid)
    if not real or not (await get_fanart_api_key(db, settings))[0]:
        # Nothing to ask fanart.tv: only what the owner chose for the artist. (Which part of
        # the picture shows goes for the library's own picture too.)
        picked = artist_art.chosen(settings, mbid, "background")
        fanart = ArtistFanartOut(
            background=picked,
            logo=artist_art.chosen(settings, mbid, "logo"),
            background_chosen=picked,
            logo_chosen=artist_art.chosen(settings, mbid, "logo"),
            version=artist_art.version(settings, mbid),
            spot=artist_art.spot_of(settings, mbid)[0],
        )
    else:
        seen = artist_art.known(settings, mbid)
        fanart = (
            ArtistFanartOut(
                **seen,
                background_chosen=artist_art.chosen(settings, mbid, "background"),
                logo_chosen=artist_art.chosen(settings, mbid, "logo"),
                version=artist_art.version(settings, mbid),
                spot=artist_art.spot_of(settings, mbid)[0],
            )
            if seen is not None
            else None
        )
    about, about_looking = await about_for(
        db, "artist", mbid, artist.summary, (artist.library_id, artist.item_key)
    )
    years, years_looking = await _years_active(db, mbid if real else None)
    return ArtistDetail(
        **summary.model_dump(),
        in_my_library=await db.scalar(
            select(in_my_library(Artist, user.id, conn.library_id)).where(
                Artist.library_id == conn.library_id, Artist.item_key == item_key
            )
        )
        if conn.my_library_on
        else None,
        summary=artist.summary,
        about=about,
        about_looking=about_looking,
        art=artist.art,
        fanart=fanart,
        country=await artist_country(
            db,
            conn.library_id,
            ArtistKey(artist.item_key, artist.title, artist.mbid, artist.name_key),
        ),
        flag=flag_of(mbid),
        years_active=years,
        years_looking=years_looking,
        tags=await _tags_for(db, conn.library_id, item_key),
        similar=[SimilarArtistOut(name=n, item_key=in_library.get(n.lower())) for n in names],
        albums=await _albums_with_lyrics(
            db,
            user,
            conn.library_id,
            await _albums(db, user.id, conn, by_artist(item_key)),
        ),
        top_tracks=await _with_lyrics(
            db,
            user,
            conn.library_id,
            await _with_seen_live(
                db, user.id, _with_listens(top_tracks, titles, listens), artist.title
            ),
        ),
        your_listens=_listens_out(listens),
    )


# Each of the user's artists, and the distinct other artists of theirs it's linked to by
# Plex's similar lists (it lists them, or they list it) or its sonic analysis (sounds like:
# either way). Only artists Plex has either for (an artist it knows nothing about isn't an
# island).
_ARTIST_LINKS = text(
    """
    WITH mine AS (
        SELECT a.item_key, a.title, lower(a.title) AS name, a.thumb,
               greatest(s.view_count, s.listens) AS plays
        FROM artists a
        JOIN user_item_state s
          ON s.user_id = :user_id AND s.library_id = a.library_id AND s.item_key = a.item_key
        WHERE a.library_id = :library_id AND a.section_key = ANY(:sections)
          AND (NOT :mine OR EXISTS (
              SELECT 1 FROM my_library_artists y
              WHERE y.user_id = :user_id AND y.library_id = a.library_id
                AND y.artist_item_key = a.item_key AND y.beyond = 0
          ))
    ),
    edges AS (
        SELECT sa.artist_item_key AS a, m.item_key AS b
        FROM similar_artists sa
        JOIN mine m ON m.name = lower(sa.name)
        WHERE sa.library_id = :library_id
          AND sa.artist_item_key IN (SELECT item_key FROM mine)
          AND m.item_key <> sa.artist_item_key
    ),
    sonic AS (
        SELECT n.artist_item_key AS a, n.neighbour_item_key AS b
        FROM sonic_neighbours n
        WHERE n.library_id = :library_id
          AND n.artist_item_key IN (SELECT item_key FROM mine)
          AND n.neighbour_item_key IN (SELECT item_key FROM mine)
    ),
    links AS (
        SELECT a AS k, b AS other FROM edges UNION SELECT b, a FROM edges
        UNION SELECT a, b FROM sonic UNION SELECT b, a FROM sonic
    )
    SELECT m.item_key, m.title, m.thumb, coalesce(m.plays, 0) AS plays,
           count(DISTINCT l.other) AS links
    FROM mine m
    LEFT JOIN links l ON l.k = m.item_key
    WHERE EXISTS (
        SELECT 1 FROM similar_artists x
        WHERE x.library_id = :library_id AND x.artist_item_key = m.item_key
    ) OR EXISTS (
        -- (A server with sonic analysis knows every artist: one with no links is an island.)
        SELECT 1 FROM sonic_scans x WHERE x.library_id = :library_id AND x.links > 0
    )
    GROUP BY m.item_key, m.title, m.thumb, m.plays
    """
)


@router.get("/library/artist-links", response_model=list[ArtistLinksOut])
async def artist_links(
    library_id: int,
    db: DbDep,
    user: UserDep,
    order: Literal["islands", "hubs"] = "hubs",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ArtistLinksOut]:
    """Islands: the artists with the fewest similar artists in the library (the ones played
    most first); hubs: the most. For Play's home."""
    conn = await get_connection(db, user, library_id)
    rows = list(
        (
            await db.execute(
                _ARTIST_LINKS,
                {
                    "user_id": user.id,
                    "library_id": conn.library_id,
                    "sections": conn.music_section_keys,
                    "mine": conn.my_library_on,
                },
            )
        ).all()
    )
    if order == "islands":
        rows.sort(key=lambda r: (r.links, -r.plays, r.title.lower()))
    else:
        rows.sort(key=lambda r: (-r.links, -r.plays, r.title.lower()))
    return [
        ArtistLinksOut(
            item_key=r.item_key, title=r.title, thumb=r.thumb, links=r.links, plays=r.plays
        )
        for r in rows[:limit]
    ]


@router.get("/library/artists/{item_key}/sounds-like", response_model=list[SimilarArtistOut])
async def sounds_like(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
) -> list[SimilarArtistOut]:
    """Artists in the library that sound like this one, closest first, by our own analysis
    (humpback.sonic_artists); none while there's none. (Similar artists, by listeners, are
    the artist's own.)"""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Artist, user.id, conn, mine=True)
    near = await db.execute(
        select(Artist.item_key, Artist.title)
        .join(state, cond)
        .join(
            SonicNeighbour,
            (SonicNeighbour.library_id == Artist.library_id)
            & (SonicNeighbour.neighbour_item_key == Artist.item_key),
        )
        .where(*where, SonicNeighbour.artist_item_key == item_key)
        .order_by(SonicNeighbour.rank.nulls_last(), Artist.title)
        .limit(20)
    )
    return [SimilarArtistOut(name=title, item_key=key) for key, title in near]
