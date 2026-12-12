"""What the library's pages are put together from: an item's tags, an album's video, its
tracks as the API gives them, which have lyrics, covers and their originals, listens."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal, cast
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Query, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.api.deps import DbDep
from humpback.api.schemas import (
    AboutTextOut,
    AlbumLyricsOut,
    AlbumSummary,
    CoverOf,
    ItemListensOut,
    SongListens,
    TagOut,
    TrackOut,
    YearListens,
)
from humpback.cover_songs import settled
from humpback.db.models import (
    AboutText,
    Album,
    Artist,
    FolderVideo,
    ItemTag,
    LibraryConnection,
    MediaFile,
    SongCover,
    Tag,
    Track,
    User,
)
from humpback.gigs.seen_live import seen_live, times_seen
from humpback.history import stats
from humpback.library.queries import plays_of, visible
from humpback.sync.parse import core_title, normalise_artist
from humpback.tags.lyrics_kinds import Kind, best
from humpback.tags.read import LYRICS_READER

RELEASE_KINDS = ("format", "subformat")


async def _tags_for(db: DbDep, library_id: int, rating_key: int) -> list[TagOut]:
    """Genres, moods, styles and countries (release formats are shown as a type instead)."""
    rows = await db.execute(
        select(Tag.id, Tag.kind, Tag.name)
        .join(ItemTag, ItemTag.tag_id == Tag.id)
        .where(
            ItemTag.library_id == library_id,
            ItemTag.rating_key == rating_key,
            Tag.kind.not_in(RELEASE_KINDS),
        )
        .order_by(Tag.kind, Tag.name)
    )
    return [TagOut(id=i, kind=k, name=n) for i, k, n in rows.all()]


VIDEO_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}


async def album_videos(db: DbDep, library_id: int, album_keys: list[int]) -> dict[int, FolderVideo]:
    """Each album's video cover (copied by the scan): one in the folder its songs are in, else
    in the folder above (an album split into CD1, CD2...)."""
    if not album_keys:
        return {}
    videos: dict[str, FolderVideo] = {}
    for video in await db.scalars(
        select(FolderVideo).where(
            FolderVideo.library_id == library_id, FolderVideo.stored.is_not(None)
        )
    ):
        videos.setdefault(str(PurePosixPath(video.path).parent), video)
    if not videos:
        return {}
    rows = await db.execute(
        select(Track.album_rating_key, MediaFile.path)
        .join(
            Track,
            and_(
                Track.library_id == MediaFile.library_id, Track.rating_key == MediaFile.rating_key
            ),
        )
        .where(MediaFile.library_id == library_id, Track.album_rating_key.in_(album_keys))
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


async def play_ranks(
    db: DbDep, user_id: int, us: LibraryConnection, keys: list[int]
) -> dict[int, float]:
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


async def _albums(
    db: DbDep, user_id: int, us: LibraryConnection, *filters: Any
) -> list[AlbumSummary]:
    state, cond, where = visible(Album, user_id, us)
    rows = await db.execute(
        select(Album, state.user_rating, plays_of(state))
        .join(state, cond)
        .where(*where, *filters)
        .order_by(Album.year.nulls_last(), Album.title)
    )
    found = rows.all()
    videos = await album_videos(db, us.library_id, [a.rating_key for a, _, _ in found])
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
            release_type=a.release_type,
            video=(
                f"/api/libraries/{us.library_id}/library/albums/{a.rating_key}/video"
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
    db: DbDep, user: User, library_id: int, tracks: list[TrackOut]
) -> list[TrackOut]:
    """Marks each song with the best lyrics its files have (when the user wants the icons).
    Songs without a file read for lyrics are left unmarked."""
    if not tracks or not wants_lyrics_icons(user):
        return tracks
    rows = await db.execute(
        select(MediaFile.rating_key, MediaFile.lyrics).where(
            MediaFile.library_id == library_id,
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
    db: DbDep, user: User, library_id: int, albums: list[AlbumSummary]
) -> list[AlbumSummary]:
    """How many of each album's songs have lyrics in their files (when the user wants the
    icons). Albums none of whose files have been read are left unmarked."""
    if not albums or not wants_lyrics_icons(user):
        return albums
    keys = [a.rating_key for a in albums]
    # (Only these albums' files: grouping every file of the library took most of the time
    # an artist's page needed.)
    theirs = select(Track.rating_key).where(
        Track.library_id == library_id, Track.album_rating_key.in_(keys)
    )
    read = (
        select(MediaFile.rating_key, func.bool_or(MediaFile.lyrics.is_not(None)).label("has"))
        .where(
            MediaFile.library_id == library_id,
            MediaFile.rating_key.in_(theirs),
            *_READ_FOR_LYRICS,
        )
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
            Track.library_id == library_id,
            Track.album_rating_key.in_(keys),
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
    db: DbDep, user_id: int, us: LibraryConnection, artist_key: int, limit: int = 10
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
            and_(Album.library_id == Track.library_id, Album.rating_key == Track.album_rating_key),
        )
        .where(Track.library_id == us.library_id)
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
    db: DbDep, user_id: int, us: LibraryConnection, wanted: set[tuple[str, str | None]]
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
            and_(Album.library_id == Track.library_id, Album.rating_key == Track.album_rating_key),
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


async def cover_rows(
    db: DbDep, library_id: int, keys: Iterable[int]
) -> list[tuple[int, str | None, SongCover | None]]:
    """The covers among some tracks: each with whose song it is as it's shown (the file's
    tag and the lookups, by the Ingest rules: humpback.take_in.apply_covers) and what Cover
    songs found (None: only the tag says so)."""
    rows = await db.execute(
        select(Track.rating_key, Track.cover_of, SongCover)
        .outerjoin(
            SongCover,
            and_(
                SongCover.artist_key == Track.artist_key,
                SongCover.title_norm == Track.title_norm,
                SongCover.status == "cover",
                settled(),  # not still waiting to hear whose song
            ),
        )
        .where(
            Track.library_id == library_id,
            Track.rating_key.in_(list(keys) or [0]),
            or_(SongCover.artist_key.is_not(None), Track.cover_of.is_not(None)),
        )
    )
    return [(key, by, cover) for key, by, cover in rows.all()]


def _cover_of(by: str | None, cover: SongCover | None, original: _Original | None) -> CoverOf:
    return CoverOf(
        artist=by,
        title=cover.original_title if cover else None,
        url=cover.original_url if cover else None,
        cover_url=cover.performance_url if cover else None,
        source=cover.source if cover else "tags",
        artist_rating_key=original.artist_rating_key if original else None,
        original_rating_key=original.rating_key if original else None,
        original_album_rating_key=original.album_rating_key if original else None,
        original_versions=original.versions if original else 0,
    )


async def _with_covers(
    db: DbDep, user_id: int, us: LibraryConnection, tracks: list[TrackOut]
) -> None:
    """Marks the songs that are covers (SecondHandSongs or MusicBrainz: looked up by the
    worker when an admin turned it on), with whose song they are and where that is in the
    library."""
    if not tracks:
        return
    found = await cover_rows(db, us.library_id, [t.rating_key for t in tracks])
    covers = {key: (by, cover) for key, by, cover in found}
    originals = await _originals(
        db, user_id, us, {(by, c.original_title) for by, c in covers.values() if by and c}
    )
    for track in tracks:
        if (mine := covers.get(track.rating_key)) is not None:
            by, cover = mine
            original = originals.get((by, cover.original_title)) if by and cover else None
            track.cover_of = _cover_of(by, cover, original)


async def _with_seen_live(
    db: DbDep, user_id: int, tracks: list[TrackOut], artist: str | None
) -> list[TrackOut]:
    """Marks the songs played at gigs the user went to (by the album's or the song's artist)."""
    seen = await seen_live(db, user_id)
    if seen:
        for track in tracks:
            track.seen_live = times_seen(seen, [artist, track.original_title], track.title)
    return tracks


async def _title_norms(db: DbDep, library_id: int, keys: list[int]) -> dict[int, str]:
    if not keys:
        return {}
    rows = await db.execute(
        select(Track.rating_key, Track.title_norm).where(
            Track.library_id == library_id, Track.rating_key.in_(keys)
        )
    )
    return {k: t for k, t in rows.all()}


async def about_for(
    db: AsyncSession,
    kind: Literal["artist", "album"],
    mbid: str | None,
    own: str | None,
    item: tuple[int, int] | None = None,
) -> tuple[AboutTextOut | None, bool]:
    """What's written about an artist or album with no text of its own: the first there is,
    in the order an admin chose, of what the music folder's own .nfo says (`item`: the
    server and rating key) and what the sources have written; and whether that's being
    looked up now (the worker is asked when a source is due)."""
    from humpback import about, musicbrainz, worker
    from humpback.api.routes.files import nfo_text

    if (own or "").strip():
        return None, False
    places, off = await about.order(db)
    known = bool(mbid and musicbrainz.MBID.fullmatch(mbid))
    rows: dict[str, AboutText] = {}
    looking = False
    if known and mbid:
        asked = await about.asked(db, kind)
        found = await db.scalars(select(AboutText).where(AboutText.key == about.key(kind, mbid)))
        rows = {row.source: row for row in found}
        now = dt.datetime.now(dt.UTC)
        if any(about.due(rows.get(source), now) for source in asked):
            await worker.enqueue_about(kind, mbid)
        looking = any(source not in rows for source in asked)
    for place in places:
        if place in off:
            continue
        if place == about.NFO:
            written = await nfo_text(db, kind, *item) if item is not None else None
            if written:
                return (
                    AboutTextOut(
                        text=written[: about.MOST],
                        source=f"{kind}.nfo in the music folder",
                        url=None,
                        licence=None,
                    ),
                    False,
                )
            continue
        row = rows.get(place)
        if row is None:
            # (A source before this one is still being asked: nothing is shown and then
            # swapped for another.)
            if looking and place in await about.asked(db, kind):
                return None, True
            continue
        if row.text:
            return (
                AboutTextOut(
                    text=row.text,
                    source=about.NAMES.get(row.source, row.source),
                    url=row.url,
                    licence=row.licence,
                ),
                False,
            )
    return None, looking
