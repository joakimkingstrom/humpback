"""Plex's nearest tracks, taken along for a sample of each artist's tracks: few for an artist
whose tracks all sound alike, more for one whose answers keep changing."""

from __future__ import annotations

import datetime as dt

import httpx
from fastapi import FastAPI
from sqlalchemy import func, select, text

from humpback import sonic, sonic_tracks
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from humpback.db.models import PlexSonicTrack, PlexTrackHarvest, PlexTrackNeighbour
from humpback.sonic_tracks import first_batch, novelty, spread
from tests.fakes import FakePlex, _track
from tests.test_sync import owner_with_library

MORE = range(400, 430)  # thirty more Radiohead tracks, on OK Computer


def test_spread_is_even_and_not_the_first() -> None:
    assert spread(list(range(10)), 2) == [2, 7]
    assert spread(list(range(100)), 4) == [12, 37, 62, 87]
    assert spread([1, 2], 5) == [1, 2]
    assert spread([1, 2], 0) == []


def test_first_batch_sizes() -> None:
    assert first_batch([1], []) == [1]
    assert first_batch([1, 2], []) == [1, 2]
    assert len(first_batch(list(range(10)), [])) == 3
    assert len(first_batch(list(range(200)), [])) == 16
    # The most played go in first, up to a third; the rest come from the other tracks.
    batch = first_batch(list(range(200)), [150, 3, 77, 9, 10, 11, 12])
    assert batch[:5] == [150, 3, 77, 9, 10]
    assert len(batch) == len(set(batch)) == 16
    assert first_batch([1, 2, 3, 4], [4]) == [4, 1, 3]


def test_novelty() -> None:
    # The same answers every time: nothing new after the first.
    assert novelty([[1, 2], [1, 2], [2, 1]], set()) == 0
    # Different every time: all new.
    assert novelty([[1, 2], [3, 4], [5, 6]], set()) == 1
    # Half new; tracks with no answer aren't counted.
    seen = {1, 2}
    assert novelty([[1, 3], []], seen) == 0.5
    assert seen == {1, 2, 3}
    # Nothing to go by.
    assert novelty([[1, 2]], set()) is None
    assert novelty([[], []], set()) is None


async def _library(app: FastAPI, plex: FakePlex) -> int:
    for key in MORE:
        plex.library.items[key] = _track(key, f"Song {key}", 200, 100, key - 380, 1) | {
            "grandparentTitle": "Radiohead"
        }
    await owner_with_library(app, plex)
    async with get_sessionmaker()() as db:
        library_id = await db.scalar(text("SELECT library_id FROM library_connections LIMIT 1"))
    assert isinstance(library_id, int)
    return library_id


async def _harvest(library_id: int) -> tuple[int, int]:
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        return await sonic_tracks.harvest(db, http, get_settings(), library_id)


async def _asked(library_id: int) -> dict[int, int]:
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            select(PlexTrackHarvest.artist_rating_key, PlexTrackHarvest.asked).where(
                PlexTrackHarvest.library_id == library_id
            )
        )
        return {key: asked for key, asked in rows}


async def test_nothing_without_sonic_analysis(app: FastAPI, plex: FakePlex) -> None:
    library_id = await _library(app, plex)
    plex.library.requests.clear()
    assert await _harvest(library_id) == (0, 0)
    # The artist scan found nothing either: still nothing is asked.
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        await sonic.scan(db, http, get_settings(), library_id)
    assert await _harvest(library_id) == (0, 0)
    assert await _asked(library_id) == {}


async def test_a_few_tracks_when_they_all_sound_alike(app: FastAPI, plex: FakePlex) -> None:
    library_id = await _library(app, plex)
    radiohead = [300, 301, 302, 303, *MORE]
    plex.library.nearest = {101: [102]} | {k: [304, 305, 300] for k in radiohead}
    plex.library.nearest[304] = [300, 301]
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        await sonic.scan(db, http, get_settings(), library_id)
    assert await _harvest(library_id) == (3, 0)
    # Radiohead's 34 tracks: three asked about, and that was enough.
    assert await _asked(library_id) == {100: 3, 101: 1, 102: 1}

    async with get_sessionmaker()() as db:
        glory_box = (
            await db.execute(select(PlexSonicTrack).where(PlexSonicTrack.rating_key == 304))
        ).scalar_one()
        # Kept by what it is, not only by Plex's key.
        assert (glory_box.artist, glory_box.album, glory_box.title) == (
            "Portishead",
            "Dummy",
            "Glory Box",
        )
        assert glory_box.asked_at is not None
        near = (
            await db.execute(
                select(PlexSonicTrack.rating_key, PlexTrackNeighbour.distance)
                .join(PlexTrackNeighbour, PlexTrackNeighbour.neighbour_id == PlexSonicTrack.id)
                .where(PlexTrackNeighbour.track_id == glory_box.id)
                .order_by(PlexTrackNeighbour.position)
            )
        ).all()
        assert [tuple(row) for row in near] == [(300, 0.05), (301, 0.1)]
        # A Radiohead track that was only ever an answer: known, never asked about.
        answer = (
            await db.execute(select(PlexSonicTrack).where(PlexSonicTrack.rating_key == 301))
        ).scalar_one()
        assert answer.asked_at is None
        assert answer.file_path
        # A track is never its own neighbour.
        own = await db.scalar(
            select(func.count())
            .select_from(PlexTrackNeighbour)
            .where(PlexTrackNeighbour.track_id == PlexTrackNeighbour.neighbour_id)
        )
        assert own == 0

    # Done: nothing more is asked, until an artist has many more tracks.
    plex.library.requests.clear()
    assert await _harvest(library_id) == (0, 0)
    assert not [r for r in plex.library.requests if "nearest" in str(r)]


async def test_more_tracks_when_the_answers_keep_changing(app: FastAPI, plex: FakePlex) -> None:
    library_id = await _library(app, plex)
    radiohead = [300, 301, 302, 303, *MORE]
    # Every track's nearest are two others no other track is given.
    plex.library.nearest = {101: [102]} | {
        k: [radiohead[(i * 2 + 1) % 34], radiohead[(i * 2 + 2) % 34]]
        for i, k in enumerate(radiohead)
    }
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        await sonic.scan(db, http, get_settings(), library_id)
    assert await _harvest(library_id) == (3, 0)
    # Up to the ceiling: 40% of 34 tracks.
    assert (await _asked(library_id))[100] == 14


async def test_it_stops_when_its_time_is_up(app: FastAPI, plex: FakePlex) -> None:
    library_id = await _library(app, plex)
    plex.library.nearest = {101: [102], 304: [300]}
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        await sonic.scan(db, http, get_settings(), library_id)
        assert await sonic_tracks.harvest(
            db, http, get_settings(), library_id, budget=dt.timedelta(0)
        ) == (0, 3)
    assert await _harvest(library_id) == (3, 0)
