"""Library → Stats: the library over time, music by decade, words in names, and the songs
seen live.

Like the rest of the library, everything counts only what the user can see in the
libraries they picked.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import random
from collections import Counter
from typing import Any, Literal

from fastapi import APIRouter, Path, Query
from sqlalchemy import Text, and_, case, cast, extract, func, literal, or_, select, text

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.base import artist_summary
from humpback.api.routes.library.parts import _READ_FOR_LYRICS
from humpback.api.schemas import (
    AlbumColourOut,
    ArtistCountriesOut,
    ArtistSummary,
    BackgroundCover,
    ColourFamily,
    ColoursOut,
    CountryArtists,
    CoverFamily,
    CoverStatArtist,
    CoverStatSong,
    CoverStatsOut,
    DecadeCount,
    FileTypeCount,
    GrowthPoint,
    LibraryStatsOut,
    LyricsStatsOut,
    ReleasedAlbum,
    ReleasedOut,
    SeenLiveArtist,
    SeenLiveOut,
    WordCount,
)
from humpback.artist_countries import ArtistKey, countries_for
from humpback.cover_colours import ORDER, family
from humpback.db.models import (
    Album,
    AlbumColour,
    Artist,
    Gig,
    LibraryConnection,
    MediaFile,
    SongCover,
    Track,
    TrackLyrics,
)
from humpback.gigs.seen_live import seen_live
from humpback.library.queries import album_count, plays_of, visible
from humpback.library_stats import words
from humpback.sync.parse import normalise_artist, normalise_title

router = APIRouter(prefix="/api/libraries/{library_id}/library/stats", tags=["library"])


def _month(value: dt.datetime) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def _months(first: str, last: str) -> list[str]:
    year, month = int(first[:4]), int(first[5:])
    out = []
    while f"{year:04d}-{month:02d}" <= last:
        out.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


@router.get("", response_model=LibraryStatsOut)
async def library_stats(library_id: int, db: DbDep, user: UserDep) -> LibraryStatsOut:
    """Totals, the library's growth (by when things were added, month by month)
    and albums per decade (by release year)."""
    conn = await get_connection(db, user, library_id)
    added: dict[str, dict[str, int]] = {}
    totals: dict[str, int] = {}
    for name, model in (("artists", Artist), ("albums", Album), ("tracks", Track)):
        state, cond, where = visible(model, user.id, conn, mine=True)
        month = func.date_trunc("month", model.added_at)
        rows = await db.execute(
            select(month, func.count())
            .select_from(model)
            .join(state, cond)
            .where(*where)
            .group_by(month)
        )
        totals[name] = 0
        for when, count in rows.all():
            totals[name] += count
            if when is not None:
                added.setdefault(_month(when), {}).setdefault(name, 0)
                added[_month(when)][name] += count

    growth = []
    if added:
        running = {"artists": 0, "albums": 0, "tracks": 0}
        for month_key in _months(min(added), max(added)):
            for name, count in added.get(month_key, {}).items():
                running[name] += count
            growth.append(GrowthPoint(month=month_key, **running))

    state, cond, where = visible(Album, user.id, conn, mine=True)
    decade = (Album.year // 10) * 10
    rows = await db.execute(
        select(decade, func.count())
        .select_from(Album)
        .join(state, cond)
        .where(*where)
        .group_by(decade)
        .order_by(decade.nulls_last())
    )
    decades, undated = [], 0
    for start, count in rows.all():
        if start is None or start < 1000:
            undated += count
        else:
            decades.append(DecadeCount(decade=int(start), albums=count))
    return LibraryStatsOut(
        artists=totals["artists"],
        albums=totals["albums"],
        tracks=totals["tracks"],
        growth=growth,
        decades=decades,
        undated_albums=undated,
    )


@router.get("/released", response_model=ReleasedOut)
async def released(
    library_id: int,
    db: DbDep,
    user: UserDep,
    decade: int | None = Query(default=None, ge=1000, le=2990),
    year: int | None = Query(default=None, ge=1000, le=2999),
) -> ReleasedOut:
    """A decade's albums by year, or a year's by month (albums with only a year count as
    "month unknown", month 0), with the year's albums listed."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Album, user.id, conn, mine=True)
    if year is not None:
        month = func.coalesce(extract("month", Album.released), 0)
        rows = await db.execute(
            select(month, func.count())
            .select_from(Album)
            .join(state, cond)
            .where(*where, Album.year == year)
            .group_by(month)
        )
        counts = {int(m): c for m, c in rows.all()}
        artist = Artist.__table__.alias("owner")
        albums = await db.execute(
            select(
                Album.item_key,
                Album.title,
                Album.thumb,
                Album.released,
                artist.c.title,
                plays_of(state),
            )
            .join(state, cond)
            .outerjoin(
                artist,
                (artist.c.library_id == Album.library_id)
                & (artist.c.item_key == Album.artist_item_key),
            )
            .where(*where, Album.year == year)
            .order_by(Album.released.nulls_last(), Album.title)
            .limit(300)
        )
        return ReleasedOut(
            buckets=[DecadeCount(decade=m, albums=counts.get(m, 0)) for m in range(13)],
            albums=[
                ReleasedAlbum(item_key=k, title=t, thumb=th, released=r, artist_title=a, plays=p)
                for k, t, th, r, a, p in albums.all()
            ],
        )
    start = decade if decade is not None else 1990
    rows = await db.execute(
        select(Album.year, func.count())
        .select_from(Album)
        .join(state, cond)
        .where(*where, Album.year >= start, Album.year < start + 10)
        .group_by(Album.year)
    )
    counts = dict(rows.all())
    return ReleasedOut(
        buckets=[DecadeCount(decade=y, albums=counts.get(y, 0)) for y in range(start, start + 10)],
        albums=[],
    )


