"""The Tracks page lists the same rows, in the same order, with the same counts as the query
it had before it was made fast.

`reference` is that earlier query, kept here as it was: slow (it looks an album's kind up in
its tags for every track, and reads the file type from each file's name), and plainly what
the page means. The page is asked for a library built to meet every rule, in every sort and
filter, and must answer as the reference does."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import Text, and_, case, func, literal, or_, select, update
from sqlalchemy import cast as sql_cast
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.api.routes.tracks import LYRICS_OF, _covers_filter, _has_lyrics
from plekstender.db import get_sessionmaker
from plekstender.db.models import (
    Album,
    Artist,
    ItemTag,
    MediaFile,
    SongCover,
    Tag,
    Track,
    User,
    UserItemState,
    UserServer,
)
from plekstender.library.queries import VARIOUS, like_pattern, plays_of, visible
from plekstender.sync.parse import core_title, normalise_artist
from plekstender.sync.runner import RELEASE_TYPE
from plekstender.tags.read import LYRICS_READER
from tests.fakes import FakePlex
from tests.test_sync import owner_with_library

pytestmark = pytest.mark.db

NOW = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)


# --- the query as it was -----------------------------------------------------------------

OLD_FORMAT = func.lower(func.substring(Track.file_path, r"\.([A-Za-z0-9]+)$"))


def _old_release_type() -> Any:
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


async def reference(
    db: AsyncSession,
    user_id: int,
    us: UserServer,
    *,
    q: str | None = None,
    tag: tuple[int, ...] = (),
    year_from: int | None = None,
    year_to: int | None = None,
    rating: int | None = None,
    played: str | None = None,
    added_days: int | None = None,
    format: str | None = None,
    lyrics: str | None = None,
    covers: str | None = None,
    versions: str = "one",
    versions_of: int | None = None,
    sort: str = "artist",
    desc: bool = False,
    then: tuple[str, ...] = (),
    offset: int = 0,
    limit: int = 100,
) -> tuple[list[tuple[int, int]], int]:
    """[(track, how many versions its song has)] for the page asked for, and the total."""
    state, cond, where = visible(Track, user_id, us)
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
        like = like_pattern(q)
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
        filters.append(OLD_FORMAT == format)
    if lyrics == "no":
        filters.append(~_has_lyrics(LYRICS_OF["yes"]))
    elif lyrics is not None:
        filters.append(_has_lyrics(LYRICS_OF[lyrics]))
    if covers is not None:
        filters.append(_covers_filter(covers, us.server_id))

    song_artist = func.coalesce(Track.artist_key, sql_cast(Track.artist_rating_key, Text), "")
    song_title = func.coalesce(Track.title_core, sql_cast(Track.rating_key, Text))
    if versions_of is not None:
        of_song = query(song_artist, song_title).where(*where, Track.rating_key == versions_of)
        its = (await db.execute(of_song)).first()
        if its is None:
            return [], 0
        filters = [*filters, song_artist == its[0], song_title == its[1]]
        sort, desc, versions = "year", False, "all"
        then = ()

    # By the artist without who's featured; the album artist's sort name when it's them.
    sort_name = func.lower(func.coalesce(Artist.title_sort, Artist.title))
    alone = func.lower(
        func.trim(
            func.regexp_replace(
                Track.original_title, r"\s*[(\[]?\s*(feat\.?|ft\.?|featuring)\s.*$", "", "i"
            )
        )
    )
    by_artist = case(
        (Track.original_title.is_(None), sort_name),
        (alone == func.lower(func.trim(Artist.title)), sort_name),
        else_=alone,
    )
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
        "format": OLD_FORMAT,
        "size": Track.file_size,
    }
    first = primary[sort]
    further = []
    for key in then:
        column, _, how = key.partition(":")
        further.append((primary[column].desc() if how else primary[column].asc()).nulls_last())
    order = [
        (first.desc() if desc else first.asc()).nulls_last(),
        *further,
        by_artist,
        Album.year.nulls_last(),
        func.lower(Album.title),
        Track.disc.nulls_last(),
        Track.number.nulls_last(),
        Track.rating_key,
    ]
    album_kind = func.lower(_old_release_type())
    various = func.lower(func.btrim(func.coalesce(Artist.title, ""))).in_(sorted(VARIOUS))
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
    if versions == "one":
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
        ranking = await db.execute(select(ranked.c.rk, ranked.c.versions).where(ranked.c.n == 1))
        versions_of_song = dict(ranking.all())
        keys = (
            await db.scalars(
                query(Track.rating_key)
                .where(*where, Track.rating_key.in_(list(versions_of_song) or [-1]))
                .order_by(*order)
                .offset(offset)
                .limit(limit)
            )
        ).all()
        return [(k, versions_of_song[k]) for k in keys], len(versions_of_song)
    total = await db.scalar(query(func.count()).where(*filters)) or 0
    keys = (
        await db.scalars(
            query(Track.rating_key).where(*filters).order_by(*order).offset(offset).limit(limit)
        )
    ).all()
    return [(k, 1) for k in keys], total


async def reference_formats(db: AsyncSession, user_id: int, us: UserServer) -> list[str]:
    state, cond, where = visible(Track, user_id, us)
    rows = await db.execute(
        select(OLD_FORMAT)
        .select_from(Track)
        .join(state, cond)
        .where(*where, OLD_FORMAT.is_not(None))
        .group_by(OLD_FORMAT)
        .order_by(OLD_FORMAT)
    )
    return [f for (f,) in rows.all()]


# --- a library that meets every rule -------------------------------------------------------


class Dice:
    """The same numbers every run, on every Python."""

    def __init__(self, seed: int = 20261205) -> None:
        self.n = seed

    def roll(self, sides: int) -> int:
        self.n = (self.n * 6364136223846793005 + 1442695040888963407) % 2**64
        return (self.n >> 33) % sides

    def pick(self, options: list[Any]) -> Any:
        return options[self.roll(len(options))]


ARTISTS = [  # (key, name, sort name)
    (5001, "The Echoes", "Echoes, The"),
    (5002, "Various Artists", None),
    (5003, " VA ", None),
    (5004, "various", None),
    (5005, "Åsa Lind", "Lind, Åsa"),
    (5006, "beta band", None),
    (5007, "Beta Band", None),  # (the same name but for its capitals)
    (5008, "ZZ Bottom", None),
    (5009, "A-Team", None),
    (5010, "a team", None),
]
# (title, year, format, subformats): every kind, live by its tag, by its title and by a date,
# titles that only look live, no tags at all, two subformats at once.
ALBUMS = [
    ("First Light", 1990, "Album", []),
    ("First Light (Deluxe)", 2010, "Album", []),
    ("Other Light", 1990, "Album", []),
    ("Greatest Hits", 2005, "Album", ["Compilation"]),
    ("Now 1995", 1995, "Album", ["Compilation"]),
    ("Live in Oslo", 1992, "Album", []),
    ("Unplugged", None, "Album", ["Live"]),
    ("Short", 1989, "EP", []),
    ("Angel", 1988, "Single", []),
    ("1994-05-01 Paris", 1994, None, []),
    ("The Film", 2001, "Album", ["Soundtrack"]),
    ("Vinter", 2001, None, []),
    ("Demos", 1987, "Album", ["Demo", "Compilation"]),
    ("Alive and Olive", 1999, "Album", []),
    ("LIVE!", 2003, "EP", []),
    ("No Year", None, "Album", []),
    ("Singles Club", 2015, "Single", ["Compilation"]),
    ("B-Sides", 1996, "EP", ["Compilation"]),
    ("lower case", 1990, "Album", []),
    ("Lower Case", 1990, "Album", []),
]
SONGS = ["Angel", "Tide", "Glass", "Ember", "Echo Park", "A Day", "Zero", "ångström", "Loop"]
SUFFIXES = ["", "", "", " (Live)", " - Live at Vega", " [live]", " (Remastered)", " (Alive Mix)"]
FILES = [".flac", ".flac", ".mp3", ".M4A", ".ogg", "", None, ".weird.name.opus"]


async def build_library(db: AsyncSession, user_id: int, us: UserServer) -> dict[str, Any]:
    """Some 400 tracks in the person's library (and a few they can't see), by the dice."""
    dice, sid = Dice(), us.server_id
    seen = {"last_seen_at": NOW}
    for key, name, sort_name in ARTISTS:
        db.add(
            Artist(
                server_id=sid,
                rating_key=key,
                section_key="3",
                title=name,
                title_sort=sort_name,
                **seen,
            )
        )
    tags = {(t.kind, t.name): t for t in await db.scalars(select(Tag))}  # (the sync's own)
    for kind, tag_names in {
        "format": ["Album", "EP", "Single"],
        "subformat": ["Compilation", "Live", "Soundtrack", "Demo"],
        "genre": ["Folk", "Noise", "Zydeco"],
    }.items():
        for name in tag_names:
            if (kind, name) not in tags:
                tags[(kind, name)] = Tag(server_id=sid, kind=kind, name=name)
                db.add(tags[(kind, name)])
    await db.flush()

    def tagged(key: int, kind: str, name: str) -> None:
        db.add(ItemTag(server_id=sid, rating_key=key, tag_id=tags[(kind, name)].id))

    albums: list[tuple[int, int]] = []  # (album, its artist)
    for n, (title, year, form, subformats) in enumerate(ALBUMS * 2):
        key, artist = 6001 + n, ARTISTS[dice.roll(len(ARTISTS))][0]
        albums.append((key, artist))
        db.add(
            Album(
                server_id=sid,
                rating_key=key,
                section_key="3",
                title=title,
                year=year,
                title_sort=dice.pick([None, None, title[::-1]]),
                artist_rating_key=artist,
                **seen,
            )
        )
        if form:
            tagged(key, "format", form)
        for subformat in subformats:
            tagged(key, "subformat", subformat)
        if dice.roll(3) == 0:
            tagged(key, "genre", dice.pick(["Folk", "Noise", "Zydeco"]))
    for key, _, _ in ARTISTS[:4]:
        tagged(key, "genre", "Folk")

    names = dict((key, name) for key, name, _ in ARTISTS)
    hidden: list[int] = []
    for n in range(420):
        key = 7001 + n
        album, artist = dice.pick(albums)
        if n % 37 == 0:  # no album; or one that isn't there
            album = dice.pick([None, 6999])
        other = dice.pick([None, None, None, "The Echoes", "Guest Star", "beta band"])
        # (Featured artists, as the files name them; with the dice as they were.)
        if other is None and n % 7 == 3:
            other = f"{names[artist]} feat. Guest Star"
        elif other == "The Echoes" and n % 11 == 5:
            other = "The Echoes (featuring Beta Band)"
        title = dice.pick(SONGS) + dice.pick(SUFFIXES)
        file = dice.pick(FILES)
        by = other or names[artist]
        db.add(
            Track(
                server_id=sid,
                rating_key=key,
                title=title,
                **seen,
                section_key="9" if n % 41 == 0 else "3",  # (a library they didn't choose)
                title_sort=dice.pick([None, None, None, title.lower()[::-1]]),
                album_rating_key=album,
                artist_rating_key=None if n % 53 == 0 else artist,
                original_title=other,
                title_norm=title.lower(),
                title_core=None if n % 29 == 0 else core_title(title),
                artist_key=None if n % 31 == 0 else normalise_artist(by),
                disc=dice.pick([None, 1, 1, 2]),
                number=dice.pick([None, 1, 2, 3, 4, 5]),
                duration_ms=dice.pick([None, 180_000, 200_000, 200_000, 421_000]),
                popularity=dice.pick([None, 0, 10, 10, 5000]),
                added_at=dice.pick(
                    [None, NOW, NOW - dt.timedelta(days=400), NOW + dt.timedelta(days=3650)]
                ),
                file_path=None if file is None else f"/music/{by}/{key} {title}{file}",
                file_size=dice.pick([None, 1_000, 30_000_000, 30_000_000]),
            )
        )
        if n % 43 == 0:  # their Plex account can't see it
            hidden.append(key)
            continue
        played = dice.pick([None, None, NOW, NOW - dt.timedelta(days=9)])
        db.add(
            UserItemState(
                user_id=user_id,
                server_id=sid,
                rating_key=key,
                item_type="track",
                section_key="3",
                seen_at=NOW,
                user_rating=dice.pick([None, None, 0, 2, 6, 8, 10]),
                view_count=dice.pick([0, 0, 1, 1, 7]),
                listens=dice.pick([0, 0, 0, 3, 12]),
                last_viewed_at=played,
                last_listened_at=dice.pick([None, None, NOW - dt.timedelta(days=2)]),
            )
        )
        if dice.roll(4) == 0:
            tagged(key, "genre", dice.pick(["Noise", "Zydeco"]))
        if dice.roll(2) == 0:
            db.add(
                MediaFile(
                    server_id=sid,
                    path=f"{key}.flac",
                    size=1,
                    mtime=1.0,
                    rating_key=key,
                    reader=dice.pick([LYRICS_READER, LYRICS_READER, LYRICS_READER - 1]),
                    error=dice.pick([None, None, None, "unreadable"]),
                    lyrics=dice.pick([None, "plain", "synced", "word", "instrumental"]),
                )
            )
    # A song on a compilation whose artist isn't known (so not "various artists": the artist's
    # own compilation, which is listed before the EP it's on too).
    for key, album in ((7901, 6004), (7902, 6008)):
        db.add(
            Track(
                server_id=sid,
                rating_key=key,
                section_key="3",
                title="Lone Song",
                title_norm="lone song",
                title_core="lone song",
                artist_key="lonely",
                album_rating_key=album,
                artist_rating_key=None,
                **seen,
            )
        )
        db.add(
            UserItemState(
                user_id=user_id,
                server_id=sid,
                rating_key=key,
                item_type="track",
                section_key="3",
                seen_at=NOW,
            )
        )
    # Covers: some of beta band's songs are The Echoes' (who are in the library), one is
    # someone's who isn't, and one was looked up and isn't a cover.
    for n, song in enumerate(SONGS[:6]):
        db.add(
            SongCover(
                artist_key=normalise_artist("beta band"),
                title_norm=song.lower(),
                status="original" if n == 5 else "cover",
                original_artist="Nobody Here" if n == 4 else "The Echoes",
                original_title=song,
                original_artist_key=normalise_artist("Nobody Here" if n == 4 else "The Echoes"),
                original_title_norm=song.lower(),
                checked_at=NOW,
            )
        )
    await db.flush()
    # Each album's kind, as the sync keeps it.
    await db.execute(update(Album).where(Album.server_id == sid).values(release_type=RELEASE_TYPE))
    await db.commit()
    return {"hidden": hidden, "tags": {name: tag.id for (_, name), tag in tags.items()}}


SORTS = [
    "title", "artist", "album", "year", "length", "plays", "last_played", "rating", "added",
    "popularity", "format", "size",
]  # fmt: skip


def cases(made: dict[str, Any]) -> list[dict[str, Any]]:
    folk, noise = made["tags"]["Folk"], made["tags"]["Noise"]
    out: list[dict[str, Any]] = []
    for versions in ("one", "all"):
        for sort in SORTS:
            for desc in (False, True):
                out.append({"versions": versions, "sort": sort, "desc": desc, "limit": 200})
        out += [
            {"versions": versions, "limit": 50, "offset": offset}
            for offset in (0, 50, 150, 350, 100_000)
        ]
        for only in (
            {"q": "angel"},
            {"q": "LIVE"},
            {"q": "echoes"},
            {"q": "light"},
            {"q": "100%_"},
            {"q": "nothing has this"},
            {"tag": [folk]},
            {"tag": [noise]},
            {"tag": [folk, noise]},
            {"year_from": 1990},
            {"year_to": 1990},
            {"year_from": 1989, "year_to": 1995, "sort": "year"},
            {"rating": 0},
            {"rating": 3, "sort": "rating", "desc": True},
            {"rating": 5},
            {"played": "yes", "sort": "plays", "desc": True},
            {"played": "no"},
            {"added_days": 30, "sort": "added"},
            {"format": "flac"},
            {"format": "m4a", "sort": "format"},
            {"format": "opus"},
            {"format": "wav"},
            {"lyrics": "yes"},
            {"lyrics": "synced"},
            {"lyrics": "word"},
            {"lyrics": "no"},
            {"covers": "only"},
            {"covers": "none"},
            {"covers": "originals"},
            {"q": "a", "played": "yes", "format": "flac", "year_to": 2005, "sort": "title"},
            {"tag": [folk], "rating": 0, "lyrics": "no", "sort": "album", "desc": True},
            # Sorted further: shift-clicked columns, each its own way.
            {"sort": "year", "then": ["artist"]},
            {"sort": "year", "desc": True, "then": ["plays:desc", "title"]},
            {"sort": "rating", "desc": True, "then": ["added:desc"]},
            {"sort": "format", "then": ["size:desc", "length"]},
            {"sort": "artist", "then": ["year:desc"]},
        ):
            out.append({"versions": versions, "limit": 200, **only})
    # A song's versions: one with many, a hidden one's, one in another library, none.
    for key in (7002, 7003, 7010, 7030, 7059, *made["hidden"][:2], 7001, 300, 999_999):
        out.append({"versions_of": key, "limit": 200})
        out.append({"versions_of": key, "q": "live", "limit": 200})
    return out


async def test_the_page_lists_what_the_earlier_query_did(app: FastAPI, plex: FakePlex) -> None:
    owner, sid = await owner_with_library(app, plex)
    async with get_sessionmaker()() as db:
        user = (await db.scalars(select(User))).one()
        us = (await db.scalars(select(UserServer))).one()
        made = await build_library(db, user.id, us)

        every = await reference(db, user.id, us, versions="all", limit=1000)
        songs = await reference(db, user.id, us, limit=1000)
        # The library is what it's meant to be: tracks they can't see, songs with versions.
        assert 350 < every[1] < 425 and songs[1] < every[1] - 100
        assert max(n for _, n in songs[0]) > 5
        assert (7901, 2) in songs[0]

        url = f"/api/servers/{sid}/library/tracks"
        first = (await owner.get(url)).json()
        assert first["formats"] == await reference_formats(db, user.id, us)
        assert first["formats"] == ["flac", "m4a", "mp3", "ogg", "opus"]
        for params in cases(made):
            resp = await owner.get(url, params=params)
            assert resp.status_code == 200, (params, resp.text)
            page = resp.json()
            expected, total = await reference(
                db,
                user.id,
                us,
                **{
                    **params,
                    "tag": tuple(params.get("tag", ())),
                    "then": tuple(params.get("then", ())),
                },
            )
            got = [(row["rating_key"], row["versions"]) for row in page["items"]]
            assert (got, page["total"]) == (expected, total), params
