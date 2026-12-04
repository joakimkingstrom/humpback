"""Listening stats for the signed-in user."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import and_, func, select

from plekstender.api.deps import DbDep, UserDep
from plekstender.api.routes.auth import load_preferences
from plekstender.api.routes.servers import get_user_server
from plekstender.api.schemas import (
    ActivityPoint,
    CityListensOut,
    CountryListensOut,
    PlaceDetailOut,
    PlacesOut,
    ScrobbledArtistOut,
    ScrobbledChoiceIn,
    ScrobbledChoiceOut,
    SkippedItemOut,
    SkipRateOut,
    SkipsOut,
    StatsActivityOut,
    StatsOverviewOut,
    StatsPeriodOut,
    StatsTotals,
    TopItemOut,
)
from plekstender.db.models import (
    Artist,
    Listen,
    ScrobbledArtistChoice,
    UserItemState,
    UserServer,
)
from plekstender.history import places, stats
from plekstender.history.geo import ATTRIBUTION
from plekstender.history.stats import RANGE_PATTERN, Period, StatsError
from plekstender.worker import enqueue_listen_counts

router = APIRouter(prefix="/api/stats", tags=["stats"])

RangeQuery = Annotated[
    str,
    Query(
        pattern=RANGE_PATTERN,
        description="7d, 30d, 365d, y2024, all, yearago (this week a year ago)",
    ),
]
TzQuery = Annotated[str, Query(max_length=64, description="IANA time zone, e.g. Europe/London")]
TOP_LIMIT = 10


def _period(range_key: str, tz_name: str) -> tuple[Period, ZoneInfo]:
    try:
        tz = stats.zone(tz_name)
        return stats.resolve_period(range_key, tz), tz
    except StatsError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


def _top_out(item: stats.Top) -> TopItemOut:
    return TopItemOut(
        name=item.name,
        artist=item.artist,
        listens=item.listens,
        listening_ms=item.listening_ms,
        previous_rank=item.previous_rank,
        rating_key=item.rating_key,
        thumb=item.thumb,
        track_rating_key=item.track_key,
        artist_rating_key=item.artist_rating_key,
    )


@router.get("/overview", response_model=StatsOverviewOut)
async def overview(
    db: DbDep,
    user: UserDep,
    range: RangeQuery = "30d",
    tz: TzQuery = "UTC",
    server_id: Annotated[int | None, Query(description="Link top items to this server.")] = None,
    by: Annotated[
        stats.TopBy, Query(description="Rank top lists by listens or by time.")
    ] = "listens",
) -> StatsOverviewOut:
    period, zone = _period(range, tz)
    library = await get_user_server(db, user, server_id) if server_id is not None else None

    totals = await stats.totals(db, user.id, period.start, period.end)
    previous = (
        await stats.totals(db, user.id, period.previous_start, period.start)
        if period.previous_start and period.start
        else None
    )
    tops: dict[Literal["artist", "album", "track"], list[stats.Top]] = {}
    for kind in ("artist", "album", "track"):
        items = await stats.top(db, user.id, kind, period.start, period.end, TOP_LIMIT, by)
        if period.previous_start and period.start:
            await stats.previous_ranks(
                db, user.id, kind, period.previous_start, period.start, items, by
            )
        if library is not None:
            await stats.link_library(db, user.id, library.server_id, kind, items)
        tops[kind] = items

    days = await stats.listening_days(db, user.id, zone)
    current, longest = stats.streaks(days, dt.datetime.now(zone).date())
    first = await db.scalar(
        select(func.min(Listen.listened_at)).where(
            Listen.user_id == user.id, Listen.duplicate_of.is_(None)
        )
    )
    return StatsOverviewOut(
        period=StatsPeriodOut(
            key=period.key,
            start=period.start,
            end=period.end,
            previous_start=period.previous_start,
        ),
        totals=StatsTotals(**totals),
        previous=StatsTotals(**previous) if previous else None,
        new_artists=await stats.new_artists(db, user.id, period.start, period.end),
        top_artists=[_top_out(i) for i in tops["artist"]],
        top_albums=[_top_out(i) for i in tops["album"]],
        top_tracks=[_top_out(i) for i in tops["track"]],
        current_streak=current,
        longest_streak=longest,
        first_listen_at=first,
    )


@router.get("/missing-artists", response_model=list[ScrobbledArtistOut])
async def missing_artists(
    db: DbDep,
    user: UserDep,
    server_id: int,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[ScrobbledArtistOut]:
    """The artists you've listened to most (scrobbles included) who aren't in the library."""
    library = await get_user_server(db, user, server_id)
    found = await stats.missing_artists(db, user.id, library.server_id, limit)
    return [
        ScrobbledArtistOut(
            key=a.key, name=a.name, listens=a.listens, last_listened_at=a.last_listened_at
        )
        for a in found
    ]


@router.get("/missing-artists/choices", response_model=list[ScrobbledChoiceOut])
async def scrobbled_choices(db: DbDep, user: UserDep) -> list[ScrobbledChoiceOut]:
    """The artists hidden from Scrobbled, not in your library, and the ones linked to one of
    the library's artists."""
    rows = await db.execute(
        select(ScrobbledArtistChoice, Artist.title)
        .outerjoin(
            Artist,
            and_(
                Artist.server_id == ScrobbledArtistChoice.server_id,
                Artist.rating_key == ScrobbledArtistChoice.rating_key,
            ),
        )
        .where(ScrobbledArtistChoice.user_id == user.id)
        .order_by(ScrobbledArtistChoice.chosen_at.desc())
    )
    # (The server as the app knows it: the user's connection to it.)
    mine = {
        server: own
        for own, server in await db.execute(
            select(UserServer.id, UserServer.server_id).where(UserServer.user_id == user.id)
        )
    }
    out: list[ScrobbledChoiceOut] = []
    for c, title in rows.all():
        out.append(
            ScrobbledChoiceOut(
                key=c.artist_key,
                name=c.name,
                hidden=c.hidden,
                server_id=mine.get(c.server_id) if c.server_id is not None else None,
                rating_key=c.rating_key,
                linked_to=title,
            )
        )
    return out