@router.get("/words", response_model=list[WordCount])
async def name_words(
    library_id: int,
    db: DbDep,
    user: UserDep,
    kind: Literal["artist", "album", "track"] = "track",
    limit: int = Query(default=100, ge=10, le=300),
) -> list[WordCount]:
    """The most common words in artist, album or song names (in how many names each is)."""
    conn = await get_connection(db, user, library_id)
    model: type[Artist] | type[Album] | type[Track] = (
        Artist if kind == "artist" else Album if kind == "album" else Track
    )
    state, cond, where = visible(model, user.id, conn, mine=True)
    query = select(model.title).join(state, cond).where(*where)
    if kind == "track":
        # A song released more than once (remasters, compilations) counts once: by the track's
        # own artist, as a compilation's album artist is Various Artists.
        query = (
            select(func.min(Track.title))
            .join(state, cond)
            .where(*where)
            .group_by(
                func.coalesce(Track.artist_key, cast(Track.artist_item_key, Text)),
                Track.title_norm,
            )
        )
    titles = list(await db.scalars(query))
    # (Counted in a thread: half a second for 100,000 titles, and others shouldn't wait.)
    counted = await asyncio.to_thread(words, titles, limit)
    return [WordCount(word=w, count=n) for w, n in counted]


async def _artist_countries(
    db: DbDep, user_id: int, conn: LibraryConnection
) -> tuple[dict[int, str], int, int]:
    """The visible artists' countries, how many have none (yet) and how many wait for a
    MusicBrainz lookup."""
    state, cond, where = visible(Artist, user_id, conn, mine=True)
    rows = await db.execute(
        select(Artist.item_key, Artist.title, Artist.mbid, Artist.name_key)
        .join(state, cond)
        .where(*where)
    )
    artists = [ArtistKey(*r) for r in rows.all()]
    found, pending = await countries_for(db, conn.library_id, artists)
    return found, len(artists) - len(found), pending


