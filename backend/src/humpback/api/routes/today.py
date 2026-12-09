"""Play's "Today in music" (plekstender.today): what happened on a day, in your library and in
music, for its widgets (released, births and deaths, number ones, and the rest), each newest
first. The day is the browser's own (its time zone); what isn't fetched yet is asked of the
worker, and the answer says so (`pending`)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import and_, func, select

from plekstender.api.deps import DbDep, UserDep
from plekstender.api.routes.servers import get_user_server
from plekstender.api.schemas import Preferences, TodayLibraryOut, TodayOut, TodayWorldOut
from plekstender.db.models import (
    Album,
    Artist,
    ArtistDay,
    NumberOne,
    TodayCheck,
    TodayPage,
    Track,
    UserServer,
)
from plekstender.library.queries import visible
from plekstender.playlists.imports import Entry, match, split_artists
from plekstender.sync.parse import normalise_artist
from plekstender.today import CHARTS, month_day, on_day

router = APIRouter(prefix="/api/today", tags=["today"])

MOST_LIBRARY = 30  # albums, and as many artists
MOST_FILMS = 5
EVERY_YEARS = 10  # number ones 10, 20, 30... years ago
# A number one is only taken from a list this close before the day (a gap in a list isn't
# filled with whatever came before it).
NUMBER_ONE_REACH = dt.timedelta(days=400)


async def _library(db: DbDep, server_id: int, on: dt.date) -> list[TodayLibraryOut]:
    day = month_day(on)
    found: list[tuple[TodayLibraryOut, int]] = []
    # Albums: Plex gives 1 January when only the year is known, so not on that day.
    if day != "01-01":
        rows = await db.execute(
            select(
                Album.rating_key,
                Album.title,
                Album.title_norm,
                Album.released,
                Album.thumb,
                Album.popularity,
                Album.artist_rating_key,
                Artist.title,
            )
            .outerjoin(
                Artist,
                and_(
                    Artist.server_id == Album.server_id,
                    Artist.rating_key == Album.artist_rating_key,
                ),
            )
            .where(
                Album.server_id == server_id,
                Album.released.is_not(None),
                func.to_char(Album.released, "MM-DD") == day,
                Album.released < on,
            )
            .order_by(Album.released)
        )
        seen: set[tuple[int | None, str]] = set()
        for key, title, norm, released, thumb, pop, artist_key, artist in rows.all():
            if released is None or (artist_key, norm or title) in seen:
                continue  # another edition
            seen.add((artist_key, norm or title))
            years = on.year - released.year
            item = TodayLibraryOut(
                kind="album",
                year=released.year,
                years=years,
                title=title,
                artist=artist,
                rating_key=key,
                artist_key=artist_key,
                thumb=thumb,
            )
            found.append((item, pop or 0))
    artist_rows = await db.execute(
        select(
            Artist.rating_key,
            Artist.title,
            Artist.thumb,
            Artist.popularity,
            ArtistDay.kind,
            ArtistDay.day,
        )
        .join(ArtistDay, ArtistDay.mbid == Artist.mbid)
        .where(Artist.server_id == server_id, ArtistDay.month_day == day, ArtistDay.day < on)
    )
    seen_artists: set[tuple[int, str]] = set()
    for key, name, thumb, pop, kind, when in artist_rows.all():
        if (key, kind) in seen_artists:
            continue
        seen_artists.add((key, kind))
        item = TodayLibraryOut(
            kind=kind,
            year=when.year,
            years=on.year - when.year,
            title=name,
            rating_key=key,
            artist_key=key,
            thumb=thumb,
        )
        found.append((item, pop or 0))
    # The best known of each (albums, artists), newest first.
    out: list[TodayLibraryOut] = []
    for albums in (True, False):
        some = sorted((f for f in found if (f[0].kind == "album") == albums), key=lambda f: -f[1])
        out += sorted((item for item, _ in some[:MOST_LIBRARY]), key=lambda i: i.years)
    return out


async def _number_ones(db: DbDep, charts: Sequence[str], on: dt.date) -> list[TodayWorldOut]:
    out: list[TodayWorldOut] = []
    day = month_day(on)
    year = on.year - EVERY_YEARS
    while year >= min(CHARTS[c].first.year for c in charts):
        target = on_day(day, year)
        for chart in charts:
            if target < CHARTS[chart].first:
                continue
            row = await db.scalar(
                select(NumberOne)
                .where(
                    NumberOne.chart == chart,
                    NumberOne.starts <= target,
                    NumberOne.starts > target - NUMBER_ONE_REACH,
                )
                .order_by(NumberOne.starts.desc())
                .limit(1)
            )
            if row is not None:
                out.append(
                    TodayWorldOut(
                        kind="number_one",
                        year=year,
                        text=row.title,
                        artist=row.artist,
                        chart=chart,
                        link=row.link,
                    )
                )
        year -= EVERY_YEARS
    return out


async def _in_library(
    db: DbDep, user_id: int, us: UserServer, number_ones: list[TodayWorldOut]
) -> None:
    """The number ones in your library: the album each is on, and their artist."""
    if not number_ones:
        return
    entries = [Entry(title=n.text, artists=split_artists(n.artist or "")) for n in number_ones]
    found = await match(db, user_id, us, entries)
    keys = [m.rating_key for m in found if m is not None and m.how == "exact"]
    albums = dict(
        (
            await db.execute(
                select(Track.rating_key, Track.album_rating_key).where(
                    Track.server_id == us.server_id, Track.rating_key.in_(keys)
                )
            )
        ).all()
    )
    names = {k for n in number_ones for k in map(normalise_artist, split_artists(n.artist or ""))}
    state, cond, where = visible(Artist, user_id, us)
    artists = dict(
        (
            await db.execute(
                select(Artist.name_key, Artist.rating_key)
                .join(state, cond)
                .where(*where, Artist.name_key.in_(names))
            )
        ).all()
    )
    for n, m in zip(number_ones, found, strict=True):
        if m is not None and m.how == "exact":
            n.album_key = albums.get(m.rating_key)
        n.artist_key = next(
            (
                artists[k]
                for k in map(normalise_artist, split_artists(n.artist or ""))
                if k in artists
            ),
            None,
        )


@router.get("", response_model=TodayOut)
async def today(
    db: DbDep,
    user: UserDep,
    server_id: int,
    date: Annotated[dt.date | None, Query(description="The browser's day.")] = None,
) -> TodayOut:
    """What happened on this day (the browser's), in your library and in music."""
    us = await get_user_server(db, user, server_id)
    on = date or dt.date.today()
    day = month_day(on)
    prefs = Preferences.model_validate(user.preferences or {})
    charts = [c for c in CHARTS if c in prefs.today_charts]

    events = await db.get(TodayPage, ("events", day))
    films = await db.get(TodayPage, ("films", day))
    films_checked = await db.get(TodayCheck, "films")
    # (This year's lists by the server's clock, as the worker reads them.)
    pages = [f"page:{CHARTS[c].current(dt.date.today().year)}" for c in charts]
    pages_checked = (
        await db.scalar(select(func.count()).where(TodayCheck.key.in_(pages))) or 0 if pages else 0
    )
    pending = events is None or films_checked is None or pages_checked < len(pages)
    if pending:
        from plekstender.worker import enqueue_today_refresh

        await enqueue_today_refresh([day])

    number_ones = await _number_ones(db, charts, on) if charts else []
    await _in_library(db, user.id, us, number_ones)
    return TodayOut(
        day=day,
        library=await _library(db, us.server_id, on),
        number_ones=number_ones,
        events=sorted(
            (
                TodayWorldOut(kind="event", year=e["year"], text=e["text"], link=e.get("link"))
                for e in (events.items if events else [])
                if e["year"] <= on.year
            ),
            key=lambda w: -w.year,
        ),
        # (The best known, newest first.)
        films=sorted(
            (
                TodayWorldOut(kind="film", year=f["year"], text=f["title"], link=f.get("link"))
                for f in (films.items if films else [])[:MOST_FILMS]
                if f["year"] <= on.year
            ),
            key=lambda w: -w.year,
        ),
        charts=charts,
        pending=pending,
    )
