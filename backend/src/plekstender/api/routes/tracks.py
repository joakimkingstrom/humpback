"""Every track in the library as a table (Play's Tracks page): searched, filtered, sorted and
paged, with what each of the page's columns shows.

Like the rest of the library, only what the user's own Plex account can see, in the music
libraries they chose."""

from __future__ import annotations

import datetime as dt
import time
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Query
from sqlalchemy import (
    BigInteger,
    ColumnElement,
    Text,
    and_,
    any_,
    bindparam,
    case,
    exists,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy import cast as sql_cast
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import aliased

from plekstender.api.deps import DbDep, UserDep
from plekstender.api.routes.library import _VARIOUS, _like, _release_type, plays_of, visible
from plekstender.api.routes.servers import get_user_server
from plekstender.api.schemas import TrackCover, TrackListPage, TrackRow
from plekstender.db.models import Album, Artist, ItemTag, MediaFile, SongCover, Tag, Track
from plekstender.tags.lyrics_kinds import Kind, best
from plekstender.tags.read import LYRICS_READER

router = APIRouter(prefix="/api/servers/{server_id}", tags=["library"])

TrackSort = Literal[
    "title",
    "artist",
    "album",
    "year",
    "length",
    "plays",
    "last_played",
    "rating",
    "added",
    "popularity",
    "format",
    "size",
]

# A file's type, from its name ("…/01 Angel.flac" -> "flac").
FORMAT = func.lower(func.substring(Track.file_path, r"\.([A-Za-z0-9]+)$"))
# How many genres a row shows.
GENRES = 3


# The lyrics a "with" filter takes: any words (not an instrumental's), synced (by the line or
# the word), or by the word.
LYRICS_OF = {
    "yes": ("word", "synced", "plain"),
    "synced": ("word", "synced"),
    "word": ("word",),
}


def _has_lyrics(kinds: tuple[str, ...]) -> ColumnElement[bool]:
    """Its files (read for lyrics) have lyrics of one of these kinds."""
    return exists().where(
        MediaFile.server_id == Track.server_id,
        MediaFile.rating_key == Track.rating_key,
        MediaFile.reader >= LYRICS_READER,
        MediaFile.error.is_(None),
        MediaFile.lyrics.in_(kinds),
    )


def _covers_filter(which: str, server_id: int) -> ColumnElement[bool]:
    """Tracks → Covers: a track that's a cover; or the original of a cover in the library
    (the cover's original, keyed as tracks are, is this track, and the cover is a track here)."""
    if which in ("only", "none"):
        is_cover = exists().where(
            SongCover.artist_key == Track.artist_key,
            SongCover.title_norm == Track.title_norm,
            SongCover.status == "cover",
        )
        return is_cover if which == "only" else ~is_cover
    cover = aliased(Track)
    return exists().where(
        SongCover.status == "cover",
        SongCover.original_artist_key == Track.artist_key,
        SongCover.original_title_norm == Track.title_norm,
        exists().where(
            cover.server_id == server_id,
            cover.artist_key == SongCover.artist_key,
            cover.title_norm == SongCover.title_norm,
        ),
    )


# Each song's listed version, by the filters asked for (user, connection, filters): worked out
# with every track ranked, so kept this long (s), for a new sort or page; this many at most.
FIRSTS_FOR = 45.0
FIRSTS_KEPT = 64
_FIRSTS: dict[tuple[Any, ...], tuple[float, dict[int, int]]] = {}


def forget_tracks_order(user_id: int) -> None:
    """Someone's kept lists of songs go (a rating changed: the rating filters' lists with it)."""
    for key in [k for k in _FIRSTS if k[0] == user_id]:
        _FIRSTS.pop(key, None)


@router.get("/library/tracks", response_model=TrackListPage)
async def list_tracks(
    server_id: int,
    db: DbDep,
    user: UserDep,
    q: str | None = Query(default=None, max_length=200),
    tag: Annotated[list[int], Query(max_length=10)] = [],  # noqa: B006 (FastAPI copies it)
    year_from: int | None = Query(default=None, ge=0, le=3000),
    year_to: int | None = Query(default=None, ge=0, le=3000),
    rating: int | None = Query(
        default=None, ge=0, le=5, description="At least this many stars; 0: not rated."
    ),
    played: Literal["yes", "no"] | None = None,
    added_days: int | None = Query(default=None, ge=1, le=36500),
    format: str | None = Query(default=None, pattern=r"^[a-z0-9]{1,10}$"),
    lyrics: Literal["yes", "synced", "word", "no"] | None = Query(
        default=None,
        description="With lyrics (any words), synced ones (by the line or the word), by the "
        "word, or without.",
    ),
    covers: Literal["only", "none", "originals"] | None = Query(
        default=None,
        description="Covers (as the covers lookup found them): only covers; none (everything "
        "else, not looked up yet too); originals (the tracks a cover in the library is of).",
    ),
    versions: Literal["one", "all"] = Query(
        default="one",
        description="one: each song once (its oldest release, with how many versions it has); "
        "all: every version as a row of its own.",
    ),
    versions_of: int | None = Query(
        default=None,
        description="Only this track's versions (the same artist and title without its "
        "bracketed or dashed suffix), oldest first, the track itself among them.",
    ),
    sort: TrackSort = "artist",
    desc: bool = False,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
) -> TrackListPage:
    """Every track: searched (by title, artist or album); filtered by genre, style or mood (the
    track's, its album's or its artist's; all of those asked for), by year, your rating,
    played or not, added lately, file type, and lyrics; sorted by any column. By default each
    song is listed once, as its oldest release, with how many versions there are of it
    (`versions_of` lists them)."""
    us = await get_user_server(db, user, server_id)
    state, cond, where = visible(Track, user.id, us)
    artist = func.coalesce(Track.original_title, Artist.title)
    plays = plays_of(state)
    last_played = func.greatest(state.last_viewed_at, state.last_listened_at)

    def query(*columns: Any) -> Any:
        return (
            select(*columns)
            .select_from(Track)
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
        )

    filters: list[Any] = list(where)
    if q:
        like = _like(q)
        filters.append(
            or_(
                Track.title.ilike(like, escape="\\"),
                artist.ilike(like, escape="\\"),
                Album.title.ilike(like, escape="\\"),
            )
        )
    for tag_id in tag:
        tagged = select(ItemTag.rating_key).where(
            ItemTag.server_id == us.server_id, ItemTag.tag_id == tag_id
        )
        filters.append(
            or_(
                Track.rating_key.in_(tagged),
                Track.album_rating_key.in_(tagged),
                Track.artist_rating_key.in_(tagged),
            )
        )
    if year_from is not None:
        filters.append(Album.year >= year_from)
    if year_to is not None:
        filters.append(Album.year <= year_to)
    if rating == 0:
        filters.append(or_(state.user_rating.is_(None), state.user_rating == 0))
    elif rating is not None:
        filters.append(state.user_rating >= rating * 2)
    if played == "yes":
        filters.append(plays > 0)
    elif played == "no":
        filters.append(plays == 0)
    if added_days is not None:
        filters.append(Track.added_at >= dt.datetime.now(dt.UTC) - dt.timedelta(days=added_days))
    if format:
        filters.append(FORMAT == format)
    if lyrics == "no":
        filters.append(~_has_lyrics(LYRICS_OF["yes"]))
    elif lyrics is not None:
        filters.append(_has_lyrics(LYRICS_OF[lyrics]))
    if covers is not None:
        filters.append(_covers_filter(covers, us.server_id))

    # A song: its artist and its title without any suffix (each track on its own without one).
    song_artist = func.coalesce(Track.artist_key, sql_cast(Track.artist_rating_key, Text), "")
    song_title = func.coalesce(Track.title_core, sql_cast(Track.rating_key, Text))
    if versions_of is not None:
        # The song's versions: those grouped with it (the same expressions, worked out for it in
        # SQL), under the same filters as the list, so they're the ones its count counted.
        of_song = query(song_artist, song_title).where(*where, Track.rating_key == versions_of)
        its = (await db.execute(of_song)).first()
        if its is None:
            return TrackListPage(items=[], total=0, offset=offset, limit=limit, formats=[])
        filters = [*filters, song_artist == its[0], song_title == its[1]]
        sort, desc, versions = "year", False, "all"

    by_artist = func.lower(func.coalesce(Track.original_title, Artist.title_sort, Artist.title))
    by_title = func.lower(func.coalesce(Track.title_sort, Track.title))
    primary: dict[str, Any] = {
        "title": by_title,
        "artist": by_artist,
        "album": func.lower(func.coalesce(Album.title_sort, Album.title)),
        "year": Album.year,
        "length": Track.duration_ms,
        "plays": plays,
        "last_played": last_played,
        "rating": state.user_rating,
        "added": Track.added_at,
        "popularity": Track.popularity,
        "format": FORMAT,
        "size": Track.file_size,
    }
    first = primary[sort]
    # (Then as an album's tracks are, within each artist.)
    order = [
        (first.desc() if desc else first.asc()).nulls_last(),
        by_artist,
        Album.year.nulls_last(),
        func.lower(Album.title),
        Track.disc.nulls_last(),
        Track.number.nulls_last(),
        Track.rating_key,
    ]
    # Which of a song's versions is the one listed: by its album's kind (an album first, then a
    # compilation of the artist's own, an EP, a single, a compilation of various artists, live
    # last; a live album is one Plex calls live, or one called "… Live …" or after a date, as
    # bootlegs are), then the oldest, then the most played.
    album_kind = func.lower(_release_type())
    various = func.lower(func.btrim(func.coalesce(Artist.title, ""))).in_(sorted(_VARIOUS))
    live = or_(
        album_kind == "live",
        Album.title.op("~*")(r"(\mlive\M|^\d{4}-\d{2}-\d{2})"),
        Track.title.op("~*")(r"[(\[-]\s*live\M"),
    )
    preference = case(
        (live, literal(6)),
        (album_kind == "album", literal(0)),
        (and_(album_kind == "compilation", ~various), literal(1)),
        (album_kind == "ep", literal(2)),
        (album_kind == "single", literal(3)),
        (album_kind == "compilation", literal(5)),
        else_=literal(4),
    )
    count_of: dict[int, int] = {}
    if versions == "one":
        # Each song once: the oldest release among those the filters let through (then the
        # most played), and how many there are.
        song = (song_artist, song_title)
        ranked = (
            query(
                Track.rating_key.label("rk"),
                func.row_number()
                .over(
                    partition_by=song,
                    order_by=(
                        preference,
                        Album.year.asc().nulls_last(),
                        plays.desc(),
                        Track.rating_key,
                    ),
                )
                .label("n"),
                func.count().over(partition_by=song).label("versions"),
            )
            .where(*filters)
            .subquery()
        )
        # Which version of each song is listed, and how many there are, is the slow part (every
        # track ranked): worked out once for these filters and kept a little while, so a new
        # sort, the other way round, or the next page only sorts what's known.
        cache_key = (
            user.id,
            us.id,
            q,
            tuple(tag),
            year_from,
            year_to,
            rating,
            played,
            added_days,
            format,
            lyrics,
            covers,
        )
        hit = _FIRSTS.get(cache_key)
        if hit is not None and time.monotonic() - hit[0] < FIRSTS_FOR:
            versions_of_song = hit[1]
        else:
            ranking = await db.execute(
                select(ranked.c.rk, ranked.c.versions).where(ranked.c.n == 1)
            )
            versions_of_song = dict(ranking.all())
            _FIRSTS[cache_key] = (time.monotonic(), versions_of_song)
            while len(_FIRSTS) > FIRSTS_KEPT:
                _FIRSTS.pop(next(iter(_FIRSTS)))
        total = len(versions_of_song)
        listed = bindparam("listed", list(versions_of_song), type_=ARRAY(BigInteger))
        rows = (
            await db.execute(
                query(Track, Album, artist, plays, last_played, state.user_rating, FORMAT)
                .where(*where, Track.rating_key == any_(listed))
                .order_by(*order)
                .offset(offset)
                .limit(limit)
            )
        ).all()
        keys = [row[0].rating_key for row in rows]
        count_of = {k: versions_of_song[k] for k in keys if k in versions_of_song}
    else:
        total = await db.scalar(query(func.count()).where(*filters)) or 0
        rows = (
            await db.execute(
                query(Track, Album, artist, plays, last_played, state.user_rating, FORMAT)
                .where(*filters)
                .order_by(*order)
                .offset(offset)
                .limit(limit)
            )
        ).all()
        keys = [row[0].rating_key for row in rows]

    # Each row's genres: its album's, else its artist's.
    owners = {r[0].album_rating_key for r in rows} | {r[0].artist_rating_key for r in rows}
    owners.discard(None)
    genre_rows = await db.execute(
        select(ItemTag.rating_key, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(
            ItemTag.server_id == us.server_id,
            ItemTag.rating_key.in_(owners),
            Tag.kind == "genre",
        )
        .order_by(Tag.name)
    )
    genres: dict[int, list[str]] = {}
    for key, name in genre_rows.all():
        genres.setdefault(key, []).append(name)

    # The best lyrics each one's files have (None: none of its files read for them yet).
    found: dict[int, Kind | None] = {}
    lyric_rows = await db.execute(
        select(MediaFile.rating_key, MediaFile.lyrics).where(
            MediaFile.server_id == us.server_id,
            MediaFile.rating_key.in_(keys),
            MediaFile.reader >= LYRICS_READER,
            MediaFile.error.is_(None),
        )
    )
    for file_of, kind in lyric_rows.all():
        if file_of is not None:
            found[file_of] = best(found.get(file_of), cast("Kind | None", kind))

    # The covers among them (SecondHandSongs or MusicBrainz, when cover songs are on), with whose
    # song each is.
    cover_rows = await db.execute(
        select(Track.rating_key, SongCover.original_artist, SongCover.original_title)
        .join(
            SongCover,
            and_(
                SongCover.artist_key == Track.artist_key, SongCover.title_norm == Track.title_norm
            ),
        )
        .where(
            Track.server_id == us.server_id,
            Track.rating_key.in_(keys),
            SongCover.status == "cover",
        )
    )
    cover_ofs = {key: TrackCover(artist=by, title=title) for key, by, title in cover_rows.all()}

    formats: list[str] = []
    if offset == 0:
        formats = [
            f
            for (f,) in (
                await db.execute(
                    query(FORMAT)
                    .where(*where, FORMAT.is_not(None))
                    .group_by(FORMAT)
                    .order_by(FORMAT)
                )
            ).all()
        ]

    items = []
    for track, album, artist_name, n, last, user_rating, kind in rows:
        items.append(
            TrackRow(
                rating_key=track.rating_key,
                title=track.title,
                artist=artist_name,
                artist_rating_key=track.artist_rating_key,
                album_title=album.title if album else None,
                album_rating_key=track.album_rating_key,
                album_thumb=album.thumb if album else None,
                year=album.year if album else None,
                disc=track.disc,
                number=track.number,
                duration_ms=track.duration_ms,
                plays=n,
                last_played=last,
                user_rating=user_rating,
                added_at=track.added_at,
                popularity=track.popularity,
                genres=(
                    genres.get(track.album_rating_key or -1)
                    or genres.get(track.artist_rating_key or -1)
                    or []
                )[:GENRES],
                format=kind,
                size=track.file_size,
                lyrics=((found[track.rating_key] or "none") if track.rating_key in found else None),
                versions=count_of.get(track.rating_key, 1),
                cover_of=cover_ofs.get(track.rating_key),
            )
        )
    return TrackListPage(items=items, total=total, offset=offset, limit=limit, formats=formats)