@router.put("/missing-artists/choices", status_code=status.HTTP_204_NO_CONTENT)
async def choose_scrobbled(body: ScrobbledChoiceIn, db: DbDep, user: UserDep) -> Response:
    """Hide an artist from the list, link them to one of the library's artists (their listens
    count as that artist's from then on), or clear that (back on the list)."""
    found = await db.get(ScrobbledArtistChoice, (user.id, body.key))
    if body.choice == "clear":
        if found is not None:
            await db.delete(found)
    else:
        server_id = rating_key = to_key = None
        if body.choice == "link":
            if body.server_id is None or body.rating_key is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Which artist?")
            us = await get_user_server(db, user, body.server_id)
            artist = await db.scalar(
                select(Artist)
                .join(
                    UserItemState,
                    and_(
                        UserItemState.user_id == user.id,
                        UserItemState.server_id == Artist.server_id,
                        UserItemState.rating_key == Artist.rating_key,
                    ),
                )
                .where(Artist.server_id == us.server_id, Artist.rating_key == body.rating_key)
            )
            if artist is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Artist not found")
            server_id, rating_key, to_key = us.server_id, artist.rating_key, artist.name_key
        values = {
            "name": body.name,
            "hidden": body.choice == "hide",
            "server_id": server_id,
            "rating_key": rating_key,
            "to_key": to_key,
            "chosen_at": dt.datetime.now(dt.UTC),
        }
        if found is None:
            db.add(ScrobbledArtistChoice(user_id=user.id, artist_key=body.key, **values))
        else:
            for k, v in values.items():
                setattr(found, k, v)
    await db.commit()
    # (A link changes whose listens are whose: the counts are worked out again.)
    await enqueue_listen_counts([user.id])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/activity", response_model=StatsActivityOut)
async def activity(
    db: DbDep, user: UserDep, range: RangeQuery = "30d", tz: TzQuery = "UTC"
) -> StatsActivityOut:
    period, zone = _period(range, tz)
    points, grid = await stats.activity(db, user.id, period, zone)
    return StatsActivityOut(
        bucket=period.bucket,
        points=[ActivityPoint(start=d, listens=n) for d, n in points],
        heatmap=grid,
    )


