"""Every track in the library as a table (Play's Tracks page): searched, filtered, sorted and
paged, with what each of the page's columns shows.

Like the rest of the library, only what the user can see, in the music libraries they
chose."""

from __future__ import annotations

import dataclasses
import datetime as dt
import random
import re
from collections.abc import Sequence
from typing import Annotated, Any, Literal, cast, get_args

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import (
    ColumnElement,
    Float,
    Integer,
    Text,
    and_,
    case,
    exists,
    func,
    literal,
    or_,
    select,
    true,
    union,
)
from sqlalchemy import cast as sql_cast
from sqlalchemy.orm import aliased

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.auth import load_preferences
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.albums import index_entries
from humpback.api.routes.library.parts import credited
from humpback.api.schemas import (
    AlbumIndexEntry,
    TrackCover,
    TrackGroup,
    TrackGroups,
    TrackListPage,
    TrackRow,
    TracksIn,
    TrackSort,
    TrackValue,
    TrackValues,
)
from humpback.artist_countries import countries_of
from humpback.artist_flags import flags_of
from humpback.db.fold import letters_first, sort_key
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
    TrackAnalysis,
)
from humpback.library.queries import (
    VARIOUS,
    artist_sort_key,
    like_pattern,
    plays_of,
    visible,
)
from humpback.tags.lyrics_kinds import Kind, best
from humpback.tags.read import LYRICS_READER

router = APIRouter(prefix="/api/libraries/{library_id}", tags=["library"])

# A further sort (`then`): a column, ":desc" for most first.
THEN = rf"^({'|'.join(get_args(TrackSort))})(:desc)?$"

# The sorts by a name (A to Z, as the letter index files them).
NAME_SORTS = ("title", "artist", "album_artist", "album")

# "Lately", for the plays a track has had lately (the `recent` sort, On repeat): this many days.
RECENT_DAYS = 30

# How many genres a row shows.
GENRES = 3

# What Humpback's own analysis must be sure of for a row to show a key, a tempo or a style it
# sounds like (as the track's own page shows them: the frontend's TrackSound), and how many of
# its likeliest styles a row shows.
KEY_SURE = 0.5
TEMPO_SURE = 0.2
STYLE_SURE = 0.15
STYLES = 3

# A column's filter (`cf`), as Excel has them: "column:only:value" (only those with that value;
# several: any of them) or "column:not:value" (leave those out). An empty value is a row
# without one. The tempo goes by a range instead: "tempo:from:90", "tempo:to:120".
ValueColumn = Literal["artist", "album_artist", "year", "genre", "format", "key", "sounds"]
VALUE_COLUMNS: tuple[str, ...] = get_args(ValueColumn)
CF = re.compile(
    rf"^(?:({'|'.join(VALUE_COLUMNS)}):(only|not):(.*)|tempo:(from|to):(\d{{1,3}}))$", re.S
)
# The most values a column's list gives (the rest are found by searching it).
MOST_VALUES = 1000
# What a row without a value is called in a column's list.
NONE_LABEL = {
    "artist": "No artist",
    "album_artist": "No album artist",
    "year": "No year",
    "genre": "No genre",
    "format": "No file type",
    "key": "Not known",
    "sounds": "Not known",
}
# The keys in order round the octave, majors before minors (for a column's list).
PITCHES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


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
        select(track.item_key, func.sum(heard.c.n).label("n"))
        .select_from(heard)
        .join(track, and_(track.library_id == library_id, track.title_norm == heard.c.track_key))
        .outerjoin(
            artist,
            and_(artist.library_id == track.library_id, artist.item_key == track.artist_item_key),
        )
        .where(or_(heard.c.artist_key == track.artist_key, heard.c.artist_key == artist.name_key))
        .group_by(track.item_key)
    )
    return found if keys is None else found.where(track.item_key.in_(keys))


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except TypeError, ValueError:
        return None


def _sound_row(measures: dict[str, Any], styles: list[Any]) -> dict[str, Any]:
    """A row's key, tempo and the styles it sounds like (their own names), as sure as
    `_key_of`, `_tempo_of` and `_style_at` ask."""
    out: dict[str, Any] = {}
    if (
        isinstance(measures.get("key"), str)
        and (_number(measures.get("key_strength")) or 0) >= KEY_SURE
    ):
        out["key"] = f"{measures['key']} {measures.get('mode') or ''}".strip()
    bpm = _number(measures.get("tempo_bpm"))
    if bpm is not None and (_number(measures.get("tempo_strength")) or 0) >= TEMPO_SURE:
        out["tempo"] = round(bpm)
    out["sounds_like"] = [
        str(style[0]).split("---")[-1]
        for style in styles[:STYLES]
        if isinstance(style, list) and len(style) >= 2 and (_number(style[1]) or 0) >= STYLE_SURE
    ]
    return out