@router.get("/countries", response_model=ArtistCountriesOut)
async def artist_countries(library_id: int, db: DbDep, user: UserDep) -> ArtistCountriesOut:
    """Artists per country: the country the library has for the artist, else MusicBrainz's
    (looked up a few hundred an hour by the worker)."""
    conn = await get_connection(db, user, library_id)
    found, unknown, pending = await _artist_countries(db, user.id, conn)
    per: dict[str, int] = {}
    for code in found.values():
        per[code] = per.get(code, 0) + 1
    return ArtistCountriesOut(
        countries=[
            CountryArtists(country_code=c, artists=n)
            for c, n in sorted(per.items(), key=lambda x: (-x[1], x[0]))
        ],
        unknown=unknown,
        pending=pending,
    )


@router.get("/countries/{code}", response_model=list[ArtistSummary])
async def country_artists(
    library_id: int,
    db: DbDep,
    user: UserDep,
    code: str = Path(pattern=r"^[A-Za-z]{2}$"),
) -> list[ArtistSummary]:
    """A country's artists, most played first."""
    conn = await get_connection(db, user, library_id)
    found, _unknown, _pending = await _artist_countries(db, user.id, conn)
    keys = [k for k, c in found.items() if c == code.upper()]
    if not keys:
        return []
    state, cond, where = visible(Artist, user.id, conn, mine=True)
    rows = await db.execute(
        select(Artist, state.user_rating, plays_of(state), album_count(user.id, conn))
        .join(state, cond)
        .where(*where, Artist.item_key.in_(keys))
        .order_by(plays_of(state).desc(), func.lower(Artist.title))
        .limit(500)
    )
    return [artist_summary(r) for r in rows.all()]


ColourName = CoverFamily
Coloured = tuple[str, float, float, str, int, str, str | None, str | None]


async def _coloured(db: DbDep, user_id: int, conn: LibraryConnection) -> tuple[list[Coloured], int]:
    """Visible albums with a cover colour, as (family, hue, lightness, hex, album, artist),
    and how many covers are still to be looked at."""
    state, cond, where = visible(Album, user_id, conn, mine=True)
    owner = Artist.__table__.alias("owner")
    rows = await db.execute(
        select(
            AlbumColour.hex,
            AlbumColour.hue,
            AlbumColour.saturation,
            AlbumColour.lightness,
            AlbumColour.thumb == Album.thumb,
            Album.item_key,
            Album.title,
            Album.thumb,
            owner.c.title,
        )
        .select_from(Album)
        .join(state, cond)
        .outerjoin(
            AlbumColour,
            (AlbumColour.library_id == Album.library_id) & (AlbumColour.item_key == Album.item_key),
        )
        .outerjoin(
            owner,
            (owner.c.library_id == Album.library_id) & (owner.c.item_key == Album.artist_item_key),
        )
        .where(*where, Album.thumb.is_not(None))
    )
    out: list[Coloured] = []
    waiting = 0
    for hex_, hue, sat, light, current, key, title, thumb, artist in rows.all():
        if hex_ is None:
            waiting += 0 if current else 1  # looked at and unreadable: not waiting
            continue
        if not current:
            waiting += 1
        out.append((family(hue, sat, light), hue, light, hex_, key, title, thumb, artist))
    rank = {name: i for i, name in enumerate(ORDER)}
    out.sort(
        key=lambda x: (rank[x[0]], x[1] if x[0] not in ("white", "grey", "black") else 0, -x[2])
    )
    return out, waiting


