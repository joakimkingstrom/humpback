"""How popular each track is for its artist (humpback.sync.places)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select, text, update

from humpback.db import get_sessionmaker
from humpback.db.models import Album, ArtistCount, Listen, Track, User
from humpback.playlists.builder import Song
from humpback.playlists.hits import add_places, hit, near
from humpback.sync.places import places, recompute_places, scores_of, top_sums, waiting
from tests.fakes import FakePlex
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import _library

SONGS = {"one": 9000, "two": 5000, "three": 4000, "four": 10}
THEIRS = {"one": 90, "two": 80, "three": 70, "four": 60}


def test_places() -> None:
    # Of four songs: the middles of the four quarters, however far apart they are.
    middles = {"one": 87.5, "two": 62.5, "three": 37.5, "four": 12.5}
    assert places(SONGS) == pytest.approx(middles, abs=0.02)
    # Equals share theirs; one alone says nothing.
    assert places({"one": 5, "two": 5}) == {"one": 50, "two": 50}
    assert places({"one": 5}) == {"one": 50}
    assert places({}) == {}


def test_among_everything_they_made() -> None:
    # The library has their B-sides only: the best of them isn't a hit.
    hits = {f"hit {i}": 1000 - i for i in range(10)}
    ours = {"side a": 90, "side b": 80, "side c": 70}
    lastfm = {"side a": 90_000, "side b": 80_000, "side c": 70_000}
    everything = [*hits.values(), *ours.values()]
    out = places(lastfm, ours, everything)
    assert 0 < out["side c"] < out["side b"] < out["side a"] < 25
    # Where the two don't agree on the order, it's halfway.
    turned = places({"side a": 70_000, "side b": 80_000, "side c": 90_000}, ours, everything)
    assert turned["side a"] == turned["side c"] == pytest.approx(out["side b"], abs=0.01)
    # Thousands of titles hardly anybody's heard don't make hits of the rest.
    assert places(lastfm, ours, [*everything, *[3] * 4000]) == out
    # A source that knows few of the songs here doesn't say where they all belong.
    few = places(SONGS, {"one": 5}, [*hits.values(), 5])
    assert (few["two"], few["four"]) == (places(SONGS)["two"], places(SONGS)["four"])


def test_few_listeners_say_little() -> None:
    # (Three people listen to the biggest: halfway to the middle.)
    assert places({"one": 3, "two": 2}) == {"one": 62.5, "two": 37.5}
    assert places({"one": 3000, "two": 2})["one"] == pytest.approx(75, abs=0.1)


def test_what_several_here_listen_to() -> None:
    songs = {f"song {i}": 100_000 - 1000 * i for i in range(50)}
    plain = places(songs)
    # Two of them: that's between them.
    assert places(songs, here={"song 40": 2}) == plain
    # Three raise it a little, and more people more. The others stay where they are.
    three, twenty = (places(songs, here={"song 40": n}) for n in (3, 20))
    assert plain["song 40"] + 5 < three["song 40"] < plain["song 40"] + 15
    assert twenty["song 40"] == pytest.approx((plain["song 40"] + 99) / 2, abs=0.1)
    assert {**three, "song 40": 0} == {**plain, "song 40": 0}
    # It never lowers one: everyone here listens to all of them, and nothing changes at the top.
    assert places(songs, here=dict.fromkeys(songs, 5))["song 0"] == plain["song 0"]
    # Nor is one placed that no source knows.
    assert "other" not in places(songs, here={"other": 9})


def test_each_source_ranks_what_it_knows() -> None:
    # How many listen on each has nothing to do with the other: the order is what counts.
    assert places(SONGS, THEIRS) == pytest.approx(places(SONGS), abs=0.01)
    # A song only one knows goes by that one alone, on the same scale.
    some = {t: n for t, n in SONGS.items() if t != "two"}
    assert places(some, THEIRS) == pytest.approx(places(SONGS), abs=0.01)
    # One that only knows the hits doesn't have the least of them down as unpopular.
    many = {f"song {i}": 1000 - i for i in range(100)}
    only_hits = {f"song {i}": 50 - i for i in range(5)}
    assert places(only_hits, many)["song 4"] > 90
    assert places(many, only_hits)["song 4"] > 90


def test_scores_among_everything() -> None:
    # Two sources, forty times apart for one artist and five for another: the same order.
    counts: dict[str, tuple[int | None, ...]] = {
        f"known {i}": (50_000 - i, 10_000 - i) for i in range(10)
    }
    counts |= {f"little known {i}": (4000 - i, 100 - i) for i in range(10)}
    whose = {k: k.split(" ")[0] for k in [*counts, "new"]}
    out = scores_of(counts, whose)
    assert sorted(out, key=lambda k: -out[k]) == list(counts)
    # One Last.fm has nothing on is among those with as many listeners on the other.
    out = scores_of({**counts, "new": (None, 95)}, whose)
    assert out["little known 9"] < out["new"] < out["little known 0"]
    assert scores_of({"nobody": (None, None)}, {"nobody": 1}) == {}


def test_a_star_listenbrainz_hardly_knows() -> None:
    # Its people don't listen to this one: known to both, they're still where Last.fm has them,
    # and so is the song only ListenBrainz knows.
    counts: dict[str, tuple[int | None, ...]] = {
        f"usual {i}": (60_000 - 1000 * i, 10_000 - 100 * i) for i in range(50)
    }
    star: dict[str, tuple[int | None, ...]] = {
        f"star {i}": (900_000 - i, 4000 - i) for i in range(4)
    }
    counts |= star | {"star new": (None, 4000)}
    out = scores_of(counts, {k: k.split(" ")[0] for k in counts})
    assert min(out[k] for k in star) > max(n for k, n in out.items() if "usual" in k)
    assert out["star new"] > 90


def test_sums_of_the_biggest_songs() -> None:
    songs = [(100, 9), (90, 8), (80, None), (None, 7)]
    assert top_sums(songs, 2) == (190, 17)
    # One that knows a song of four says nothing about the artist.
    assert top_sums([(100, 9), (90, None), (80, None), (70, None)], 10) == (340, None)


def test_near_the_biggest() -> None:
    assert near([50, 4], [100, 5], [10, 10]) == pytest.approx(0.65)
    assert near([None, 4], [100, 5], [10, 10]) == 0.8
    # (Last.fm knows one song in ten: its biggest there may not be theirs.)
    assert near([100, 1], [100, 10], [1, 10]) == 0.1
    assert near([100, None], [100, 10], [1, 10]) == 1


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


@pytest.mark.db
async def test_new_releases(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    _, _, lib = await _library(app, plex, folder)
    today = dt.date(2026, 12, 28)
    async with get_sessionmaker()() as db:
        await db.execute(update(Track).values(popularity=None, duration_ms=200_000))
        await db.execute(
            update(Album).values(released=dt.date(2001, 1, 1), year=2001, release_type="Album")
        )
        track = await db.scalar(
            select(Track).where(Track.library_id == lib).order_by(Track.item_key).limit(1)
        )
        assert track is not None
        album = update(Album).where(Album.item_key == track.album_item_key)
        user_id = await db.scalar(text("SELECT min(user_id) FROM user_item_state"))
        assert user_id is not None

        async def placed() -> Any:
            await recompute_places(db, lib)
            song = Song(
                item_key=track.item_key,
                title="",
                artist_key=None,
                artist=None,
                album=None,
                thumb=None,
                duration_ms=None,
                popularity=0,
                rating=None,
            )
            await add_places(db, user_id, lib, [song], today)
            return song.place

        # Old, and nobody's counted it: nothing to go by.
        assert await placed() is None
        # Out today: placed among its release's songs, whoever has counted them.
        await db.execute(album.values(released=today))
        place = await placed()
        assert place.new.much == 1.0
        assert place.new.place is None
        assert hit(place, 1) > 0
        await db.execute(
            update(Track).where(Track.item_key == track.item_key).values(popularity=100)
        )
        assert (await placed()).new.place == 1
        # Half a year on, half as new; and after a year, not at all.
        await db.execute(album.values(released=today - dt.timedelta(days=183)))
        assert (await placed()).new.much == pytest.approx(0.5, abs=0.01)
        await db.execute(album.values(released=today - dt.timedelta(days=365)))
        assert (await placed()).new is None
        # Only the year's known: from the start of it.
        await db.execute(album.values(released=None, year=2026))
        assert 0 < (await placed()).new.much < 0.05
        # A new compilation is of songs that have been out.
        await db.execute(album.values(released=today, release_type="Compilation"))
        assert (await placed()).new is None


@pytest.mark.db
async def test_scrobbles_of_three_people_here(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    _, _, lib = await _library(app, plex, folder)
    async with get_sessionmaker()() as db:
        tracks = list(
            await db.scalars(select(Track).where(Track.library_id == lib).order_by(Track.item_key))
        )
        theirs = [t for t in tracks if t.artist_item_key == tracks[0].artist_item_key]
        lead = await db.scalar(
            text("SELECT name_key FROM artists WHERE item_key = :a"),
            {"a": theirs[0].artist_item_key},
        )
        for i, t in enumerate(theirs):
            t.duration_ms, t.artist_key, t.popularity = 200_000, lead, 10_000 - i * 1000
            t.title_norm = f"song {i}"
        assert len(theirs) > 1
        last = theirs[-1].item_key
        await db.flush()

        async def place() -> float:
            await recompute_places(db, lib)
            found = await db.scalar(select(Track.place).where(Track.item_key == last))
            assert found is not None
            return found

        async def scrobbles(name: str, times: int) -> None:
            user = User(username=name, plex_token_enc="")
            db.add(user)
            await db.flush()
            for i in range(times):
                db.add(
                    Listen(
                        user_id=user.id,
                        listened_at=dt.datetime(2026, 12, 1, i, tzinfo=dt.UTC),
                        source="own",
                        artist_name="",
                        track_name="",
                        artist_key=lead,
                        track_key=f"song {len(theirs) - 1}",
                    )
                )
            await db.flush()

        before = await place()
        await scrobbles("one", 3)
        await scrobbles("two", 3)
        await scrobbles("three", 1)  # (heard it once: that isn't listening to it)
        assert await place() == before
        await scrobbles("four", 2)
        assert await place() > before
