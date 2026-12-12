"""A track elsewhere: the albums it's on, its other versions, and what it covers."""

from __future__ import annotations

import datetime as dt
import re
from typing import Annotated

from fastapi import HTTPException, Query, status
from sqlalchemy import and_, select, true

from humpback import take_in
from humpback.api.deps import AdminDep, DbDep, UserDep
from humpback.api.routes.library.base import router
from humpback.api.routes.servers import get_connection
from humpback.api.schemas import (
    AlbumTracklist,
    CoverOriginalIn,
    CoverOriginalsOut,
    SameTitleSong,
    SongSource,
    SongVersion,
    SongVersionsOut,
    SourceSong,
    TracklistsOut,
    TracklistTrack,
)
from humpback.cover_songs import MANUAL
from humpback.db.models import Album, Artist, LibraryConnection, SongCover, Track, User
from humpback.library.queries import VARIOUS, like_pattern, plays_of, visible
from humpback.sync.parse import core_title, normalise_artist, without_suffixes

# Where a live album's or a compilation's songs first came out: albums and EPs before singles,
# then the oldest. (Other compilations, live albums and soundtracks don't count.)
_SOURCE_TYPES = {"Album": 0, "EP": 0, "Single": 1}


def _is_compilation(release_type: str | None, artist: Artist | None) -> bool:
    various = artist is not None and artist.title.strip().lower() in VARIOUS
    return release_type == "Compilation" or various


async def _song_sources(
    db: DbDep,
    user_id: int,
    us: LibraryConnection,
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
            and_(Album.library_id == Track.library_id, Album.rating_key == Track.album_rating_key),
        )
        .join(state, cond)
        .where(*where, Track.library_id == us.library_id, Album.rating_key != album.rating_key)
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

    def rank(a: Album) -> tuple[int, int, int]:
        return (
            _SOURCE_TYPES[a.release_type],
            a.year if a.year is not None else 9999,
            a.rating_key,
        )

    first: dict[tuple[str | None, str], Album] = {}
    for title, artist_key, candidate in rows:
        if candidate.release_type not in _SOURCE_TYPES:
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
                    Artist.library_id == us.library_id,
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
            release_type=a.release_type,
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
    library_id: int,
    db: DbDep,
    user: UserDep,
    albums: Annotated[list[int], Query(max_length=60)],
) -> TracklistsOut:
    """The track lists of these albums (titles, lengths, disc and number) and their record
    labels, in album order:
    the backs of the sleeves in Library → Albums' and the artist page's crate (a song on a
    flipped album's back plays)."""
    us = await get_connection(db, user, library_id)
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
            Album.library_id == us.library_id, Album.rating_key.in_(list(found))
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


async def _cover_and_originals(
    db: DbDep, user: User, us: LibraryConnection, rating_key: int, *, any_track: bool = False
) -> tuple[Track, SongCover | None, str, list[tuple[Track, Album | None, str | None]]]:
    """A cover in the library (`any_track`: or any track, for an admin to mark as one), what
    Cover songs have on it, its song's title, and the library's songs of that title by other
    artists (each artist's oldest release), oldest first."""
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
        )
    )
    if not any_track and (cover is None or cover.status != "cover"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not a cover")
    title = (cover.original_title if cover else None) or without_suffixes(track.title)
    core = core_title(title)
    words = sorted(re.findall(r"\w+", core), key=len, reverse=True)
    rows = (
        await db.execute(
            select(Track, Album, Artist.title)
            .join(state, cond)
            .outerjoin(
                Album,
                and_(
                    Album.library_id == Track.library_id, Album.rating_key == Track.album_rating_key
                ),
            )
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Track.library_id,
                    Artist.rating_key == Track.artist_rating_key,
                ),
            )
            .where(
                *where,
                Track.artist_key != track.artist_key,
                Track.title.ilike(like_pattern(words[0]), escape="\\") if words else true(),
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
    title: str,
    cover: SongCover | None,
    songs: list[tuple[Track, Album | None, str | None]],
    user: User,
) -> CoverOriginalsOut:
    is_cover = cover is not None and cover.status == "cover"
    chosen = (
        normalise_artist(cover.original_artist)
        if cover is not None and is_cover and cover.original_artist
        else None
    )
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
        status=(
            "unknown"
            if cover is None or cover.status not in ("cover", "original")
            else "cover"
            if is_cover
            else "original"
        ),
        by_hand=cover is not None and cover.source == MANUAL,
    )