def _has_lyrics(kinds: tuple[str, ...]) -> ColumnElement[bool]:
    """Its files (read for lyrics) have lyrics of one of these kinds."""
    return exists().where(
        MediaFile.library_id == Track.library_id,
        MediaFile.item_key == Track.item_key,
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


@dataclasses.dataclass(frozen=True)
class Asked:
    """What the list is narrowed to (the query's filters)."""

    q: str | None
    tag: list[int]
    year_from: int | None
    year_to: int | None
    rating: int | None
    played: str | None
    added_days: int | None
    format: str | None
    lyrics: str | None
    covers: str | None
    cf: list[str]
    # (Kept last, with defaults: older callers name the fields above in order.)
    stars: list[int] = dataclasses.field(default_factory=list)
    not_played_days: int | None = None
    artist_key: int | None = None


def _asked(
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
    cf: Annotated[
        list[str],
        Query(
            max_length=200,
            description='Column filters, as in a spreadsheet: "column:only:value" (only rows '
            'with that value; several for one column: any of them) or "column:not:value" '
            "(leave those out), for the artist, album_artist, year, genre (a tag's id), format, "
            'key ("C major") and sounds (a style, "Rock---Doom Metal") columns; an empty value '
            'is a row without one. The tempo by a range: "tempo:from:90", "tempo:to:120".',
        ),
    ] = [],  # noqa: B006 (FastAPI copies it)
    stars: Annotated[
        list[int],
        Query(
            max_length=6,
            description="Rated any of these: 1 to 5 stars, each with the half star below it "
            "(4: 3½ and 4); 0: not rated.",
        ),
    ] = [],  # noqa: B006 (FastAPI copies it)
    not_played_days: int | None = Query(
        default=None,
        ge=1,
        le=36500,
        description="Not played in this many days: never played, or last played before then.",
    ),
    artist_key: int | None = Query(
        default=None, description="Only this artist's tracks (the album's artist, as grouped)."
    ),
) -> Asked:
    _check_cf(cf)
    _check_stars(stars)
    return Asked(
        q,
        tag,
        year_from,
        year_to,
        rating,
        played,
        added_days,
        format,
        lyrics,
        covers,
        cf,
        stars,
        not_played_days,
        artist_key,
    )


def _check_stars(stars: list[int]) -> None:
    if any(not 0 <= n <= 5 for n in stars):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Stars go from 0 to 5")


def _check_cf(cf: list[str]) -> None:
    for one in cf:
        if not CF.match(one):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Can't filter by {one!r}")


AskedDep = Annotated[Asked, Depends(_asked)]


@dataclasses.dataclass
class _Scope:
    """The tracks a person can see, with what's joined to them (each album and artist, worked
    out once; the analysis, when it's needed), and the filters asked for."""

    conn: Any
    state: Any
    cond: Any
    where: list[Any]
    al: Any
    ar: Any
    ta: Any
    artist: Any
    filters: list[Any]

    def listing(self, *columns: Any) -> Any:
        found = (
            select(*columns)
            .select_from(Track)
            .join(self.state, self.cond)
            .outerjoin(self.al, self.al.c.item_key == Track.album_item_key)
            .outerjoin(self.ar, self.ar.c.item_key == Track.artist_item_key)
        )
        if self.ta is not None:
            found = found.outerjoin(
                self.ta,
                and_(self.ta.library_id == Track.library_id, self.ta.item_key == Track.item_key),
            )
        return found


def _key_of(ta: Any) -> Any:
    """Its key ("C major"), when the analysis is sure of it."""
    m = ta.measures
    return case(
        (
            m["key_strength"].astext.cast(Float) >= KEY_SURE,
            func.nullif(func.concat_ws(" ", m["key"].astext, m["mode"].astext), ""),
        )
    )


def _tempo_of(ta: Any) -> Any:
    """Its tempo (beats a minute, whole), when the analysis is sure of it."""
    m = ta.measures
    return case(
        (
            m["tempo_strength"].astext.cast(Float) >= TEMPO_SURE,
            func.round(m["tempo_bpm"].astext.cast(Float)).cast(Integer),
        )
    )


def _style_at(ta: Any, n: int) -> Any:
    """Its nth likeliest style ("Rock---Doom Metal"), if the analysis is sure enough of it.
    (Kept likeliest first.)"""
    return case((ta.styles[(n, 1)].astext.cast(Float) >= STYLE_SURE, ta.styles[(n, 0)].astext))


def _genre_owner(library_id: int) -> Any:
    """Whose genres a row shows: its album's, else (an album without any) its artist's."""
    # (Its own name: inside a check on the tags, it mustn't be taken for that one's.)
    its = aliased(ItemTag)
    album_has = exists().where(
        its.library_id == library_id,
        its.item_key == Track.album_item_key,
        its.tag_id.in_(select(Tag.id).where(Tag.kind == "genre")),
    )
    return case((album_has, Track.album_item_key), else_=Track.artist_item_key)


def _sound_needed(asked: Asked, *columns: str) -> bool:
    """Whether the analysis is needed: to filter by it, or to sort by it."""
    return any(c in ("key", "tempo", "sounds") for c in columns) or any(
        one.split(":", 1)[0] in ("key", "tempo", "sounds") for one in asked.cf
    )


async def _scope(
    db: Any, user: Any, library_id: int, asked: Asked, *, sound: bool, skip: str | None = None
) -> _Scope:
    """What `asked` lets through, of the tracks the person can see. `sound`: with the analysis
    joined; `skip`: leave out this column's own filter (its list of values is shown with
    every other filter, as in a spreadsheet)."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Track, user.id, conn, mine=True)
    plays = plays_of(state)

    # Which tracks, in which order, is worked out from as little as it takes, for every track
    # the filters let through; the page's rows are then read in full (below). What comes from
    # a track's album or artist is worked out once for each of those (the two lists here),
    # not once for each of its tracks.
    album_kind = func.lower(Album.release_type)
    al = (
        select(
            Album.item_key,
            Album.year,
            Album.title,
            func.lower(Album.title).label("title_lower"),
            Album.title_key.label("sort_title"),
            album_kind.label("kind"),
            # A live album: one Plex calls live, or one called "… Live …" or after a date,
            # as bootlegs are.
            or_(
                album_kind == "live",
                Album.title.op("~*", is_comparison=True)(r"(\mlive\M|^\d{4}-\d{2}-\d{2})"),
            ).label("live"),
        )
        .where(Album.library_id == conn.library_id)
        .cte("al")
        .prefix_with("MATERIALIZED")
    )
    ar = (
        select(
            Artist.item_key,
            Artist.title,
            artist_sort_key(load_preferences(user).ignore_articles).label("sort_name"),
            func.lower(func.btrim(Artist.title)).in_(sorted(VARIOUS)).label("various"),
        )
        .where(Artist.library_id == conn.library_id)
        .cte("ar")
        .prefix_with("MATERIALIZED")
    )
    artist = func.coalesce(Track.original_title, ar.c.title)
    ta = aliased(TrackAnalysis) if sound else None

    filters: list[Any] = list(where)
    if asked.q:
        like = like_pattern(asked.q)
        filters.append(
            or_(
                Track.title.ilike(like, escape="\\"),
                artist.ilike(like, escape="\\"),
                al.c.title.ilike(like, escape="\\"),
            )
        )
    for tag_id in asked.tag:
        tagged = select(ItemTag.item_key).where(
            ItemTag.library_id == conn.library_id, ItemTag.tag_id == tag_id
        )
        filters.append(
            or_(
                Track.item_key.in_(tagged),
                Track.album_item_key.in_(tagged),
                Track.artist_item_key.in_(tagged),
            )
        )
    if asked.year_from is not None:
        filters.append(al.c.year >= asked.year_from)
    if asked.year_to is not None:
        filters.append(al.c.year <= asked.year_to)
    if asked.rating == 0:
        filters.append(or_(state.user_rating.is_(None), state.user_rating == 0))
    elif asked.rating is not None:
        filters.append(state.user_rating >= asked.rating * 2)
    if asked.stars:
        # (Ratings are kept in half stars, 1 to 10: n stars is 2n, the half star below 2n - 1.)
        filters.append(
            or_(
                *(
                    or_(state.user_rating.is_(None), state.user_rating == 0)
                    if n == 0
                    else state.user_rating.between(2 * n - 1, 2 * n)
                    for n in sorted(set(asked.stars))
                )
            )
        )
    if asked.played == "yes":
        filters.append(plays > 0)
    elif asked.played == "no":
        filters.append(plays == 0)
    if asked.not_played_days is not None:
        last = func.greatest(state.last_viewed_at, state.last_listened_at)
        since = dt.datetime.now(dt.UTC) - dt.timedelta(days=asked.not_played_days)
        filters.append(or_(plays == 0, last.is_(None), last < since))
    if asked.artist_key is not None:
        filters.append(Track.artist_item_key == asked.artist_key)
    if asked.added_days is not None:
        filters.append(
            Track.added_at >= dt.datetime.now(dt.UTC) - dt.timedelta(days=asked.added_days)
        )
    if asked.format:
        filters.append(Track.file_format == asked.format)
    if asked.lyrics == "no":
        filters.append(~_has_lyrics(LYRICS_OF["yes"]))
    elif asked.lyrics is not None:
        filters.append(_has_lyrics(LYRICS_OF[asked.lyrics]))
    if asked.covers is not None:
        filters.append(_covers_filter(asked.covers, conn.library_id))
    scope = _Scope(conn, state, cond, where, al, ar, ta, artist, filters)
    filters.extend(_column_filters(scope, asked.cf, skip))
    return scope


def _column_filters(scope: _Scope, cf: list[str], skip: str | None) -> list[Any]:
    """The columns' own filters (`cf`), but `skip`'s."""
    only: dict[str, list[str]] = {}
    out: dict[str, list[str]] = {}
    tempo: dict[str, int] = {}
    for one in cf:
        found = CF.match(one)
        if not found:
            continue
        column, how, value, way, bpm = found.groups()
        if (column or "tempo") == skip:
            continue
        if bpm is not None:
            tempo[way] = int(bpm)
        else:
            (only if how == "only" else out).setdefault(column, []).append(value)
    library_id = scope.conn.library_id
    owner = _genre_owner(library_id)

    def has(column: str, values: list[str]) -> Any:
        """Rows with one of `values` (not the empty one) in `column`."""
        if column == "artist":
            return scope.artist.in_(values)
        if column == "album_artist":
            return scope.ar.c.title.in_(values)
        if column == "year":
            return scope.al.c.year.in_([int(v) for v in values if v.isdigit()])
        if column == "format":
            return Track.file_format.in_(values)
        if column == "genre":
            return exists().where(
                ItemTag.library_id == library_id,
                ItemTag.item_key == owner,
                ItemTag.tag_id.in_([int(v) for v in values if v.isdigit()]),
            )
        if column == "key":
            return _key_of(scope.ta).in_(values)
        # (A style that isn't there isn't one of them: false, not unknown, so "not" keeps it.)
        styles = (_style_at(scope.ta, n) for n in range(STYLES))
        return or_(*(and_(style.is_not(None), style.in_(values)) for style in styles))

    def blank(column: str) -> Any:
        """Rows without a value in `column`."""
        if column == "artist":
            return scope.artist.is_(None)
        if column == "album_artist":
            return scope.ar.c.title.is_(None)
        if column == "year":
            return scope.al.c.year.is_(None)
        if column == "format":
            return Track.file_format.is_(None)
        if column == "genre":
            return ~exists().where(
                ItemTag.library_id == library_id,
                ItemTag.item_key == owner,
                ItemTag.tag_id.in_(select(Tag.id).where(Tag.kind == "genre")),
            )
        if column == "key":
            return _key_of(scope.ta).is_(None)
        return _style_at(scope.ta, 0).is_(None)

    filters: list[Any] = []
    for column, values in only.items():
        some = [v for v in values if v]
        either = [has(column, some)] if some else []
        if "" in values:
            either.append(blank(column))
        filters.append(or_(*either))
    for column, values in out.items():
        some = [v for v in values if v]
        if some:
            # (A row without a value isn't one of them: it stays, unless that's left out too.)
            filters.append(or_(blank(column), ~has(column, some)))
        if "" in values:
            filters.append(~blank(column))
    if tempo and scope.ta is not None:
        bpm = _tempo_of(scope.ta)
        if "from" in tempo:
            filters.append(bpm >= tempo["from"])
        if "to" in tempo:
            filters.append(bpm <= tempo["to"])
    return filters


@dataclasses.dataclass
class _Listed:
    """The tracks a list asks for, each song once or every version: `listed` (a CTE, with
    their sort columns: `first` is the one asked for), in `order`."""

    scope: _Scope
    listed: Any
    order: list[Any]
    plays: Any
    last_played: Any


async def _listing(
    db: Any,
    user: Any,
    library_id: int,
    asked: Asked,
    versions: str,
    versions_of: int | None,
    sort: str,
    desc: bool,
    then: list[str],
) -> _Listed | None:
    """The tracks a list asks for and their order, for the list and its index alike (so the
    index's positions are the list's). None when `versions_of` isn't a track there."""
    further: list[tuple[str, bool]] = []
    for asked_sort in then:
        if not re.match(THEN, asked_sort):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"Can't sort by {asked_sort!r}"
            )
        column, _, how = asked_sort.partition(":")
        further.append((column, how == "desc"))
    scope = await _scope(
        db,
        user,
        library_id,
        asked,
        sound=_sound_needed(asked, sort, *(column for column, _ in further)),
    )
    conn, state, cond, where = scope.conn, scope.state, scope.cond, scope.where
    al, ar, ta, filters = scope.al, scope.ar, scope.ta, scope.filters
    plays = plays_of(state)
    last_played = func.greatest(state.last_viewed_at, state.last_listened_at)

    # (Only worked out for the whole library when that's what it's sorted by.)
    recent = (
        _recent_plays(user.id, conn.library_id).cte("recent").prefix_with("MATERIALIZED")
        if sort == "recent" or any(column == "recent" for column, _ in further)
        else None
    )

    def listing(*columns: Any) -> Any:
        found = scope.listing(*columns)
        if recent is not None:
            found = found.outerjoin(recent, recent.c.item_key == Track.item_key)
        return found

    # A song: its artist and its title without any suffix (each track on its own without one).
    # (Only told apart, never put in order, so compared as bytes: quicker to sort by.)
    song_artist = func.coalesce(Track.artist_key, sql_cast(Track.artist_item_key, Text), "")
    song_title = func.coalesce(Track.title_core, sql_cast(Track.item_key, Text))
    song = (song_artist.collate("C"), song_title.collate("C"))
    if versions_of is not None:
        # The song's versions: those grouped with it (the same expressions, worked out for it in
        # SQL), under the same filters as the list, so they're the ones its count counted.
        its = (
            await db.execute(
                select(song_artist, song_title)
                .select_from(Track)
                .join(state, cond)
                .where(*where, Track.item_key == versions_of)
            )
        ).first()
        if its is None:
            return None
        filters = [*filters, song_artist == its[0], song_title == its[1]]
        sort, desc, versions = "year", False, "all"
        further = []

    # The artist sorted by: the album's artist (its sort name, "Beatles, The"), so an album's
    # tracks stay together whoever is featured on them; on a compilation of various artists,
    # each track's own artist (as it's written).
    by_artist = case(
        (and_(ar.c.various, Track.original_title.is_not(None)), sort_key(Track.original_title)),
        else_=func.coalesce(ar.c.sort_name, sort_key(Track.original_title)),
    )
    primary: dict[str, Any] = {
        "title": Track.title_key,
        "artist": by_artist,
        "album_artist": ar.c.sort_name,
        "album": al.c.sort_title,
        "year": al.c.year,
        "length": Track.duration_ms,
        "plays": plays,
        "last_played": last_played,
        "rating": state.user_rating,
        "added": Track.added_at,
        "popularity": Track.score,
        "format": Track.file_format,
        "size": Track.file_size,
        "recent": func.coalesce(recent.c.n, 0) if recent is not None else literal(0),
    }
    if ta is not None:
        primary["key"] = _key_of(ta)
        primary["tempo"] = _tempo_of(ta)
        # (By the likeliest style's own name: "Doom Metal" of "Rock---Doom Metal".)
        primary["sounds"] = func.lower(func.split_part(_style_at(ta, 0), "---", 2))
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
        Track.item_key.label("rk"),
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
                        Track.item_key,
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

    def way(column: Any, most_first: bool) -> Any:
        return (column.desc() if most_first else column.asc()).nulls_last()

    def by(column: Any, name: str, most_first: bool) -> list[Any]:
        # A name (folded): those starting with a number or a symbol after Z.
        named = [way(letters_first(column), most_first)] if name in NAME_SORTS else []
        return [*named, way(column, most_first)]

    order = [
        *by(listed.c.first, sort, desc),
        *(
            part
            for n, (column, most) in enumerate(further)
            for part in by(listed.c[f"then{n}"], column, most)
        ),
        letters_first(listed.c.by_artist),
        listed.c.by_artist,
        listed.c.year.nulls_last(),
        listed.c.by_album,
        listed.c.disc.nulls_last(),
        listed.c.number.nulls_last(),
        listed.c.rk,
    ]
    return _Listed(scope, listed, order, plays, last_played)