@router.get("/colours", response_model=ColoursOut)
async def cover_colours(library_id: int, db: DbDep, user: UserDep) -> ColoursOut:
    """Covers' main colours by family (reds to pinks, then white, grey and black), and a
    strip of up to 360 of them in spectrum order."""
    conn = await get_connection(db, user, library_id)
    coloured, waiting = await _coloured(db, user.id, conn)
    families: dict[str, list[str]] = {}
    for fam, _hue, _light, hex_, *_ in coloured:
        families.setdefault(fam, []).append(hex_)
    step = max(1, len(coloured) / 360)
    strip = [coloured[int(i * step)][3] for i in range(min(360, len(coloured)))]
    return ColoursOut(
        families=[
            ColourFamily(name=name, albums=len(hexes), hex=hexes[len(hexes) // 2])
            for name in ORDER
            if (hexes := families.get(name))
        ],
        strip=strip,
        albums=len(coloured),
        waiting=waiting,
    )


@router.get("/colours/{name}", response_model=list[AlbumColourOut])
async def colour_family(
    library_id: int,
    db: DbDep,
    user: UserDep,
    name: ColourName,
) -> list[AlbumColourOut]:
    """A colour family's covers, in spectrum order (up to 400)."""
    conn = await get_connection(db, user, library_id)
    coloured, _waiting = await _coloured(db, user.id, conn)
    return [
        AlbumColourOut(item_key=key, title=title, thumb=thumb, artist_title=artist, hex=hex_)
        for fam, _hue, _light, hex_, key, title, thumb, artist in coloured
        if fam == name
    ][:400]


BACKGROUNDS = 40  # covers a batch (the page asks again when it has shown them)
LIGHT_COVER = 0.55  # how light the whole cover is (0-1), at least, for light mode
DARK_COVER = 0.3  # at most, for dark mode


@router.get("/backgrounds", response_model=list[BackgroundCover])
async def backgrounds(
    library_id: int,
    db: DbDep,
    user: UserDep,
    mode: Literal["covers", "colour"] = "covers",
    theme: Literal["dark", "light"] = "dark",
    family: CoverFamily = "blue",
) -> list[BackgroundCover]:
    """Covers to show behind the pages, in random order: light ones in light mode and dark
    ones in dark mode, or (colour) those of one colour family."""
    conn = await get_connection(db, user, library_id)
    if mode == "colour":
        coloured, _waiting = await _coloured(db, user.id, conn)
        found = [(key, thumb) for fam, *_rest, key, _t, thumb, _a in coloured if fam == family]
        picked = random.sample(found, min(BACKGROUNDS, len(found)))
        return await _named(db, conn.library_id, [(k, t) for k, t in picked if t])
    state, cond, where = visible(Album, user.id, conn, mine=True)
    light = (
        AlbumColour.brightness >= LIGHT_COVER
        if theme == "light"
        else AlbumColour.brightness <= DARK_COVER
    )
    rows = await db.execute(
        select(Album.item_key, Album.thumb)
        .join(state, cond)
        .join(
            AlbumColour,
            (AlbumColour.library_id == Album.library_id)
            & (AlbumColour.item_key == Album.item_key)
            & (AlbumColour.thumb == Album.thumb),
        )
        .where(*where, Album.thumb.is_not(None), light)
        .order_by(func.random())
        .limit(BACKGROUNDS)
    )
    return await _named(db, conn.library_id, [(k, t) for k, t in rows.all() if t])


async def _named(
    db: DbDep, library_id: int, covers: list[tuple[int, str]]
) -> list[BackgroundCover]:
    """The covers, in their order, with their album's title and artist (to say what's showing)."""
    names = {
        key: (title, artist, artist_key)
        for key, title, artist, artist_key in (
            await db.execute(
                select(Album.item_key, Album.title, Artist.title, Album.artist_item_key)
                .outerjoin(
                    Artist,
                    (Artist.library_id == Album.library_id)
                    & (Artist.item_key == Album.artist_item_key),
                )
                .where(Album.library_id == library_id, Album.item_key.in_([k for k, _ in covers]))
            )
        ).all()
    }
    out = []
    for key, thumb in covers:
        title, artist, artist_key = names.get(key, ("", None, None))
        out.append(
            BackgroundCover(
                item_key=key,
                thumb=thumb,
                title=title,
                artist=artist,
                artist_item_key=artist_key,
            )
        )
    return out


SEEN_LIVE_MIN_TRACKS = 5  # fewer, and one song seen live is already a big share
SEEN_LIVE_ARTISTS = 10


@router.get("/file-types", response_model=list[FileTypeCount])
async def file_types(library_id: int, db: DbDep, user: UserDep) -> list[FileTypeCount]:
    """The library's songs by type of file (their extension), most first, with
    their size."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Track, user.id, conn, mine=True)
    # (The stored type; one longer than eight characters isn't taken for a file type.)
    extension = func.coalesce(
        case((func.length(Track.file_format) <= 8, Track.file_format)), literal("")
    )
    scanned = (  # one size a song (a song can have more than one file scanned)
        select(MediaFile.item_key, func.max(MediaFile.size).label("size"))
        .where(MediaFile.library_id == conn.library_id, MediaFile.item_key.is_not(None))
        .group_by(MediaFile.item_key)
        .subquery()
    )
    size = func.coalesce(Track.file_size, scanned.c.size)
    rows = await db.execute(
        select(extension, func.count(), func.coalesce(func.sum(size), 0), func.count(size))
        .select_from(Track)
        .join(state, cond)
        .outerjoin(scanned, scanned.c.item_key == Track.item_key)
        .where(*where)
        .group_by(extension)
        .order_by(func.count().desc(), extension)
    )
    return [
        FileTypeCount(format=fmt, tracks=n, bytes=int(total), sized=sized)
        for fmt, n, total, sized in rows.all()
    ]


# A track's kind is the best any of its files has.
_LYRICS_RANK = ("instrumental", "plain", "synced", "word")


@router.get("/lyrics", response_model=LyricsStatsOut)
async def lyrics_stats(library_id: int, db: DbDep, user: UserDep) -> LyricsStatsOut:
    """How many of the library's tracks have which kind of lyrics in their files, and how
    many more were found on LRCLIB and not written to them yet."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Track, user.id, conn, mine=True)
    rank = case(
        *((MediaFile.lyrics == kind, n) for n, kind in enumerate(_LYRICS_RANK, start=1)),
        else_=0,
    )
    files = (
        select(
            MediaFile.item_key,
            func.max(rank).label("rank"),
            func.bool_or(TrackLyrics.status.in_(("synced", "plain"))).label("found"),
        )
        .outerjoin(TrackLyrics, TrackLyrics.media_file_id == MediaFile.id)
        .where(
            MediaFile.library_id == conn.library_id,
            MediaFile.item_key.is_not(None),
            *_READ_FOR_LYRICS,
        )
        .group_by(MediaFile.item_key)
        .subquery()
    )
    rows = await db.execute(
        select(files.c.rank, files.c.found, func.count())
        .select_from(Track)
        .join(state, cond)
        .outerjoin(files, files.c.item_key == Track.item_key)
        .where(*where)
        .group_by(files.c.rank, files.c.found)
    )
    counts = Counter[str]()
    found = 0
    for n, lrclib, count in rows.all():
        kind = "unknown" if n is None else "none" if n == 0 else _LYRICS_RANK[n - 1]
        counts[kind] += count
        if kind == "none" and lrclib:
            found += count
    return LyricsStatsOut(
        word=counts["word"],
        synced=counts["synced"],
        plain=counts["plain"],
        instrumental=counts["instrumental"],
        none=counts["none"],
        unknown=counts["unknown"],
        found=found,
    )


@router.get("/seen-live", response_model=SeenLiveOut)
async def seen_live_share(library_id: int, db: DbDep, user: UserDep) -> SeenLiveOut:
    """How many of the library's songs the person has seen live (from their gigs'
    setlists), how many of its artists (anyone on a gig's bill), and the artists with the
    highest share of their songs seen live. A song counts when its artist (the song's or
    the album's) played a song of that title at one of their gigs."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Track, user.id, conn, mine=True)
    total = await db.scalar(select(func.count()).select_from(Track).join(state, cond).where(*where))
    per_artist = Counter[int]()
    rows = await db.execute(
        select(Track.artist_item_key, func.count())
        .select_from(Track)
        .join(state, cond)
        .where(*where, Track.artist_item_key.is_not(None))
        .group_by(Track.artist_item_key)
    )
    for key, count in rows.all():
        if key is not None:
            per_artist[key] = count
    setlists = await db.scalar(
        select(func.count())
        .select_from(Gig)
        .where(Gig.user_id == user.id, Gig.setlists != text("'[]'::jsonb"))
    )
    # Artists seen live: anyone on the bill of a gig the person went to (setlist or not).
    billed: set[str] = set()
    gigs = 0
    for bill, sets in (
        await db.execute(select(Gig.artists, Gig.setlists).where(Gig.user_id == user.id))
    ).all():
        gigs += 1
        billed.update(normalise_artist(str(a.get("name") or "")) for a in bill or [])
        billed.update(normalise_artist(str(s.get("artist") or "")) for s in sets or [])
    billed.discard("")
    a_state, a_cond, a_where = visible(Artist, user.id, conn, mine=True)
    library_artists = list(await db.scalars(select(Artist).join(a_state, a_cond).where(*a_where)))
    artists_seen = sum(1 for a in library_artists if normalise_artist(a.title or "") in billed)
    counts = {
        "tracks": total or 0,
        "setlists": setlists or 0,
        "gigs": gigs,
        "artists_total": len(library_artists),
        "artists_seen": artists_seen,
    }

    seen = await seen_live(db, user.id)
    if not seen:
        return SeenLiveOut(**counts, seen=0, artists=[])

    # The library's artists who played songs at the person's gigs (by name).
    artists = {a.item_key: a for a in library_artists if normalise_artist(a.title or "") in seen}
    tracks = await db.execute(
        select(Track.artist_item_key, Track.artist_key, Track.title_norm)
        .join(state, cond)
        .where(
            *where,
            (Track.artist_key.in_(list(seen))) | (Track.artist_item_key.in_(list(artists))),
        )
    )
    seen_by = Counter[int]()
    seen_total = 0
    for album_artist, track_artist, title in tracks.all():
        names = [track_artist]
        if album_artist in artists:
            names.append(normalise_artist(artists[album_artist].title or ""))
        if any(title in seen.get(n or "", ()) for n in names):
            seen_total += 1
            if album_artist is not None:
                seen_by[album_artist] += 1
    ranked = sorted(
        (
            (n / per_artist[key], n, key)
            for key, n in seen_by.items()
            if key in artists and per_artist[key] >= SEEN_LIVE_MIN_TRACKS
        ),
        key=lambda t: (-t[0], -t[1], artists[t[2]].title or ""),
    )[:SEEN_LIVE_ARTISTS]
    return SeenLiveOut(
        **counts,
        seen=seen_total,
        artists=[
            SeenLiveArtist(
                item_key=key,
                title=artists[key].title,
                thumb=artists[key].thumb,
                tracks=per_artist[key],
                seen=n,
            )
            for _, n, key in ranked
        ],
    )


# Not artists: compilations' album artist, and songs with no artist.
NOT_ARTISTS = {"", "various artists", "various", "va", "unknown artist"}
TOP = 10
MIN_VERSIONS = 2  # a song with one cover isn't "most versions"


@router.get("/covers", response_model=CoverStatsOut)
async def cover_stats(library_id: int, db: DbDep, user: UserDep) -> CoverStatsOut:
    """Cover songs as the library has them: the artists with the most covers, the artists
    others cover most, and the songs with the most covers. Only as complete as the lookups
    (`checked` of `songs`)."""
    conn = await get_connection(db, user, library_id)
    state, cond, where = visible(Track, user.id, conn, mine=True)
    link = and_(SongCover.artist_key == Track.artist_key, SongCover.title_norm == Track.title_norm)
    named = (Track.artist_key.is_not(None), Track.artist_key.notin_(NOT_ARTISTS))

    # Each song once, whichever releases have it (one row a song in song_covers).
    songs = (
        select(
            Track.artist_key,
            func.min(SongCover.status).label("status"),
            func.bool_or(Track.cover_of.is_not(None)).label("tagged"),
        )
        .join(state, cond)
        .outerjoin(SongCover, link)
        .where(*where, *named)
        .group_by(Track.artist_key, Track.title_norm)
        .subquery()
    )
    total, checked, covers = (
        await db.execute(
            select(
                func.count(),
                func.count(songs.c.status),
                func.count().filter(or_(songs.c.status == "cover", songs.c.tagged)),
            ).select_from(songs)
        )
    ).one()

    rows = (
        await db.execute(
            select(
                Track.artist_key,
                func.min(Track.original_title),
                Track.cover_of,  # (the file's tag and the lookups, by the Ingest rules)
                SongCover.original_title,
                SongCover.original_url,
            )
            .join(state, cond)
            .outerjoin(SongCover, and_(link, SongCover.status == "cover"))
            .where(
                *where, *named, or_(SongCover.artist_key.is_not(None), Track.cover_of.is_not(None))
            )
            .group_by(
                Track.artist_key,
                Track.title_norm,
                Track.cover_of,
                SongCover.original_title,
                SongCover.original_url,
            )
        )
    ).all()

    by_artist = Counter[str]()  # covers by each artist
    credits: dict[str, str] = {}
    originals: dict[str, tuple[str, set[str], int]] = {}  # their songs covered: name, who, how many
    versions: dict[str, dict[str, Any]] = {}
    for artist_key, credit, original_artist, original_title, original_url in rows:
        if artist_key is None:
            continue
        by_artist[artist_key] += 1
        if credit:
            credits.setdefault(artist_key, credit)
        owner = normalise_artist(original_artist) if original_artist else ""
        if owner and owner not in NOT_ARTISTS:
            name, who, n = originals.get(owner, (original_artist or owner, set(), 0))
            originals[owner] = (name, who | {artist_key}, n + 1)
        if original_title:
            key = original_url or f"{owner}|{normalise_title(original_title)}"
            entry = versions.setdefault(
                key, {"title": original_title, "artist": original_artist, "who": set(), "n": 0}
            )
            entry["who"].add(artist_key)
            entry["n"] += 1

    top_covers = sorted(by_artist.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP]
    top_covered = sorted(originals.items(), key=lambda kv: (-kv[1][2], kv[1][0].lower()))[:TOP]
    top_versions = sorted(
        (v for v in versions.values() if v["n"] >= MIN_VERSIONS),
        key=lambda v: (-v["n"], v["title"].lower()),
    )[:TOP]

    # Those in the library, by name: their page and photo.
    wanted = (
        {k for k, _ in top_covers}
        | {k for k, _ in top_covered}
        | {normalise_artist(v["artist"]) for v in top_versions if v["artist"]}
    )
    a_state, a_cond, a_where = visible(Artist, user.id, conn, mine=True)
    known = {
        key: (rk, title, thumb)
        for key, rk, title, thumb in (
            await db.execute(
                select(Artist.name_key, Artist.item_key, Artist.title, Artist.thumb)
                .join(a_state, a_cond)
                .where(*a_where, Artist.name_key.in_(wanted))
            )
        ).all()
        if key is not None
    }

    def artist(key: str, fallback: str, count: int, others: int) -> CoverStatArtist:
        rk, title, thumb = known.get(key, (None, None, None))
        return CoverStatArtist(
            name=title or fallback, item_key=rk, thumb=thumb, songs=count, artists=others
        )

    return CoverStatsOut(
        songs=total,
        checked=checked,
        covers=covers,
        most_covers=[artist(k, credits.get(k) or k, n, 0) for k, n in top_covers],
        most_covered=[artist(k, name, n, len(who)) for k, (name, who, n) in top_covered],
        most_versions=[
            CoverStatSong(
                title=v["title"],
                artist=v["artist"],
                artist_item_key=known.get(normalise_artist(v["artist"] or ""), (None,))[0],
                versions=v["n"],
                artists=len(v["who"]),
            )
            for v in top_versions
        ],
    )
