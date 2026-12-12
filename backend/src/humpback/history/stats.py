"""Listening stats over a user's listens (duplicates across sources excluded)."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import ColumnElement, and_, func, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import (
    Album,
    Artist,
    Listen,
    ScrobbledArtistChoice,
    Track,
    UserItemState,
)
from humpback.sync.parse import normalise_artist, normalise_title

# Last.fm listens have no duration; listening time counts them at a typical song length.
ASSUMED_DURATION_MS = 215_000
RANGE_PATTERN = r"^(7d|30d|365d|all|y\d{4}|yearago)$"

Bucket = Literal["day", "week", "month"]


class StatsError(ValueError):
    pass


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise StatsError(f"Unknown time zone {name!r}.") from exc


@dataclass(frozen=True)
class Period:
    key: str
    start: dt.datetime | None  # None = all time
    end: dt.datetime
    previous_start: dt.datetime | None
    bucket: Bucket


def resolve_period(key: str, tz: ZoneInfo, now: dt.datetime | None = None) -> Period:
    """A range key ("7d", "30d", "365d", "y2024", "all", "yearago": this week a year ago,
    the seven days around today's date last year) as times in the user's zone."""
    now = now or dt.datetime.now(dt.UTC)
    local_now = now.astimezone(tz)
    today = dt.datetime.combine(local_now.date(), dt.time(), tz)
    if match := re.fullmatch(r"(\d{1,4})d", key):  # the API allows 7d, 30d and 365d
        days = int(match.group(1))
        start = today - dt.timedelta(days=days - 1)
        bucket: Bucket = "day" if days <= 31 else "week"
        return Period(key, start, now, start - dt.timedelta(days=days), bucket)
    if match := re.fullmatch(r"y(\d{4})", key):
        year = int(match.group(1))
        if not 1990 <= year <= local_now.year:
            raise StatsError(f"No stats for {year}.")
        start = dt.datetime(year, 1, 1, tzinfo=tz)
        end = min(dt.datetime(year + 1, 1, 1, tzinfo=tz), now)
        return Period(key, start, end, dt.datetime(year - 1, 1, 1, tzinfo=tz), "week")
    if key == "all":
        return Period(key, None, now, None, "month")
    if key == "yearago":
        ago = today - dt.timedelta(days=365)
        return Period(key, ago - dt.timedelta(days=3), ago + dt.timedelta(days=4), None, "day")
    raise StatsError(f"Unknown range {key!r}.")


def in_period(
    user_id: int, start: dt.datetime | None, end: dt.datetime
) -> list[ColumnElement[bool]]:
    conditions = [
        Listen.user_id == user_id,
        Listen.duplicate_of.is_(None),
        Listen.listened_at < end,
    ]
    if start is not None:
        conditions.append(Listen.listened_at >= start)
    return conditions


async def totals(
    db: AsyncSession, user_id: int, start: dt.datetime | None, end: dt.datetime
) -> dict[str, int]:
    row = (
        await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(func.coalesce(Listen.duration_ms, ASSUMED_DURATION_MS)), 0),
                func.count(func.distinct(Listen.artist_key)),
                func.count(func.distinct(tuple_(Listen.artist_key, Listen.track_key))),
            ).where(*in_period(user_id, start, end))
        )
    ).one()
    return {"listens": row[0], "listening_ms": int(row[1]), "artists": row[2], "tracks": row[3]}


async def new_artists(
    db: AsyncSession, user_id: int, start: dt.datetime | None, end: dt.datetime
) -> int:
    """Artists first listened to in the period."""
    if start is None:
        return 0
    firsts = (
        select(func.min(Listen.listened_at).label("first"))
        .where(Listen.user_id == user_id, Listen.duplicate_of.is_(None))
        .group_by(Listen.artist_key)
        .subquery()
    )
    return (
        await db.scalar(select(func.count()).where(firsts.c.first >= start, firsts.c.first < end))
        or 0
    )


@dataclass
class Top:
    keys: tuple[str, ...]
    name: str
    artist: str | None
    listens: int
    listening_ms: int = 0
    previous_rank: int | None = None
    rating_key: int | None = None
    thumb: str | None = None
    # Tracks: the song itself (rating_key is its album), and the album's artist.
    track_key: int | None = None
    artist_rating_key: int | None = None


_GROUPS: dict[str, tuple[Any, ...]] = {
    "artist": (Listen.artist_key,),
    "album": (Listen.artist_key, Listen.album_key),
    "track": (Listen.artist_key, Listen.track_key),
}
_NAMES = {"artist": Listen.artist_name, "album": Listen.album_name, "track": Listen.track_name}
TopBy = Literal["listens", "time"]


def listening_time() -> Any:
    """Listening time of a group of listens (unknown lengths count as a typical song)."""
    return func.sum(func.coalesce(Listen.duration_ms, ASSUMED_DURATION_MS))


async def top(
    db: AsyncSession,
    user_id: int,
    kind: Literal["artist", "album", "track"],
    start: dt.datetime | None,
    end: dt.datetime,
    limit: int,
    by: TopBy = "listens",
    where: list[ColumnElement[bool]] | None = None,
) -> list[Top]:
    """Most-played artists, albums or tracks (by listens or by time spent listening),
    named by their most common spelling."""
    group = _GROUPS[kind]
    conditions = [*in_period(user_id, start, end), *(where or [])]
    if kind == "album":
        conditions.append(Listen.album_key.is_not(None))
    listens = func.count().label("listens")
    time = listening_time().label("time")
    first, second = (listens, time) if by == "listens" else (time, listens)
    rows = await db.execute(
        select(
            *group,
            func.mode().within_group(_NAMES[kind]),
            func.mode().within_group(Listen.artist_name),
            listens,
            time,
        )
        .where(*conditions)
        .group_by(*group)
        .order_by(first.desc(), second.desc(), *group)
        .limit(limit)
    )
    out = []
    for row in rows.all():
        keys = tuple(row[: len(group)])
        name, artist, count, ms = row[len(group) :]
        out.append(Top(keys, name, None if kind == "artist" else artist, count, int(ms or 0)))
    return out


async def previous_ranks(
    db: AsyncSession,
    user_id: int,
    kind: Literal["artist", "album", "track"],
    start: dt.datetime,
    end: dt.datetime,
    items: list[Top],
    by: TopBy = "listens",
) -> None:
    """Fill in where each item ranked in the previous period (None: not played then)."""
    if not items:
        return
    group = _GROUPS[kind]
    metric = func.count() if by == "listens" else listening_time()
    counts = (
        select(*group, metric.label("n"))
        .where(*in_period(user_id, start, end))
        .group_by(*group)
        .subquery()
    )
    key_columns = [counts.c[c.key] for c in group]
    ranked = select(
        *key_columns, func.rank().over(order_by=counts.c.n.desc()).label("rank")
    ).subquery()
    wanted = [i.keys for i in items]
    filter_cols = [ranked.c[c.key] for c in group]
    target = (
        filter_cols[0].in_([k[0] for k in wanted])
        if len(group) == 1
        else tuple_(*filter_cols).in_(wanted)
    )
    rows = await db.execute(select(*filter_cols, ranked.c.rank).where(target))
    ranks = {tuple(r[:-1]): int(r[-1]) for r in rows.all()}
    for item in items:
        item.previous_rank = ranks.get(item.keys)


async def link_library(
    db: AsyncSession, user_id: int, library_id: int, kind: str, items: list[Top]
) -> None:
    """Attach the matching library item (and its artwork) where one exists for this user."""
    if not items:
        return
    visible = and_(
        UserItemState.user_id == user_id,
        UserItemState.library_id == library_id,
    )
    if kind == "artist":
        rows = await db.execute(
            select(Artist.rating_key, Artist.title, Artist.thumb)
            .join(
                UserItemState,
                and_(visible, UserItemState.rating_key == Artist.rating_key),
            )
            .where(Artist.library_id == library_id)
        )
        artists = {normalise_artist(t): (k, th) for k, t, th in rows.all()}
        # (An artist scrobbled under another name, linked to the library's one.)
        linked = {
            key: to
            for key, to in await db.execute(
                select(ScrobbledArtistChoice.artist_key, ScrobbledArtistChoice.to_key).where(
                    ScrobbledArtistChoice.user_id == user_id,
                    ScrobbledArtistChoice.to_key.is_not(None),
                )
            )
        }
        for item in items:
            key = item.keys[0]
            hit = artists.get(key) or artists.get(linked.get(key) or "")
            item.rating_key, item.thumb = hit if hit else (None, None)
        return
    album_artist = Artist.__table__.alias("album_artist")
    if kind == "album":
        album_rows = await db.execute(
            select(Album.rating_key, Album.title, album_artist.c.title, Album.thumb)
            .join(
                UserItemState,
                and_(visible, UserItemState.rating_key == Album.rating_key),
            )
            .outerjoin(
                album_artist,
                and_(
                    album_artist.c.library_id == Album.library_id,
                    album_artist.c.rating_key == Album.artist_rating_key,
                ),
            )
            .where(Album.library_id == library_id)
        )
        albums: dict[tuple[str, ...], tuple[int, str | None]] = {}
        for key, title, artist, thumb in album_rows.all():
            albums.setdefault(
                (normalise_artist(artist or ""), normalise_title(title)), (key, thumb)
            )
        for item in items:
            item.rating_key, item.thumb = albums.get(item.keys, (None, None))
        return
    # Tracks: only look at tracks with the wanted titles; link to their album.
    track_rows = await db.execute(
        select(
            Track.title_norm,
            Track.original_title,
            album_artist.c.title,
            Track.album_rating_key,
            Album.thumb,
            Track.rating_key,
            Track.artist_rating_key,
        )
        .join(UserItemState, and_(visible, UserItemState.rating_key == Track.rating_key))
        .outerjoin(
            Album,
            and_(Album.library_id == Track.library_id, Album.rating_key == Track.album_rating_key),
        )
        .outerjoin(
            album_artist,
            and_(
                album_artist.c.library_id == Track.library_id,
                album_artist.c.rating_key == Track.artist_rating_key,
            ),
        )
        .where(Track.library_id == library_id, Track.title_norm.in_({i.keys[1] for i in items}))
        .order_by(Track.album_rating_key)
    )
    tracks: dict[tuple[str, ...], tuple[int | None, str | None, int, int | None]] = {}
    for title_norm, original, artist, album_key, thumb, key, artist_key in track_rows.all():
        for name in (original, artist):
            if name:
                tracks.setdefault(
                    (normalise_artist(name), title_norm), (album_key, thumb, key, artist_key)
                )
    for item in items:
        found = tracks.get(item.keys)
        if found:
            item.rating_key, item.thumb, item.track_key, item.artist_rating_key = found


async def listening_days(db: AsyncSession, user_id: int, tz: ZoneInfo) -> list[dt.date]:
    rows = await db.scalars(
        select(func.distinct(func.date(func.timezone(tz.key, Listen.listened_at)))).where(
            Listen.user_id == user_id, Listen.duplicate_of.is_(None)
        )
    )
    return sorted(rows)


def streaks(days: Iterable[dt.date], today: dt.date) -> tuple[int, int]:
    """(current, longest) runs of consecutive listening days. Current counts up to today,
    or yesterday if nothing has been played yet today."""
    longest = run = 0
    previous: dt.date | None = None
    for day in sorted(days):
        run = run + 1 if previous is not None and day - previous == dt.timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    current = run if previous is not None and (today - previous).days <= 1 else 0
    return current, longest


async def activity(
    db: AsyncSession, user_id: int, period: Period, tz: ZoneInfo
) -> tuple[list[tuple[dt.date, int]], list[list[int]]]:
    """Listens per bucket (zeros included) and a weekday x hour grid (Monday first)."""
    local = func.timezone(tz.key, Listen.listened_at)
    bucket = func.date_trunc(period.bucket, local)
    conditions = in_period(user_id, period.start, period.end)
    rows = await db.execute(
        select(bucket, func.count()).where(*conditions).group_by(bucket).order_by(bucket)
    )
    counts = {r[0].date(): r[1] for r in rows.all()}
    grid = [[0] * 24 for _ in range(7)]
    cells = await db.execute(
        select(
            func.extract("isodow", local).label("dow"),
            func.extract("hour", local).label("hour"),
            func.count(),
        )
        .where(*conditions)
        .group_by(text("dow"), text("hour"))
    )
    for dow, hour, n in cells.all():
        grid[int(dow) - 1][int(hour)] = n

    first = period.start.astimezone(tz).date() if period.start else min(counts, default=None)
    if first is None:
        return [], grid
    last = period.end.astimezone(tz).date()
    points = []
    cursor = _truncate(first, period.bucket)
    while cursor <= last:
        points.append((cursor, counts.get(cursor, 0)))
        cursor = _next(cursor, period.bucket)
    return points, grid


def _truncate(day: dt.date, bucket: Bucket) -> dt.date:
    if bucket == "week":
        return day - dt.timedelta(days=day.weekday())
    if bucket == "month":
        return day.replace(day=1)
    return day


def _next(day: dt.date, bucket: Bucket) -> dt.date:
    if bucket == "day":
        return day + dt.timedelta(days=1)
    if bucket == "week":
        return day + dt.timedelta(days=7)
    return (day.replace(day=28) + dt.timedelta(days=4)).replace(day=1)


@dataclass
class ItemListens:
    listens: int
    first_at: dt.datetime | None
    last_at: dt.datetime | None
    years: list[tuple[int, int]]
    songs: list[tuple[str, int]]
    by_track_key: dict[str, int]
    artist_keys: list[str] = field(default_factory=list)
    album_key: str | None = None


async def item_listens(
    db: AsyncSession,
    user_id: int,
    tz: ZoneInfo,
    artist_keys: set[str],
    album_key: str | None = None,
) -> ItemListens:
    """A user's listens of one artist (or one of their albums), matched by normalised names."""
    conditions = [
        Listen.user_id == user_id,
        Listen.duplicate_of.is_(None),
        Listen.artist_key.in_(artist_keys),
    ]
    if album_key is not None:
        conditions.append(Listen.album_key == album_key)
    total, first, last = (
        await db.execute(
            select(func.count(), func.min(Listen.listened_at), func.max(Listen.listened_at)).where(
                *conditions
            )
        )
    ).one()
    if not total:
        return ItemListens(0, None, None, [], [], {}, sorted(artist_keys), album_key)

    year = func.extract("year", func.timezone(tz.key, Listen.listened_at))
    per_year = dict(
        (int(y), n)
        for y, n in (
            await db.execute(select(year, func.count()).where(*conditions).group_by(year))
        ).all()
    )
    years = [(y, per_year.get(y, 0)) for y in range(min(per_year), max(per_year) + 1)]

    count = func.count().label("n")
    tracks = (
        await db.execute(
            select(Listen.track_key, func.mode().within_group(Listen.track_name), count)
            .where(*conditions)
            .group_by(Listen.track_key)
            .order_by(count.desc(), Listen.track_key)
        )
    ).all()
    return ItemListens(
        listens=total,
        first_at=first,
        last_at=last,
        years=years,
        songs=[(name, n) for _, name, n in tracks[:10]],
        by_track_key={key: n for key, _, n in tracks},
        artist_keys=sorted(artist_keys),
        album_key=album_key,
    )


@dataclass
class Skipped:
    rating_key: int
    name: str
    artist: str | None
    thumb: str | None
    skips: int
    plays: int


_SKIP_GROUPS = {
    "track": ("t.rating_key", "t.title", "coalesce(t.original_title, ar.title)", "al.thumb"),
    "artist": ("ar.rating_key", "ar.title", "NULL", "ar.thumb"),
}


# A short play is a skip only when another track started on the same player right after it
# stopped: pausing, or stopping with nothing after, isn't one. The player says where it is
# every quarter of a minute, so a play is last seen up to that long before it really stopped.
SKIP_GAP = dt.timedelta(seconds=30)
# A play nothing followed is over once the player has said nothing of it for this long.
QUIET = dt.timedelta(minutes=2)


# Each play noted as it played, and whether it was a skip: less than `threshold` percent of
# the track heard, and another track started straight after (within SKIP_GAP, same player).
_SKIP_PLAYS = """
    WITH plays AS (
        SELECT ps.rating_key,
               ps.max_offset_ms * 100 < ps.duration_ms * :threshold AND EXISTS (
                   SELECT 1 FROM play_sessions nx
                   WHERE nx.user_id = ps.user_id AND nx.id <> ps.id
                     AND nx.rating_key <> ps.rating_key
                     AND nx.client IS NOT DISTINCT FROM ps.client
                     AND nx.started_at BETWEEN ps.ended_at - interval '10 seconds'
                                           AND ps.ended_at + :gap
               ) AS skipped
        FROM play_sessions ps
        WHERE ps.user_id = :user_id AND ps.library_id = :library_id
          AND (ps.ended_at IS NOT NULL OR ps.last_seen_at < now() - :quiet)
          AND ps.duration_ms > 0
          AND ps.started_at < :end
          AND (CAST(:start AS timestamptz) IS NULL OR ps.started_at >= :start)
    )
"""

_SKIP_ORDER = {
    "skips": "skips DESC, plays DESC",
    "rate": "count(*) FILTER (WHERE p.skipped)::float / count(*) DESC, skips DESC",
}


async def skipped(
    db: AsyncSession,
    user_id: int,
    library_id: int,
    kind: Literal["artist", "track"],
    start: dt.datetime | None,
    end: dt.datetime,
    threshold: int,
    limit: int = 10,
    order: Literal["skips", "rate"] = "skips",
    min_plays: int = 1,
) -> list[Skipped]:
    """Most skipped tracks / artists, from the plays noted as they played: by number of skips,
    or by the share of their plays skipped (`order="rate"`, with at least `min_plays`)."""
    key, name, artist, thumb = _SKIP_GROUPS[kind]
    query = text(
        f"""{_SKIP_PLAYS}
        SELECT {key} AS rating_key, min({name}) AS name, min({artist}) AS artist,
               min({thumb}) AS thumb,
               count(*) FILTER (WHERE p.skipped) AS skips,
               count(*) AS plays
        FROM plays p
        JOIN tracks t ON t.library_id = :library_id AND t.rating_key = p.rating_key
        LEFT JOIN albums al ON al.library_id = t.library_id AND al.rating_key = t.album_rating_key
        LEFT JOIN artists ar ON ar.library_id = t.library_id AND ar.rating_key = t.artist_rating_key
        WHERE {key} IS NOT NULL
        GROUP BY {key}
        HAVING count(*) FILTER (WHERE p.skipped) > 0 AND count(*) >= :min_plays
        ORDER BY {_SKIP_ORDER[order]}, min({name})
        LIMIT :limit
        """  # noqa: S608 - constant SQL fragments
    )
    rows = await db.execute(
        query,
        _skip_params(user_id, library_id, start, end, threshold)
        | {"limit": limit, "min_plays": min_plays},
    )
    return [Skipped(r.rating_key, r.name, r.artist, r.thumb, r.skips, r.plays) for r in rows.all()]


async def skip_totals(
    db: AsyncSession,
    user_id: int,
    library_id: int,
    start: dt.datetime | None,
    end: dt.datetime,
    threshold: int,
) -> tuple[int, int]:
    """(skips, plays) among the plays noted as they played in the period."""
    totals = f"{_SKIP_PLAYS} SELECT count(*) FILTER (WHERE skipped), count(*) FROM plays"  # noqa: S608
    row = (
        await db.execute(
            text(totals),
            _skip_params(user_id, library_id, start, end, threshold),
        )
    ).one()
    return row[0], row[1]


def _skip_params(
    user_id: int, library_id: int, start: dt.datetime | None, end: dt.datetime, threshold: int
) -> dict[str, object]:
    return {
        "user_id": user_id,
        "library_id": library_id,
        "start": start,
        "end": end,
        "threshold": threshold,
        "gap": SKIP_GAP,
        "quiet": QUIET,
    }


async def has_sessions(db: AsyncSession, user_id: int) -> bool:
    return bool(
        await db.scalar(
            text("SELECT EXISTS (SELECT 1 FROM play_sessions WHERE user_id = :u)"), {"u": user_id}
        )
    )


@dataclass
class MissingArtist:
    key: str
    name: str
    listens: int
    last_listened_at: dt.datetime


# A credit with someone else ("Elvis Presley with Carrie Underwood", "X feat. Y", "X, Y"): the
# first artist's. (Not "and": "Florence and the Machine" isn't Florence's.)
_WITH = re.compile(r"\s+(?:feat\.?|ft\.?|featuring|with|vs\.?)\s+|,\s*")


async def missing_artists(
    db: AsyncSession, user_id: int, library_id: int, limit: int
) -> list[MissingArtist]:
    """The artists the user's history has most listens of (Plex plays and imported Last.fm and
    ListenBrainz scrobbles) that aren't in the library they can see: not by name, nor as the
    first of a credit with someone else ("X with Y")."""
    names = await db.scalars(
        select(Artist.title)
        .join(
            UserItemState,
            and_(
                UserItemState.user_id == user_id,
                UserItemState.library_id == library_id,
                UserItemState.rating_key == Artist.rating_key,
            ),
        )
        .where(Artist.library_id == library_id)
    )
    have = {normalise_artist(n) for n in names}
    # (Not the ones hidden from the list, nor linked to one of the library's artists.)
    chosen = set(
        await db.scalars(
            select(ScrobbledArtistChoice.artist_key).where(ScrobbledArtistChoice.user_id == user_id)
        )
    )
    rows = await db.execute(
        select(
            Listen.artist_key,
            func.mode().within_group(Listen.artist_name),
            func.count(),
            func.max(Listen.listened_at),
        )
        .where(Listen.user_id == user_id, Listen.duplicate_of.is_(None))
        .group_by(Listen.artist_key)
        .order_by(func.count().desc(), Listen.artist_key)
    )
    out: list[MissingArtist] = []
    for key, name, listens, last in rows.all():
        if not key or key in have or key in chosen or _WITH.split(key, maxsplit=1)[0] in have:
            continue
        out.append(MissingArtist(key=key, name=name, listens=listens, last_listened_at=last))
        if len(out) >= limit:
            break
    return out