@router.get("/library/tracks", response_model=TrackListPage)
async def list_tracks(
    library_id: int,
    db: DbDep,
    user: UserDep,
    asked: AskedDep,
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
    played or not, added lately, file type, and lyrics, and by the columns' own filters
    (`cf`); sorted by any column. By default each song is listed once, as its oldest release,
    with how many versions there are of it (`versions_of` lists them)."""
    made = await _listing(db, user, library_id, asked, versions, versions_of, sort, desc, then)
    if made is None:
        return TrackListPage(items=[], total=0, offset=offset, limit=limit, formats=[])
    scope, listed, plays, last_played = made.scope, made.listed, made.plays, made.last_played
    conn, state, cond, where = scope.conn, scope.state, scope.cond, scope.where
    total_of = select(func.count()).select_from(listed)
    every_of = select(func.coalesce(func.sum(listed.c.versions), 0)).select_from(listed)
    found_rows = (
        await db.execute(
            select(
                listed.c.rk,
                listed.c.versions,
                total_of.scalar_subquery(),
                every_of.scalar_subquery(),
            )
            .order_by(*made.order)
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
        row[0].item_key: row
        for row in (
            await db.execute(
                select(
                    Track,
                    Album,
                    func.coalesce(Track.original_title, Artist.title),
                    Artist.title,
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
                        Album.item_key == Track.album_item_key,
                    ),
                )
                .outerjoin(
                    Artist,
                    and_(
                        Artist.library_id == Track.library_id,
                        Artist.item_key == Track.artist_item_key,
                    ),
                )
                .where(*where, Track.item_key.in_(keys))
            )
        ).all()
    }
    rows = [by_key[key] for key in keys if key in by_key]

    # How often each was played lately.
    lately = dict((await db.execute(_recent_plays(user.id, conn.library_id, keys))).all())

    # Each row's genres: its album's, else its artist's.
    owners = {r[0].album_item_key for r in rows} | {r[0].artist_item_key for r in rows}
    owners.discard(None)
    genre_rows = await db.execute(
        select(ItemTag.item_key, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(
            ItemTag.library_id == conn.library_id,
            ItemTag.item_key.in_(owners),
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
        select(MediaFile.item_key, MediaFile.lyrics).where(
            MediaFile.library_id == conn.library_id,
            MediaFile.item_key.in_(keys),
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
        select(Track.item_key, Track.cover_of, SongCover.original_title)
        .outerjoin(
            SongCover,
            and_(
                SongCover.artist_key == Track.artist_key,
                SongCover.title_norm == Track.title_norm,
                SongCover.status == "cover",
            ),
        )
        .where(
            Track.library_id == conn.library_id,
            Track.item_key.in_(keys),
            or_(SongCover.artist_key.is_not(None), Track.cover_of.is_not(None)),
        )
    )
    cover_ofs = {key: TrackCover(artist=by, title=title) for key, by, title in cover_rows.all()}

    # What they sound like, from Humpback's own analysis.
    sounds = {
        key: _sound_row(measures or {}, styles or [])
        for key, measures, styles in (
            await db.execute(
                select(TrackAnalysis.item_key, TrackAnalysis.measures, TrackAnalysis.styles).where(
                    TrackAnalysis.library_id == conn.library_id, TrackAnalysis.item_key.in_(keys)
                )
            )
        ).all()
    }

    # Where their artists are from.
    artist_keys = {r[0].artist_item_key for r in rows if r[0].artist_item_key}
    countries = await countries_of(db, conn.library_id, artist_keys)
    flags = await flags_of(db, conn.library_id, artist_keys)

    formats: list[str] = []
    if offset == 0:
        # The file types among their tracks: each type the server has (few, from an index),
        # kept if a track of theirs is of it (the first one found is enough).
        one = aliased(Track)
        theirs, joined, seen = visible(one, user.id, conn)
        types = (
            select(Track.file_format.label("name"))
            .where(Track.library_id == conn.library_id, Track.file_format.is_not(None))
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

    # Who each is by, name by name.
    by = await credited(db, user.id, conn, {(r[2], r[0].artist_item_key) for r in rows})

    items = []
    for track, album, artist_name, album_artist, n, last, user_rating in rows:
        items.append(
            TrackRow(
                item_key=track.item_key,
                title=track.title,
                artist=artist_name,
                artist_parts=by.get((artist_name, track.artist_item_key), []),
                album_artist=album_artist,
                artist_item_key=track.artist_item_key,
                album_title=album.title if album else None,
                album_item_key=track.album_item_key,
                album_thumb=album.thumb if album else None,
                year=album.year if album else None,
                disc=track.disc,
                number=track.number,
                duration_ms=track.duration_ms,
                plays=n,
                recent_plays=int(lately.get(track.item_key, 0)),
                last_played=last,
                user_rating=user_rating,
                added_at=track.added_at,
                popularity=track.listeners,
                popularity_score=track.score,
                listenbrainz_listeners=track.listenbrainz,
                genres=(
                    genres.get(track.album_item_key or -1)
                    or genres.get(track.artist_item_key or -1)
                    or []
                )[:GENRES],
                format=track.file_format,
                size=track.file_size,
                lyrics=((found[track.item_key] or "none") if track.item_key in found else None),
                versions=count_of.get(track.item_key, 1),
                cover_of=cover_ofs.get(track.item_key),
                country=countries.get(track.artist_item_key or -1),
                flag=flags.get(track.artist_item_key or -1),
                **sounds.get(track.item_key, {}),
            )
        )
    return TrackListPage(
        items=items, total=total, every=every, offset=offset, limit=limit, formats=formats
    )


# The most tracks a queue from Tracks has; from a little before the one played first.
QUEUE_MOST = 10_000
QUEUE_BEFORE = 100


async def play_keys(
    db: Any, user: Any, library_id: int, wanted: TracksIn, *, start: int | None, shuffle: bool
) -> list[int]:
    """The tracks a Tracks list plays, in its order: all it lets through, at most QUEUE_MOST.
    In order, those from a little before `start`; shuffled, a random QUEUE_MOST of them all
    (`start` among them)."""
    _check_cf(wanted.cf)
    _check_stars(wanted.stars)
    asked = Asked(
        wanted.q,
        wanted.tag,
        wanted.year_from,
        wanted.year_to,
        wanted.rating,
        wanted.played,
        wanted.added_days,
        wanted.format,
        wanted.lyrics,
        wanted.covers,
        wanted.cf,
        wanted.stars,
        wanted.not_played_days,
        wanted.artist_key,
    )
    made = await _listing(
        db, user, library_id, asked, wanted.versions, None, wanted.sort, wanted.desc, wanted.then
    )
    if made is None:
        return []
    keys = list(await db.scalars(select(made.listed.c.rk).order_by(*made.order)))
    if len(keys) <= QUEUE_MOST:
        return keys
    at = keys.index(start) if start in keys else None
    if shuffle:
        picked = set(random.sample(range(len(keys)), QUEUE_MOST))
        if at is not None and at not in picked:
            picked.discard(next(iter(picked)))
            picked.add(at)
        return [keys[i] for i in sorted(picked)]
    first = min(max(0, (at or 0) - QUEUE_BEFORE), len(keys) - QUEUE_MOST)
    return keys[first : first + QUEUE_MOST]


@router.get("/library/tracks/index", response_model=list[AlbumIndexEntry])
async def track_index(
    library_id: int,
    db: DbDep,
    user: UserDep,
    asked: AskedDep,
    versions: Literal["one", "all"] = "one",
    sort: TrackSort = "artist",
    desc: bool = False,
    then: Annotated[list[str], Query(max_length=2)] = [],  # noqa: B006 (FastAPI copies it)
) -> list[AlbumIndexEntry]:
    """Where each letter (by title, artist, album artist or album) or decade (by year) starts
    in Tracks, for the same search, filters and sort: its position in the list, and how many
    tracks are under it; a letter with many, the narrower jumps under it. Nothing for the
    other sorts."""
    if sort not in (*NAME_SORTS, "year"):
        return []
    made = await _listing(db, user, library_id, asked, versions, None, sort, desc, then)
    if made is None:
        return []
    firsts = await db.scalars(select(made.listed.c.first).order_by(*made.order))
    return index_entries(list(firsts), letters=sort != "year")


@router.get("/library/tracks/groups", response_model=TrackGroups)
async def track_groups(
    library_id: int,
    db: DbDep,
    user: UserDep,
    asked: AskedDep,
    by: Literal["artist", "year"],
    versions: Literal["one", "all"] = "one",
) -> TrackGroups:
    """The Tracks list grouped, for the same search and filters: by artist (the album's
    artist, as the Artists page has them, A to Z by their sort names; `artist_key` lists one's
    tracks), or by year (its album's, oldest first; `year_from` and `year_to` list one's).
    Each with how many of the tracks are in it, counted as the list counts them (`versions`);
    the tracks without one last."""
    made = await _listing(db, user, library_id, asked, versions, None, "artist", False, [])
    if made is None:
        return TrackGroups(groups=[], total=0)
    lib = made.scope.conn.library_id
    listed = made.listed
    n = func.count().label("n")
    if by == "year":
        rows = (
            await db.execute(
                select(listed.c.year, n)
                .select_from(listed)
                .group_by(listed.c.year)
                .order_by(listed.c.year.nulls_last())
            )
        ).all()
        groups = [
            TrackGroup(key=year, name=str(year) if year is not None else "", count=count)
            for year, count in rows
        ]
    else:
        ar = made.scope.ar
        one = aliased(Track)
        named = (
            select(one.artist_item_key.label("key"), n)
            .select_from(listed)
            .join(one, and_(one.library_id == lib, one.item_key == listed.c.rk))
            .group_by(one.artist_item_key)
            .subquery()
        )
        rows = (
            await db.execute(
                select(named.c.key, ar.c.title, Artist.thumb, named.c.n)
                .select_from(named)
                .outerjoin(ar, ar.c.item_key == named.c.key)
                .outerjoin(Artist, and_(Artist.library_id == lib, Artist.item_key == named.c.key))
                .order_by(
                    letters_first(ar.c.sort_name).nulls_last(),
                    ar.c.sort_name.nulls_last(),
                    ar.c.title,
                    named.c.key,
                )
            )
        ).all()
        groups = [
            TrackGroup(key=key, name=title or "", thumb=thumb, count=count)
            for key, title, thumb, count in rows
        ]
    return TrackGroups(groups=groups, total=sum(g.count for g in groups))


@router.get("/library/tracks/values", response_model=TrackValues)
async def track_values(
    library_id: int,
    db: DbDep,
    user: UserDep,
    asked: AskedDep,
    column: ValueColumn,
    find: str | None = Query(default=None, max_length=100, description="Only values with this."),
) -> TrackValues:
    """The values in one of the Tracks page's columns, for its filter: those of the tracks
    every other filter lets through (as a spreadsheet lists them), and first, when there are
    rows without one, the empty value. At most MOST_VALUES of them."""
    scope = await _scope(
        db, user, library_id, asked, sound=column in ("key", "sounds"), skip=column
    )
    lib = scope.conn.library_id
    like = like_pattern(find) if find else None
    values: list[TrackValue] = []
    if column == "genre":
        owners = (
            scope.listing(_genre_owner(lib).label("o")).where(*scope.filters).distinct().subquery()
        )
        tags = (
            select(Tag.id, Tag.name)
            .join(ItemTag, ItemTag.tag_id == Tag.id)
            .where(
                Tag.kind == "genre",
                ItemTag.library_id == lib,
                ItemTag.item_key.in_(select(owners.c.o)),
            )
            .group_by(Tag.id, Tag.name)
            .order_by(func.lower(Tag.name))
            .limit(MOST_VALUES + 1)
        )
        if like:
            tags = tags.where(Tag.name.ilike(like, escape="\\"))
        values = [
            TrackValue(value=str(i), label=name) for i, name in (await db.execute(tags)).all()
        ]
    else:
        exprs = {
            "artist": [scope.artist],
            "album_artist": [scope.ar.c.title],
            "year": [scope.al.c.year],
            "format": [Track.file_format],
            "key": [_key_of(scope.ta)] if scope.ta is not None else [],
            "sounds": [_style_at(scope.ta, n) for n in range(STYLES)]
            if scope.ta is not None
            else [],
        }[column]
        parts: list[Any] = [
            scope.listing(e.label("v")).where(*scope.filters, e.is_not(None)) for e in exprs
        ]
        unite: Any = union  # (its generic types stump mypy)
        found = (unite(*parts) if len(parts) > 1 else parts[0].distinct()).subquery()
        shown = func.split_part(found.c.v, "---", 2) if column == "sounds" else found.c.v
        listed = select(found.c.v)
        if like:
            listed = listed.where(sql_cast(shown, Text).ilike(like, escape="\\"))
        listed = listed.order_by(
            found.c.v if column == "year" else func.lower(sql_cast(shown, Text))
        )
        raw = list(await db.scalars(listed.limit(MOST_VALUES + 1)))
        if column == "key":
            raw.sort(key=_key_order)
        names = [str(v).split("---")[-1] for v in raw]
        for v, name in zip(raw, names, strict=True):
            label = {"format": str(v).upper(), "sounds": name}.get(column, str(v))
            if column == "sounds" and names.count(name) > 1:
                label = f"{name} ({str(v).split('---')[0]})"
            values.append(TrackValue(value=str(v), label=label))
    more = len(values) > MOST_VALUES
    values = values[:MOST_VALUES]
    # Rows without one (unless the search is for something).
    if not find:
        without = _column_filters(scope, [f"{column}:only:"], None)
        if await db.scalar(
            select(scope.listing(literal(1)).where(*scope.filters, *without).exists())
        ):
            values.insert(0, TrackValue(value="", label=NONE_LABEL[column]))
    return TrackValues(values=values, more=more)


def _key_order(key: str) -> tuple[int, int, str]:
    """A key's place round the octave, majors first."""
    note, _, mode = key.partition(" ")
    return (
        PITCHES.index(note) if note in PITCHES else len(PITCHES),
        0 if mode == "major" else 1,
        key,
    )
