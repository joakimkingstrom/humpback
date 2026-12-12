"""Plex's sonic neighbours for tracks, taken along: for a sample of each artist's tracks, the
tracks Plex's sonic analysis says sound nearest, kept by what the tracks are (file, MusicBrainz
ID, names) so they still mean something without Plex.

Not every track is asked about. An artist starts with a few, spread over their albums (and the
ones played most). When those tracks' answers keep bringing tracks not seen before, the artist
sounds varied and more are asked about; when the answers mostly repeat each other, that's
enough. Artists are done a few minutes at a time, so the job never holds the worker for long."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import math
import time
from dataclasses import dataclass

import httpx
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.models import (
    Album,
    Artist,
    PlexSonicTrack,
    PlexTrackHarvest,
    PlexTrackNeighbour,
    SonicScan,
    Track,
    UserItemState,
)
from humpback.errors import LibraryError
from humpback.plex.server import AnyClient, client_for, plex_only
from humpback.sonic import _connection

log = logging.getLogger(__name__)

AT_ONCE = 4
NEIGHBOURS = 40
# Any distance: the 40 nearest come in order, with their distances where Plex gives them, so
# what Plex itself would call close (0.25) can still be told from the rest afterwards.
HOW_FAR = 1.0
# The first tracks asked about: this share of the artist's tracks, and at least this many.
SHARE = 0.08
AT_LEAST = 3
# More are asked about while, on average, over this much of what a track brings is new...
MORE_WHEN = 0.5
# ...up to this share of the artist's tracks.
CEILING = 0.4
# An artist is done again once they have half as many tracks again (and three more).
GROWN = 1.5
# How long one run goes on for before it hands over to the next.
BUDGET = dt.timedelta(minutes=10)


@dataclass(frozen=True)
class Near:
    rating_key: int
    distance: float | None


def spread(items: list[int], count: int) -> list[int]:
    """`count` of the items, evenly spaced through the list (from the middle of each stretch,
    so not always an album's opening track)."""
    if count <= 0:
        return []
    if count >= len(items):
        return list(items)
    return [items[int((i + 0.5) * len(items) / count)] for i in range(count)]


def first_batch(ordered: list[int], favourites: list[int]) -> list[int]:
    """The first tracks to ask about: the most played (up to a third of them), and the rest
    spread over the artist's albums. `ordered` is every track, album by album."""
    size = max(min(AT_LEAST, len(ordered)), math.ceil(len(ordered) * SHARE))
    chosen = favourites[: max(1, size // 3)]
    rest = [k for k in ordered if k not in chosen]
    return chosen + spread(rest, size - len(chosen))


def novelty(answers: list[list[int]], seen: set[int]) -> float | None:
    """How much of what each track brought was new, on average (0: all seen before, 1: all
    new), taking the tracks in order and adding their answers to `seen`. The very first track
    isn't counted (everything is new to it), nor are tracks Plex had nothing for. None when
    that leaves nothing to go by."""
    shares: list[float] = []
    for near in answers:
        if not near:
            continue
        fresh = set(near) - seen
        if seen:
            shares.append(len(fresh) / len(set(near)))
        seen |= fresh
    return sum(shares) / len(shares) if shares else None


async def _ask(client: AnyClient, keys: list[int]) -> list[list[Near]]:
    """Plex's nearest tracks for each of these. A track Plex has nothing for (not analysed)
    gives none; a server that can't be reached raises."""
    sem = asyncio.Semaphore(AT_ONCE)

    async def one(key: int) -> list[Near]:
        async with sem:
            try:
                items = await plex_only(client).nearest(key, limit=NEIGHBOURS, max_distance=HOW_FAR)
            except LibraryError as exc:
                if exc.status == 404:
                    return []
                raise
        near: dict[int, Near] = {}
        for item in items:
            try:
                other = int(item["ratingKey"])
            except KeyError, TypeError, ValueError:
                continue
            if item.get("type") != "track" or other == key or other in near:
                continue
            try:
                distance = float(item["distance"])
            except KeyError, TypeError, ValueError:
                distance = None
            near[other] = Near(other, distance)
        return list(near.values())

    return list(await asyncio.gather(*(one(k) for k in keys)))


async def _artist_tracks(
    db: AsyncSession, library_id: int, artist_key: int, sections: list[str]
) -> tuple[list[int], list[int]]:
    """An artist's tracks album by album (oldest album first), and those anyone has played
    or rated highly, the most played first."""
    rows = (
        await db.execute(
            select(Track.rating_key)
            .outerjoin(
                Album,
                (Album.library_id == Track.library_id)
                & (Album.rating_key == Track.album_rating_key),
            )
            .where(
                Track.library_id == library_id,
                Track.artist_rating_key == artist_key,
                Track.section_key.in_(sections),
            )
            .order_by(
                Album.year.asc().nulls_last(),
                Track.album_rating_key,
                Track.disc.asc().nulls_first(),
                Track.number.asc().nulls_first(),
                Track.rating_key,
            )
        )
    ).scalars()
    ordered = list(rows)
    plays = func.sum(func.greatest(UserItemState.view_count, UserItemState.listens))
    loved = func.max(UserItemState.user_rating)
    favourites = (
        await db.execute(
            select(UserItemState.rating_key)
            .where(
                UserItemState.library_id == library_id,
                UserItemState.item_type == "track",
                UserItemState.rating_key.in_(ordered),
            )
            .group_by(UserItemState.rating_key)
            .having((plays > 0) | (loved >= 8))
            .order_by(plays.desc(), loved.desc().nulls_last(), UserItemState.rating_key)
        )
    ).scalars()
    return ordered, list(favourites)


async def _remember(db: AsyncSession, library_id: int, keys: set[int]) -> dict[int, int]:
    """Note what these tracks are (as the library has them now), and give their rows' ids.
    Tracks the library doesn't have are left out."""
    if not keys:
        return {}
    found = (
        await db.execute(
            select(
                Track.rating_key,
                Track.mbid,
                Track.file_path,
                func.coalesce(Track.original_title, Artist.title),
                Album.title,
                Track.title,
                Track.duration_ms,
            )
            .outerjoin(
                Album,
                (Album.library_id == Track.library_id)
                & (Album.rating_key == Track.album_rating_key),
            )
            .outerjoin(
                Artist,
                (Artist.library_id == Track.library_id)
                & (Artist.rating_key == Track.artist_rating_key),
            )
            .where(Track.library_id == library_id, Track.rating_key.in_(keys))
        )
    ).all()
    rows = [
        {
            "library_id": library_id,
            "rating_key": key,
            "mbid": mbid,
            "file_path": path,
            "artist": artist,
            "album": album,
            "title": title,
            "duration_ms": duration,
        }
        for key, mbid, path, artist, album, title, duration in found
    ]
    ids: dict[int, int] = {}
    for i in range(0, len(rows), 2000):
        new = insert(PlexSonicTrack).values(rows[i : i + 2000])
        kept = new.on_conflict_do_update(
            index_elements=[PlexSonicTrack.library_id, PlexSonicTrack.rating_key],
            set_={
                name: new.excluded[name]
                for name in ("mbid", "file_path", "artist", "album", "title", "duration_ms")
            },
        ).returning(PlexSonicTrack.rating_key, PlexSonicTrack.id)
        ids.update((key, row_id) for key, row_id in await db.execute(kept))
    return ids


async def harvest_artist(
    db: AsyncSession,
    client: AnyClient,
    library_id: int,
    artist_key: int,
    sections: list[str],
) -> tuple[int, int]:
    """Ask about one artist's tracks and keep the answers. Returns how many tracks were asked
    about and how many different neighbours they brought."""
    ordered, favourites = await _artist_tracks(db, library_id, artist_key, sections)
    batch = first_batch(ordered, favourites)
    most = max(len(batch), math.ceil(len(ordered) * CEILING))
    answers: dict[int, list[Near]] = {}
    seen: set[int] = set()
    while batch:
        got = await _ask(client, batch)
        answers.update(zip(batch, got, strict=True))
        new = novelty([[n.rating_key for n in near] for near in got], seen)
        left = [k for k in ordered if k not in answers]
        room = most - len(answers)
        if new is None or new <= MORE_WHEN or room <= 0:
            break
        batch = spread(left, min(len(batch), room))

    ids = await _remember(db, library_id, set(answers) | seen)
    now = dt.datetime.now(dt.UTC)
    asked = [ids[k] for k in answers if k in ids]
    if asked:
        await db.execute(delete(PlexTrackNeighbour).where(PlexTrackNeighbour.track_id.in_(asked)))
        await db.execute(
            update(PlexSonicTrack).where(PlexSonicTrack.id.in_(asked)).values(asked_at=now)
        )
    links = [
        {
            "track_id": ids[key],
            "neighbour_id": ids[n.rating_key],
            "position": position,
            "distance": n.distance,
        }
        for key, near in answers.items()
        if key in ids
        for position, n in enumerate(k for k in near if k.rating_key in ids)
    ]
    for i in range(0, len(links), 5000):
        await db.execute(insert(PlexTrackNeighbour).values(links[i : i + 5000]))
    done = {
        "tracks": len(ordered),
        "asked": len(answers),
        "neighbours": len(seen),
        "harvested_at": now,
    }
    await db.execute(
        insert(PlexTrackHarvest)
        .values(library_id=library_id, artist_rating_key=artist_key, **done)
        .on_conflict_do_update(
            index_elements=[PlexTrackHarvest.library_id, PlexTrackHarvest.artist_rating_key],
            set_=done,
        )
    )
    await db.commit()
    return len(answers), len(seen)


async def due(db: AsyncSession, library_id: int, sections: list[str]) -> list[int]:
    """The artists to ask about: those never done, and those with many more tracks since."""
    counts = (
        await db.execute(
            select(Track.artist_rating_key, func.count())
            .where(
                Track.library_id == library_id,
                Track.section_key.in_(sections),
                Track.artist_rating_key.is_not(None),
            )
            .group_by(Track.artist_rating_key)
        )
    ).all()
    had = dict(
        (
            await db.execute(
                select(PlexTrackHarvest.artist_rating_key, PlexTrackHarvest.tracks).where(
                    PlexTrackHarvest.library_id == library_id
                )
            )
        ).all()
    )
    return sorted(
        key
        for key, count in counts
        if key is not None
        if key not in had or count >= max(had[key] * GROWN, had[key] + AT_LEAST)
    )


async def harvest(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    library_id: int,
    budget: dt.timedelta = BUDGET,
) -> tuple[int, int]:
    """Go through a server's artists that are due, for as long as `budget` allows. Returns
    how many artists were done and how many are left. Nothing is asked of a server whose
    artist scan found no sonic analysis (humpback.sonic)."""
    scanned = await db.get(SonicScan, library_id)
    us = await _connection(db, library_id)
    if us is None or scanned is None or not scanned.links:
        return 0, 0
    sections = list(us.music_section_keys)
    artists = await due(db, library_id, sections)
    client = client_for(settings, http, us)
    until = time.monotonic() + budget.total_seconds()
    done = 0
    for key in artists:
        if time.monotonic() >= until:
            break
        await harvest_artist(db, client, library_id, key, sections)
        done += 1
    return done, len(artists) - done
