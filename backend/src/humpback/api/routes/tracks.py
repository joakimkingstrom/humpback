"""Every track in the library as a table (Play's Tracks page): searched, filtered, sorted and
paged, with what each of the page's columns shows.

Like the rest of the library, only what the user's own Plex account can see, in the music
libraries they chose."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from typing import Annotated, Any, Literal, cast, get_args

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import (
    ColumnElement,
    Text,
    and_,
    case,
    exists,
    func,
    literal,
    or_,
    select,
    true,
)
from sqlalchemy import cast as sql_cast
from sqlalchemy.orm import aliased

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.servers import get_user_server
from humpback.api.schemas import TrackCover, TrackListPage, TrackRow
from humpback.db.models import (
    Album,
    Artist,
    ItemTag,
    Listen,
    MediaFile,
    ScrobbledArtistChoice,
    SongCover,
    Tag,
    Track,
)
from humpback.library.queries import VARIOUS, like_pattern, plays_of, visible
from humpback.tags.lyrics_kinds import Kind, best
from humpback.tags.read import LYRICS_READER

router = APIRouter(prefix="/api/libraries/{library_id}", tags=["library"])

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
    "recent",
]
# A further sort (`then`): a column, ":desc" for most first.
THEN = rf"^({'|'.join(get_args(TrackSort))})(:desc)?$"

# "Lately", for the plays a track has had lately (the `recent` sort, On repeat): this many days.
RECENT_DAYS = 30

# How many genres a row shows.
GENRES = 3


# The lyrics a "with" filter takes: any words (not an instrumental's), synced (by the line or
# the word), or by the word.
LYRICS_OF = {
    "yes": ("word", "synced", "plain"),
    "synced": ("word", "synced"),
    "word": ("word",),
}


def _recent_plays(user_id: int, library_id: int, keys: Sequence[int] | None = None) -> Any:
    """(track, how often it was listened to in the last RECENT_DAYS days): the person's history
    (Plex plays and imports) matched to the library as the play counts are
    (`history.listen_counts`): by title and track or album artist, an artist scrobbled under
    another name counted as the library's. Every version of a song has its song's count.
    `keys`: only these tracks."""
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=RECENT_DAYS)
    choice = aliased(ScrobbledArtistChoice)
    by = func.coalesce(choice.to_key, Listen.artist_key)
    heard = (
        select(by.label("artist_key"), Listen.track_key, func.count().label("n"))
        .outerjoin(
            choice,
            and_(
                choice.user_id == Listen.user_id,
                choice.artist_key == Listen.artist_key,
                choice.to_key.is_not(None),
            ),
        )
        .where(
            Listen.user_id == user_id,
            Listen.duplicate_of.is_(None),
            Listen.listened_at >= since,
        )
        .group_by(by, Listen.track_key)
        .cte("heard")
    )
    track, artist = aliased(Track), aliased(Artist)
    found = (
        select(track.rating_key, func.sum(heard.c.n).label("n"))
        .select_from(heard)
        .join(track, and_(track.library_id == library_id, track.title_norm == heard.c.track_key))
        .outerjoin(
            artist,
            and_(
                artist.library_id == track.library_id, artist.rating_key == track.artist_rating_key
            ),
        )
        .where(or_(heard.c.artist_key == track.artist_key, heard.c.artist_key == artist.name_key))
        .group_by(track.rating_key)
    )
    return found if keys is None else found.where(track.rating_key.in_(keys))


def _has_lyrics(kinds: tuple[str, ...]) -> ColumnElement[bool]:
    """Its files (read for lyrics) have lyrics of one of these kinds."""
    return exists().where(
        MediaFile.library_id == Track.library_id,
        MediaFile.rating_key == Track.rating_key,
        MediaFile.reader >= LYRICS_READER,
        MediaFile.error.is_(None),
        MediaFile.lyrics.in_(kinds),
    )


def _covers_filter(which: str, library_id: int) -> ColumnElement[bool]:
    """Tracks → Covers: a track that's a cover; or the original of a cover in the library
    (the cover's original, keyed as tracks are, is this track, and the cover is a track here)."""
    if which in ("only", "none"):
        is_cover = or_(
            exists().where(
                SongCover.artist_key == Track.artist_key,
                SongCover.title_norm == Track.title_norm,
                SongCover.status == "cover",
            ),
            Track.cover_of.is_not(None),  # (the file's tag says whose song it is)
        )
        return is_cover if which == "only" else ~is_cover
    cover = aliased(Track)
    return exists().where(
        SongCover.status == "cover",
        SongCover.original_artist_key == Track.artist_key,
        SongCover.original_title_norm == Track.title_norm,
        exists().where(
            cover.library_id == library_id,
            cover.artist_key == SongCover.artist_key,
            cover.title_norm == SongCover.title_norm,
        ),
    )


@router.get("/library/tracks", response_model=TrackListPage)
async def list_tracks(
    library_id: int,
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
    then: Annotated[
        list[str],
        Query(
            max_length=2,
            description='Sorted further by these, in turn, when the sort ties: a column, ":desc" '
            'for most first ("year", "plays:desc").',
        ),
    ] = [],  # noqa: B006 (FastAPI copies it)
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
) -> TrackListPage:
    """Every track: searched (by title, artist or album); filtered by genre, style or mood (the
    track's, its album's or its artist's; all of those asked for), by year, your rating,
    played or not, added lately, file type, and lyrics; sorted by any column. By default each
    song is listed once, as its oldest release, with how many versions there are of it
    (`versions_of` lists them)."""
    further: list[tuple[str, bool]] = []
    for asked in then:
        if not re.match(THEN, asked):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Can't sort by {asked!r}")
        column, _, how = asked.partition(":")
        further.append((column, how == "desc"))
    us = await get_user_server(db, user, library_id)
    state, cond, where = visible(Track, user.id, us)
    plays = plays_of(state)
    last_played = func.greatest(state.last_viewed_at, state.last_listened_at)

    # Which tracks, in which order, is worked out from as little as it takes, for every track
    # the filters let through; the page's rows are then read in full (below). What comes from
    # a track's album or artist is worked out once for each of those (the two lists here),
    # not once for each of its tracks.
    album_kind = func.lower(Album.release_type)
    al = (
        select(
            Album.rating_key,
            Album.year,
            Album.title,
            func.lower(Album.title).label("title_lower"),
            func.lower(func.coalesce(Album.title_sort, Album.title)).label("sort_title"),
            album_kind.label("kind"),
            # A live album: one Plex calls live, or one called "… Live …" or after a date,
            # as bootlegs are.
            or_(album_kind == "live", Album.title.op("~*")(r"(\mlive\M|^\d{4}-\d{2}-\d{2})")).label(
                "live"
            ),
        )
        .where(Album.library_id == us.library_id)
        .cte("al")
        .prefix_with("MATERIALIZED")
    )
    ar = (
        select(
            Artist.rating_key,
            Artist.title,
            func.lower(func.coalesce(Artist.title_sort, Artist.title)).label("sort_name"),
            func.lower(func.btrim(Artist.title)).in_(sorted(VARIOUS)).label("various"),
        )
        .where(Artist.library_id == us.library_id)
        .cte("ar")
        .prefix_with("MATERIALIZED")
    )
    artist = func.coalesce(Track.original_title, ar.c.title)

    # (Only worked out for the whole library when that's what it's sorted by.)
    recent = (
        _recent_plays(user.id, us.library_id).cte("recent").prefix_with("MATERIALIZED")
        if sort == "recent" or any(column == "recent" for column, _ in further)
        else None
    )

    def listing(*columns: Any) -> Any:
        found = (
            select(*columns)
            .select_from(Track)
            .join(state, cond)
            .outerjoin(al, al.c.rating_key == Track.album_rating_key)
            .outerjoin(ar, ar.c.rating_key == Track.artist_rating_key)
        )
        if recent is not None:
            found = found.outerjoin(recent, recent.c.rating_key == Track.rating_key)
        return found

    filters: list[Any] = list(where)
    if q:
        like = like_pattern(q)
        filters.append(
            or_(
                Track.title.ilike(like, escape="\\"),
                artist.ilike(like, escape="\\"),
                al.c.title.ilike(like, escape="\\"),
            )
        )
    for tag_id in tag:
        tagged = select(ItemTag.rating_key).where(
            ItemTag.library_id == us.library_id, ItemTag.tag_id == tag_id
        )
        filters.append(
            or_(
                Track.rating_key.in_(tagged),
                Track.album_rating_key.in_(tagged),
                Track.artist_rating_key.in_(tagged),
            )
        )
    if year_from is not None:
        filters.append(al.c.year >= year_from)
    if year_to is not None:
        filters.append(al.c.year <= year_to)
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
        filters.append(Track.file_format == format)
    if lyrics == "no":
        filters.append(~_has_lyrics(LYRICS_OF["yes"]))
    elif lyrics is not None:
        filters.append(_has_lyrics(LYRICS_OF[lyrics]))
    if covers is not None:
        filters.append(_covers_filter(covers, us.library_id))

    # A song: its artist and its title without any suffix (each track on its own without one).
    # (Only told apart, never put in order, so compared as bytes: quicker to sort by.)
    song_artist = func.coalesce(Track.artist_key, sql_cast(Track.artist_rating_key, Text), "")
    song_title = func.coalesce(Track.title_core, sql_cast(Track.rating_key, Text))
    song = (song_artist.collate("C"), song_title.collate("C"))
    if versions_of is not None:
        # The song's versions: those grouped with it (the same expressions, worked out for it in
        # SQL), under the same filters as the list, so they're the ones its count counted.
        its = (
            await db.execute(
                select(song_artist, song_title)
                .select_from(Track)
                .join(state, cond)
                .where(*where, Track.rating_key == versions_of)
            )
        ).first()
        if its is None:
            return TrackListPage(items=[], total=0, offset=offset, limit=limit, formats=[])
        filters = [*filters, song_artist == its[0], song_title == its[1]]
        sort, desc, versions = "year", False, "all"
        further = []

    # The artist sorted by: the album's artist (its sort name, "Beatles, The"), so an album's
    # tracks stay together whoever is featured on them; on a compilation of various artists,
    # each track's own artist (as it's written).
    by_artist = case(
        (and_(ar.c.various, Track.original_title.is_not(None)), func.lower(Track.original_title)),
        else_=func.coalesce(ar.c.sort_name, func.lower(Track.original_title)),
    )
    primary: dict[str, Any] = {
        "title": func.lower(func.coalesce(Track.title_sort, Track.title)),
        "artist": by_artist,
        "album": al.c.sort_title,
        "year": al.c.year,
        "length": Track.duration_ms,
        "plays": plays,
        "last_played": last_played,
        "rating": state.user_rating,
        "added": Track.added_at,
        "popularity": Track.popularity,
        "format": Track.file_format,
        "size": Track.file_size,
        "recent": func.coalesce(recent.c.n, 0) if recent is not None else literal(0),
    }
    # What the list is put in order by: the column asked for, those asked for after it, then
    # as an album's tracks are, within each artist.
    order_by = (
        primary[sort].label("first"),
        *(primary[column].label(f"then{n}") for n, (column, _) in enumerate(further)),
        by_artist.label("by_artist"),
        al.c.year.label("year"),
        al.c.title_lower.label("by_album"),
        Track.disc.label("disc"),
        Track.number.label("number"),
        Track.rating_key.label("rk"),
    )
    if versions == "one":
        # Each song once. Which of its versions is the one listed: by its album's kind (an
        # album first, then a compilation of the artist's own, an EP, a single, a compilation
        # of various artists, live last), then the oldest, then the most played; among those
        # the filters let through, with how many there are. (A track with no album counts as
        # on an album.)
        kind = func.coalesce(al.c.kind, "album")
        preference = case(
            (or_(al.c.live, Track.live_title.is_(True)), literal(6)),
            (kind == "album", literal(0)),
            (and_(kind == "compilation", ~func.coalesce(ar.c.various, False)), literal(1)),
            (kind == "ep", literal(2)),
            (kind == "single", literal(3)),
            (kind == "compilation", literal(5)),
            else_=literal(4),
        )
        ranked = (
            listing(
                *order_by,
                func.row_number()
                .over(
                    partition_by=song,
                    order_by=(
                        preference,
                        al.c.year.asc().nulls_last(),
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
        listed_rows = select(ranked).where(ranked.c.n == 1)
    else:
        listed_rows = listing(*order_by, literal(1).label("versions")).where(*filters)
    listed = listed_rows.cte("listed").prefix_with("MATERIALIZED")
    total_of = select(func.count()).select_from(listed)
    every_of = select(func.coalesce(func.sum(listed.c.versions), 0)).select_from(listed)

    def way(column: Any, most_first: bool) -> Any:
        return (column.desc() if most_first else column.asc()).nulls_last()

    found_rows = (
        await db.execute(
            select(
                listed.c.rk,
                listed.c.versions,
                total_of.scalar_subquery(),
                every_of.scalar_subquery(),
            )
            .order_by(
                way(listed.c.first, desc),
                *(way(listed.c[f"then{n}"], most) for n, (_, most) in enumerate(further)),
                listed.c.by_artist,
                listed.c.year.nulls_last(),
                listed.c.by_album,
                listed.c.disc.nulls_last(),
                listed.c.number.nulls_last(),
                listed.c.rk,
            )
            .offset(offset)
            .limit(limit)
        )
    ).all()
    keys = [rk for rk, _, _, _ in found_rows]
    count_of = {rk: n for rk, n, _, _ in found_rows}
    if found_rows:
        total, every = found_rows[0][2], int(found_rows[0][3])
    elif offset:  # (past the end)
        total = await db.scalar(total_of) or 0
        every = int(await db.scalar(every_of) or 0)
    else:  # (nothing at all)
        total = every = 0

    # The page's rows, in the order found.
    by_key = {
        row[0].rating_key: row
        for row in (
            await db.execute(
                select(
                    Track,
                    Album,
                    func.coalesce(Track.original_title, Artist.title),
                    plays,
                    last_played,
                    state.user_rating,
                )
                .select_from(Track)
                .join(state, cond)
                .outerjoin(
                    Album,
                    and_(
                        Album.library_id == Track.library_id,
                        Album.rating_key == Track.album_rating_key,
                    ),
                )
                .outerjoin(
                    Artist,
                    and_(
                        Artist.library_id == Track.library_id,
                        Artist.rating_key == Track.artist_rating_key,
                    ),
                )
                .where(*where, Track.rating_key.in_(keys))
            )
        ).all()
    }
    rows = [by_key[key] for key in keys if key in by_key]

    # How often each was played lately.
    lately = dict((await db.execute(_recent_plays(user.id, us.library_id, keys))).all())

    # Each row's genres: its album's, else its artist's.
    owners = {r[0].album_rating_key for r in rows} | {r[0].artist_rating_key for r in rows}
    owners.discard(None)
    genre_rows = await db.execute(
        select(ItemTag.rating_key, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(
            ItemTag.library_id == us.library_id,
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
            MediaFile.library_id == us.library_id,
            MediaFile.rating_key.in_(keys),
            MediaFile.reader >= LYRICS_READER,
            MediaFile.error.is_(None),
        )
    )
    for file_of, lyric_kind in lyric_rows.all():
        if file_of is not None:
            found[file_of] = best(found.get(file_of), cast("Kind | None", lyric_kind))

    # The covers among them (SecondHandSongs or MusicBrainz, when cover songs are on), with whose
    # song each is.
    # (Whose: the file's tag and the lookups, by the Ingest rules: humpback.take_in.)
    cover_rows = await db.execute(
        select(Track.rating_key, Track.cover_of, SongCover.original_title)
        .outerjoin(
            SongCover,
            and_(
                SongCover.artist_key == Track.artist_key,
                SongCover.title_norm == Track.title_norm,
                SongCover.status == "cover",
            ),
        )
        .where(
            Track.library_id == us.library_id,
            Track.rating_key.in_(keys),
            or_(SongCover.artist_key.is_not(None), Track.cover_of.is_not(None)),
        )
    )
    cover_ofs = {key: TrackCover(artist=by, title=title) for key, by, title in cover_rows.all()}

    formats: list[str] = []
    if offset == 0:
        # The file types among their tracks: each type the server has (few, from an index),
        # kept if a track of theirs is of it (the first one found is enough).
        one = aliased(Track)
        theirs, joined, seen = visible(one, user.id, us)
        types = (
            select(Track.file_format.label("name"))
            .where(Track.library_id == us.library_id, Track.file_format.is_not(None))
            .distinct()
            .subquery()
        )
        of_theirs = (
            select(literal(1))
            .select_from(one)
            .join(theirs, joined)
            .where(*seen, one.file_format == types.c.name)
            .limit(1)
            .lateral()
        )
        formats = list(
            await db.scalars(
                select(types.c.name)
                .select_from(types.join(of_theirs, true()))
                .order_by(types.c.name)
            )
        )

    items = []
    for track, album, artist_name, n, last, user_rating in rows:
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
                recent_plays=int(lately.get(track.rating_key, 0)),
                last_played=last,
                user_rating=user_rating,
                added_at=track.added_at,
                popularity=track.popularity,
                genres=(
                    genres.get(track.album_rating_key or -1)
                    or genres.get(track.artist_rating_key or -1)
                    or []
                )[:GENRES],
                format=track.file_format,
                size=track.file_size,
                lyrics=((found[track.rating_key] or "none") if track.rating_key in found else None),
                versions=count_of.get(track.rating_key, 1),
                cover_of=cover_ofs.get(track.rating_key),
            )
        )
    return TrackListPage(
        items=items, total=total, every=every, offset=offset, limit=limit, formats=formats
    )