@router.get("/skips", response_model=SkipsOut)
async def skips(
    db: DbDep,
    user: UserDep,
    server_id: int,
    range: RangeQuery = "30d",
    tz: TzQuery = "UTC",
    kind: Literal["artist", "track"] = "track",
) -> SkipsOut:
    """Most skipped songs or artists (needs the session watcher's live data)."""
    period, _ = _period(range, tz)
    us = await get_user_server(db, user, server_id)
    threshold = load_preferences(user).skip_threshold
    found = await stats.skipped(
        db, user.id, us.server_id, kind, period.start, period.end, threshold
    )
    return SkipsOut(
        threshold=threshold,
        watching=await stats.has_sessions(db, user.id),
        items=[SkippedItemOut(**s.__dict__) for s in found],
    )


SKIP_RATE_MIN_PLAYS = 5


@router.get("/skip-rate", response_model=SkipRateOut)
async def skip_rate(
    db: DbDep,
    user: UserDep,
    server_id: int,
    range: RangeQuery = "30d",
    tz: TzQuery = "UTC",
) -> SkipRateOut:
    """The share of Plex plays skipped, and the artists skipped most often relative to how
    much they're played (only artists with a few plays, so one skip isn't 100%)."""
    period, _ = _period(range, tz)
    us = await get_user_server(db, user, server_id)
    threshold = load_preferences(user).skip_threshold
    skips, plays = await stats.skip_totals(
        db, user.id, us.server_id, period.start, period.end, threshold
    )
    artists = await stats.skipped(
        db,
        user.id,
        us.server_id,
        "artist",
        period.start,
        period.end,
        threshold,
        order="rate",
        min_plays=SKIP_RATE_MIN_PLAYS,
    )
    return SkipRateOut(
        threshold=threshold,
        watching=await stats.has_sessions(db, user.id),
        skips=skips,
        plays=plays,
        min_plays=SKIP_RATE_MIN_PLAYS,
        artists=[SkippedItemOut(**a.__dict__) for a in artists],
    )


# --- listens map -------------------------------------------------------------------------

AreaCode = Annotated[str | None, Query(pattern=r"^[A-Za-z]{2}$")]


@router.get("/places", response_model=PlacesOut)
async def places_overview(
    db: DbDep, user: UserDep, range: RangeQuery = "30d", tz: TzQuery = "UTC"
) -> PlacesOut:
    """Listens per country (only plays seen live by the session watcher have a place)."""
    period, _ = _period(range, tz)
    found = await places.countries(db, user.id, period.start, period.end)
    return PlacesOut(
        countries=[
            CountryListensOut(
                country_code=c.country_code,
                continent_code=c.continent_code,
                listens=c.listens,
                listening_ms=c.listening_ms,
            )
            for c in found.countries
        ],
        located=found.located,
        total=found.total,
        attribution=ATTRIBUTION,
    )


@router.get("/places/detail", response_model=PlaceDetailOut)
async def place_detail(
    db: DbDep,
    user: UserDep,
    range: RangeQuery = "30d",
    tz: TzQuery = "UTC",
    continent: AreaCode = None,
    country: AreaCode = None,
    server_id: Annotated[int | None, Query(description="Link top items to this server.")] = None,
) -> PlaceDetailOut:
    """Listens, top artists and songs (and, for a country, its cities) for an area: the
    whole world, a continent or a country."""
    period, _ = _period(range, tz)
    library = await get_user_server(db, user, server_id) if server_id is not None else None
    found = await places.area_detail(
        db, user.id, period.start, period.end, continent=continent, country=country
    )
    if library is not None:
        # Linked to the library, for their pictures and links.
        await stats.link_library(db, user.id, library.server_id, "artist", found.artists)
        await stats.link_library(db, user.id, library.server_id, "track", found.tracks)
    return PlaceDetailOut(
        listens=found.listens,
        listening_ms=found.listening_ms,
        top_artists=[_top_out(i) for i in found.artists],
        top_tracks=[_top_out(i) for i in found.tracks],
        cities=[CityListensOut(name=c.name, listens=c.listens) for c in found.cities],
    )
