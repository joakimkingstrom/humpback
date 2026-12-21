"""Looking back over the whole history: on this day, taste over time, and rediscover."""

from __future__ import annotations

import datetime as dt
from dataclasses import asdict
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, status

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas import (
    DayArtistOut,
    DayGigOut,
    DayTrackOut,
    DayYearOut,
    OnThisDayOut,
    RediscoverListOut,
    RediscoverOut,
    RediscoverSongOut,
    ShareOut,
    TasteOut,
)
from humpback.history import insights
from humpback.history.stats import StatsError, zone
from humpback.ratings import scale as rating_scale

router = APIRouter(prefix="/api/stats", tags=["stats"])

TzQuery = Annotated[str, Query(max_length=64, description="IANA time zone, e.g. Europe/London")]


def _zone(name: str) -> ZoneInfo:
    try:
        return zone(name)
    except StatsError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.get("/on-this-day", response_model=OnThisDayOut)
async def on_this_day(
    db: DbDep, user: UserDep, tz: TzQuery = "UTC", library_id: int | None = None
) -> OnThisDayOut:
    """What you played on today's date in earlier years (artists linked to `library_id`)."""
    tzinfo = _zone(tz)
    library = (await get_connection(db, user, library_id)).library_id if library_id else None
    today = dt.datetime.now(tzinfo).date()
    years = {y.year: y for y in await insights.on_this_day(db, user.id, library, tzinfo, today)}
    # The gigs that day, also in years with nothing played.
    for year, gigs in (await insights.gigs_on_this_day(db, user.id, today)).items():
        years.setdefault(year, insights.DayYear(year=year, listens=0, artists=[], tracks=[]))
        years[year].gigs = gigs
    return OnThisDayOut(
        date=today,
        years=[
            DayYearOut(
                year=y.year,
                listens=y.listens,
                artists=[DayArtistOut(**asdict(a)) for a in y.artists],
                tracks=[DayTrackOut(**asdict(t)) for t in y.tracks],
                album=y.album,
                album_item_key=y.album_item_key,
                album_thumb=y.album_thumb,
                gigs=[DayGigOut(**asdict(g)) for g in y.gigs],
            )
            for y in sorted(years.values(), key=lambda y: -y.year)
        ],
    )


@router.get("/taste", response_model=TasteOut)
async def taste(
    db: DbDep,
    user: UserDep,
    library_id: int,
    tz: TzQuery = "UTC",
    kind: insights.TagKind = "genre",
) -> TasteOut:
    """Your genres (or styles, or moods: the artists') and the decades your music is
    from, per year you listened. The `genres` fields hold whichever kind was asked for."""
    tzinfo = _zone(tz)
    conn = await get_connection(db, user, library_id)
    found = await insights.taste(db, user.id, conn.library_id, tzinfo, tag_kind=kind)
    return TasteOut(
        years=found.years,
        listens=found.listens,
        genres=[ShareOut(name=g.name, shares=g.shares) for g in found.genres],
        genre_matched=found.genre_matched,
        decades=[ShareOut(name=d.name, shares=d.shares) for d in found.decades],
        decade_matched=found.decade_matched,
        median_release=found.median_release,
    )


@router.get("/rediscover", response_model=RediscoverOut)
async def rediscover(
    db: DbDep, user: UserDep, library_id: int, include_hidden: bool = False
) -> RediscoverOut:
    """Songs whose ratings and plays disagree: loved but forgotten or hardly played, and
    played a lot but rated low. Songs you've hidden only with `include_hidden`."""
    conn = await get_connection(db, user, library_id)
    sections = list(conn.music_section_keys)
    lists: dict[str, RediscoverListOut] = {}
    kinds: tuple[insights.RediscoverKind, ...] = ("forgotten", "unplayed", "disliked")
    scale = rating_scale.of(user.preferences)
    for kind in kinds:
        songs, total = await insights.rediscover(
            db, user.id, conn.library_id, sections, kind, include_hidden=include_hidden
        )
        lists[kind] = RediscoverListOut(
            total=total, items=[RediscoverSongOut(**asdict(s)) for s in songs]
        )
    return RediscoverOut(
        forgotten=lists["forgotten"],
        unplayed=lists["unplayed"],
        disliked=lists["disliked"],
        loved=int(scale.loved_at(insights.LOVED)),
        disliked_below=int(scale.disliked_at(insights.DISLIKED)),
        forgotten_days=insights.FORGOTTEN_AFTER.days,
        hardly_played=insights.HARDLY_PLAYED,
        played_a_lot=insights.PLAYED_A_LOT,
    )


@router.put("/rediscover/hidden/{item_key}", status_code=status.HTTP_204_NO_CONTENT)
async def hide_song(db: DbDep, user: UserDep, library_id: int, item_key: int) -> None:
    """Hide a song from Rediscover (and the forgotten favourites playlist)."""
    conn = await get_connection(db, user, library_id)
    await insights.hide_song(db, user.id, conn.library_id, item_key, hide=True)
    await db.commit()


@router.delete("/rediscover/hidden/{item_key}", status_code=status.HTTP_204_NO_CONTENT)
async def show_song(db: DbDep, user: UserDep, library_id: int, item_key: int) -> None:
    """Show a hidden song in Rediscover again (whichever release of it was hidden)."""
    conn = await get_connection(db, user, library_id)
    await insights.hide_song(db, user.id, conn.library_id, item_key, hide=False)
    await db.commit()