@router.get("/library/tracks/{rating_key}/originals", response_model=CoverOriginalsOut)
async def cover_originals(
    library_id: int, rating_key: int, db: DbDep, user: UserDep
) -> CoverOriginalsOut:
    """For a cover: the library's songs with its song's title by other artists, any of which
    an admin can choose as its original (MusicBrainz covers don't name one). Admins get them
    for any track, to mark it as a cover."""
    us = await get_connection(db, user, library_id)
    _track, cover, title, songs = await _cover_and_originals(
        db, user, us, rating_key, any_track=user.is_admin
    )
    return _originals_out(title, cover, songs, user)


@router.put("/library/tracks/{rating_key}/original", response_model=CoverOriginalsOut)
async def choose_cover_original(
    library_id: int, rating_key: int, body: CoverOriginalIn, db: DbDep, user: AdminDep
) -> CoverOriginalsOut:
    """Choose a cover's original among the library's songs of its title (admins), or none:
    for everyone, as Cover songs' answers are. Any track can be marked as a cover this way,
    or as not one (`cover`: false); Cover songs leave what's marked by hand."""
    us = await get_connection(db, user, library_id)
    track, cover, title, songs = await _cover_and_originals(
        db, user, us, rating_key, any_track=True
    )
    if not track.artist_key or not track.title_norm:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "This track has no artist")
    if cover is None:
        cover = SongCover(artist_key=track.artist_key, title_norm=track.title_norm, requests=0)
        db.add(cover)
    if cover.status != "cover" or not body.cover:
        # (Marked by hand: what the sources found goes.)
        cover.status = "cover" if body.cover else "original"
        cover.source = cover.tried = MANUAL
        cover.performance_url = cover.original_url = cover.error = None
        cover.original_title = without_suffixes(track.title) if body.cover else None
        cover.original_artist = cover.original_artist_key = cover.original_title_norm = None
        cover.checked_at = dt.datetime.now(dt.UTC)
    if body.cover and body.rating_key is None:
        cover.original_artist = None
        cover.original_artist_key = cover.original_title_norm = None
    elif body.cover:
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
    await take_in.apply_covers(db, us.library_id)
    await db.refresh(cover)
    return _originals_out(title, cover, songs, user)


@router.delete("/library/tracks/{rating_key}/original", response_model=CoverOriginalsOut)
async def forget_cover_mark(
    library_id: int, rating_key: int, db: DbDep, user: AdminDep
) -> CoverOriginalsOut:
    """Forget a track's cover marked by hand (admins): Cover songs look it up again."""
    us = await get_connection(db, user, library_id)
    _track, cover, title, songs = await _cover_and_originals(
        db, user, us, rating_key, any_track=True
    )
    if cover is not None and cover.source == MANUAL:
        await db.delete(cover)
        await db.commit()
        await take_in.apply_covers(db, us.library_id)
        cover = None
    return _originals_out(title, cover, songs, user)


@router.get("/library/tracks/{rating_key}/versions", response_model=SongVersionsOut)
async def song_versions(
    library_id: int, rating_key: int, db: DbDep, user: UserDep
) -> SongVersionsOut:
    """Every release of the song by the same artist: remasters, live, demo and other
    versions (the same title without its bracketed or dashed suffix), oldest first."""
    us = await get_connection(db, user, library_id)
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
                        Album.library_id == Track.library_id,
                        Album.rating_key == Track.album_rating_key,
                    ),
                )
                .where(*where, by_artist)
            )
        ).all()
        if core_title(row[0].title) == core
    ]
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
        found = await db.get(Artist, (us.library_id, track.artist_rating_key))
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
                release_type=a.release_type if a else None,
                duration_ms=t.duration_ms,
                user_rating=rating,
                plays=plays,
                current=t.rating_key == rating_key,
            )
            for t, rating, plays, a in rows
        ],
    )
