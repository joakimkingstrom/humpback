"""How popular each track is for its artist (humpback.sync.places)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text, update

from humpback.db import get_sessionmaker
from humpback.db.models import ArtistCount, Track
from humpback.playlists.builder import Song
from humpback.playlists.hits import add_places, hit
from humpback.sync.places import places, recompute_places, waiting
from tests.fakes import FakePlex
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library

SONGS = {"one": 9000, "two": 5000, "three": 4000, "four": 10}


def test_places() -> None:
    # Of four songs: the middles of the four quarters, however far apart they are.
    assert places(SONGS) == {"one": 87.5, "two": 62.5, "three": 37.5, "four": 12.5}
    # Equals share theirs; one alone says nothing.
    assert places({"one": 5, "two": 5}) == {"one": 50, "two": 50}
    assert places({"one": 5}) == {"one": 50}
    assert places({}) == {}


def test_among_everything_they_made() -> None:
    # The library has their B-sides only: the best of them isn't a hit.
    hits = {f"hit {i}": 1000 - i for i in range(10)}
    ours = {"side a": 90, "side b": 80, "side c": 70}
    out = places({"side a": 900, "side b": 800, "side c": 700}, [*hits.items(), *ours.items()])
    assert 0 < out["side c"] < out["side b"] < out["side a"] < 25
    # Ours decides the order, everything only where they belong.
    turned = places({"side a": 700, "side b": 800, "side c": 900}, [*hits.items(), *ours.items()])
    assert (turned["side c"], turned["side a"]) == (out["side a"], out["side c"])
    # Thousands of titles hardly anybody's heard don't make hits of the rest.
    junk = {f"take {i}": 3 for i in range(4000)}
    everything = [*hits.items(), *ours.items(), *junk.items()]
    assert places({"side a": 900, "side b": 800, "side c": 700}, everything) == out
    # A source that knows few of the songs here isn't gone by.
    assert places(SONGS, [*hits.items(), ("one", 5)]) == places(SONGS)


def test_few_listeners_say_little() -> None:
    sure = places(SONGS)
    few = places(SONGS, listeners=3)
    assert few["one"] == 50 + (sure["one"] - 50) / 2
    assert abs(places(SONGS, listeners=3000)["one"] - sure["one"]) < 0.1


@pytest.mark.db
async def test_kept_with_the_tracks(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _, lib = await _library(app, plex, folder)
    async with get_sessionmaker()() as db:
        first = await db.scalar(
            select(Track).where(Track.library_id == lib).order_by(Track.item_key).limit(1)
        )
        assert first is not None
        library_id, artist = first.library_id, first.artist_item_key
        rows: list[Any] = list(
            await db.scalars(
                select(Track)
                .where(Track.library_id == library_id, Track.artist_item_key == artist)
                .order_by(Track.item_key)
            )
        )
        await db.execute(update(Track).values(popularity=None, place=None, duration_ms=200_000))
        await db.commit()
        assert library_id in await waiting(db)
        # Nothing's known: 50 for all, and marked.
        await recompute_places(db, library_id)
        await db.commit()
        got = (
            await db.execute(
                select(Track.place, Track.place_filled).where(Track.library_id == lib).distinct()
            )
        ).all()
        assert [tuple(r) for r in got] == [(50.0, True)]
        assert library_id not in await waiting(db)
        # A number for one: it's counted, and the rest go by it.
        await db.execute(
            update(Track).where(Track.item_key == rows[0].item_key).values(popularity=1000)
        )
        await recompute_places(db, library_id)
        await db.commit()
        filled = await db.scalar(
            select(Track.place_filled).where(Track.item_key == rows[0].item_key)
        )
        assert filled is False
        assert await recompute_places(db, library_id) == 0  # (nothing new)
        # Too short for a radio: none, and it isn't waited for.
        await db.execute(
            update(Track).where(Track.item_key == rows[0].item_key).values(duration_ms=20_000)
        )
        assert await recompute_places(db, library_id) >= 1
        await db.commit()
        assert (
            await db.scalar(select(Track.place).where(Track.item_key == rows[0].item_key)) is None
        )
        assert library_id not in await waiting(db)


@pytest.mark.db
async def test_scale_from_listenbrainz(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, _, lib = await _library(app, plex, folder)
    async with get_sessionmaker()() as db:
        first = await db.scalar(
            select(Track).where(Track.library_id == lib).order_by(Track.item_key).limit(1)
        )
        assert first is not None
        key, library_id = first.item_key, first.library_id
        mbid = "aaaaaaaa-0000-4000-8000-000000000001"
        await db.execute(
            text("UPDATE artists SET mbid = :m WHERE item_key = :a"),
            {"m": mbid, "a": first.artist_item_key},
        )
        lead = await db.scalar(
            text("SELECT name_key FROM artists WHERE item_key = :a"), {"a": first.artist_item_key}
        )
        await db.execute(update(Track).values(popularity=None))
        await db.execute(
            update(Track)
            .where(Track.item_key == key)
            .values(popularity=5000, artist_key=lead, duration_ms=200_000)
        )
        await recompute_places(db, library_id)
        assert await db.scalar(select(Track.place).where(Track.item_key == key)) == 50
        # Now it's known what else they've made: it's the eleventh of eleven.
        titles = {f"hit {i}": 1000 - i for i in range(10)} | {first.title_norm: 100}
        db.add(
            ArtistCount(
                artist_mbid=mbid,
                source="listenbrainz",
                titles=titles,
                checked_at=first.last_seen_at,
            )
        )
        await db.flush()
        await recompute_places(db, library_id)
        place = await db.scalar(select(Track.place).where(Track.item_key == key))
        assert place is not None and place < 10
        # So the popularity dial doesn't take it for a hit, though it's the biggest one here.
        user_id = await db.scalar(text("SELECT min(user_id) FROM user_item_state"))
        assert user_id is not None
        song = Song(
            item_key=key,
            title="",
            artist_key=None,
            artist=None,
            album=None,
            thumb=None,
            duration_ms=None,
            popularity=5000,
            rating=None,
        )
        await add_places(db, user_id, library_id, [song])
        assert song.place is not None and song.place.songs == 1
        assert song.place.place == pytest.approx(1.5 - place / 100)
        assert hit(song.place, 2) < 0.2
