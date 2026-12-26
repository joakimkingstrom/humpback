"""The listening tests for our own sonic analysis: "which follows better?" (Plex's pick
against ours, blind) and "which is heavier?" (which teaches the soft-to-heavy dial)."""

from __future__ import annotations

import itertools
import random
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from humpback import (
    sonic,
    sonic_dials,
    sonic_file,
    sonic_own,
    sonic_rounds,
    sonic_tracks,
    work_pool,
)
from humpback.config import get_settings
from humpback.db import get_sessionmaker
from tests.fakes import CSRF, FakePlex
from tests.own import connection, owner_with_own_library, signed_in
from tests.test_sonic_file import SOUNDS, _folder, results_file
from tests.test_sync import owner_with_library, run_queued_syncs


async def post(client: httpx.AsyncClient, url: str, **more: Any) -> httpx.Response:
    return await client.post(url, headers=CSRF, **more)


async def _analysed(plex: FakePlex, tmp_path: Path, nearest: dict[int, list[int]]) -> int:
    """The library analysed (Secret Song sounding just like Paranoid Android), and Plex
    asked for these tracks' nearest."""
    library_id = await _folder()
    path = tmp_path / "sonic.db"
    results_file(path, SOUNDS | {305: [1, 0, 0, 0]})
    plex.library.nearest = {101: [102], **nearest}
    async with get_sessionmaker()() as db, httpx.AsyncClient() as http:
        assert await sonic_file.read(db, path, get_settings().data_dir) == {library_id: 5}
        await sonic.scan(db, http, get_settings(), library_id)
        await sonic_tracks.harvest(db, http, get_settings(), library_id)
    return library_id


async def test_which_follows_better(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    owner, sid = await owner_with_library(app, plex)
    url = f"/api/libraries/{sid}/sonic/follow"
    assert (await post(owner, f"{url}/next")).json() is None  # nothing analysed yet
    assert (await owner.get(url)).json() == []

    # Plex: after Paranoid Android come Karma Police (the same artist: no pick) and Glory
    # Box. Ours: Secret Song, then Glory Box.
    await _analysed(plex, tmp_path, {300: [301, 304]})
    found = (await post(owner, f"{url}/next")).json()
    assert (found["by"], found["track"]["title"]) == ("effnet_track", "Paranoid Android")
    assert found["track"]["artist"] == "Radiohead"
    assert {found["first"]["title"], found["second"]["title"]} == {"Glory Box", "Secret Song"}
    ours = "first" if found["first"]["title"] == "Secret Song" else "second"

    # Asking again drops the round that wasn't answered.
    again = (await post(owner, f"{url}/next")).json()
    assert again["id"] != found["id"]
    answer = await post(owner, f"{url}/{found['id']}", json={"pick": "first"})
    assert answer.status_code == 404

    ours = "first" if again["first"]["title"] == "Secret Song" else "second"
    theirs = "second" if ours == "first" else "first"
    # (Plex's pick flagged as an odd one, though it's ours that's answered with.)
    answer = await post(owner, f"{url}/{again['id']}", json={"pick": ours, "odd": [theirs]})
    assert answer.json() == {"ours": ours}
    assert (await post(owner, f"{url}/{again['id']}", json={"pick": ours})).status_code == 409

    theirs = "second" if ours == "first" else "first"
    for pick in (theirs, "both", "neither"):
        found = (await post(owner, f"{url}/next")).json()
        ours = "first" if found["first"]["title"] == "Secret Song" else "second"
        theirs = "second" if ours == "first" else "first"
        pick = pick if pick in ("both", "neither") else theirs
        assert (await post(owner, f"{url}/{found['id']}", json={"pick": pick})).status_code == 200
    (result,) = (await owner.get(url)).json()
    assert (result["by"], result["ours"], result["plex"], result["both"], result["neither"]) == (
        "effnet_track",
        1,
        1,
        1,
        1,
    )
    assert result["genres"] == []  # (too few answers for a genre of its own)
    assert (result["ours_odd"], result["plex_odd"]) == (0, 1)
    (odd,) = result["odd"]
    assert (odd["whose"], odd["track"]["title"]) == ("plex", "Paranoid Android")
    assert odd["pick"]["title"] != "Secret Song"
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(text("SELECT id FROM users ORDER BY id LIMIT 1"))
        library_id = await _folder()
        (result,) = await sonic_rounds.follow_results(db, user_id, library_id, genre_least=1)
    assert [(g, t.ours, t.plex, t.both, t.neither) for g, t in result.genres] == [
        ("Alternative", 1, 1, 1, 1),
        ("Rock", 1, 1, 1, 1),
    ]

    # Starting over: the answers are gone.
    assert (await owner.delete(url, headers=CSRF)).status_code == 204
    assert (await owner.get(url)).json() == []

    # A set of numbers the analysis doesn't have: nothing to ask.
    assert (await post(owner, f"{url}/next", params={"by": "effnet"})).json() is None


async def test_rounds_lean_towards_known_tracks(
    app: FastAPI, plex: FakePlex, tmp_path: Path
) -> None:
    """Of two tracks a round could be about, the one played a lot and rated comes up more."""
    await owner_with_library(app, plex)
    library_id = await _analysed(plex, tmp_path, {300: [304, 305], 304: [303, 300]})
    async with get_sessionmaker()() as db:
        user_id = await db.scalar(text("SELECT id FROM users ORDER BY id LIMIT 1"))
        await db.execute(
            text(
                "UPDATE user_item_state SET view_count = 50, user_rating = 10"
                " WHERE user_id = :u AND item_key = 304"
            ),
            {"u": user_id},
        )
        await db.execute(
            text(
                "UPDATE user_item_state SET view_count = 0, user_rating = NULL"
                " WHERE user_id = :u AND item_key = 300"
            ),
            {"u": user_id},
        )
        await db.commit()
        about: list[int] = []
        for _ in range(60):
            found = await sonic_rounds.next_follow(
                db, get_settings().data_dir, user_id, library_id, "effnet_track"
            )
            assert found is not None
            about.append(found.item_key)
    assert {300, 304} == set(about)
    assert about.count(304) > 40  # (its weight is about 7 to the other's 1)


async def test_no_round_when_they_agree(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    owner, sid = await owner_with_own_library(app)
    # Plex's first pick by another artist is Secret Song, and so is ours; the second place
    # has Glory Box for ours and nothing for Plex.
    await _analysed(plex, tmp_path, {300: [305]})
    assert (await post(owner, f"/api/libraries/{sid}/sonic/follow/next")).json() is None


async def test_only_the_owner(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    owner, _ = await owner_with_own_library(app)
    friend = await signed_in(app, "friend", admin=owner)
    sid = await connection(friend)
    await run_queued_syncs()
    url = f"/api/libraries/{sid}/sonic"
    assert (await post(friend, f"{url}/follow/next")).status_code == 403
    assert (await friend.get(f"{url}/follow")).status_code == 403
    assert (await post(friend, f"{url}/heavier/next")).status_code == 403
    assert (await friend.get(f"{url}/heavier")).status_code == 403
    assert (await friend.delete(f"{url}/follow", headers=CSRF)).status_code == 403
    assert (await friend.delete(f"{url}/heavier", headers=CSRF)).status_code == 403
    assert (await friend.get(f"{url}/dials")).status_code == 403
    assert (await post(friend, f"{url}/dials", json={"low": "a", "high": "b"})).status_code == 403
    shown = {"shown": False}
    assert (await friend.put(f"{url}/tuner/energy", json=shown, headers=CSRF)).status_code == 403
    words = {"low": "Zen", "high": None}
    assert (await friend.put(f"{url}/words/energy", json=words, headers=CSRF)).status_code == 403


async def test_which_is_heavier(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    owner, sid = await owner_with_own_library(app)
    url = f"/api/libraries/{sid}/sonic/heavier"
    assert (await post(owner, f"{url}/next")).json() is None  # nothing analysed yet
    await _analysed(plex, tmp_path, {})

    found = (await post(owner, f"{url}/next")).json()
    assert found["a"]["item_key"] != found["b"]["item_key"]
    assert (await post(owner, f"{url}/{found['id']}", json={"pick": "a"})).status_code == 204
    assert (await post(owner, f"{url}/{found['id']}", json={"pick": "b"})).status_code == 409
    # The dial's own lists are drawn from the whole library; the pairs from rock only.
    async with get_sessionmaker()() as db:
        library_id = await _folder()
        everything = await sonic_rounds._sample(db, library_id, 10, rock=False)
        rock = await sonic_rounds._sample(db, library_id, 10)
    assert 304 in {key for key, _ in everything} and 304 not in {key for key, _ in rock}
    # Rock of every kind only: Portishead's Glory Box (trip hop) is never asked about.
    for _ in range(12):
        pair = (await post(owner, f"{url}/next")).json()
        assert 304 not in (pair["a"]["item_key"], pair["b"]["item_key"])
    found = (await post(owner, f"{url}/next")).json()
    assert (await post(owner, f"{url}/{found['id']}", json={"pick": "same"})).status_code == 204
    await post(owner, f"{url}/next")  # (left unanswered: not counted)

    result = (await owner.get(url)).json()
    assert (result["answers"], result["decided"], result["needed"]) == (2, 1, sonic_rounds.LEAST)
    # Too few answers for a dial.
    assert (result["sets"], result["best"], result["heaviest"]) == ([], None, [])

    # The other dial, calm to energetic, has rounds of its own, asked of any kind of music.
    energy = {"dial": "energy"}
    asked = set()
    # (Pairs are drawn at random: a dozen can miss Glory Box now and then, so ask until it
    # comes up, as it will.)
    for _ in range(100):
        pair = (await post(owner, f"{url}/next", params=energy)).json()
        asked |= {pair["a"]["item_key"], pair["b"]["item_key"]}
        if 304 in asked:
            break
    assert 304 in asked
    assert (await post(owner, f"{url}/{pair['id']}", json={"pick": "b"})).status_code == 204
    result = (await owner.get(url, params=energy)).json()
    assert (result["dial"], result["answers"], result["placed"]) == ("energy", 1, 0)
    assert (await owner.get(url)).json()["answers"] == 2

    # Starting over: that dial's answers are gone, the other's kept.
    assert (await owner.delete(url, headers=CSRF)).status_code == 204
    assert (await owner.get(url)).json()["answers"] == 0
    assert (await owner.get(url, params=energy)).json()["answers"] == 1


async def test_tracks_get_their_place_on_a_dial(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once a dial is good enough, every analysed track has a place on it from -1 to 1 by
    rank; a dial that isn't has none."""
    owner, sid = await owner_with_own_library(app)
    library_id = await _analysed(plex, tmp_path, {})

    class Taught(sonic_rounds.Dial):
        def scores(self, measures: Any, vectors: Any, ids: list[str]) -> Any:
            return np.array([float(int(a.split(":")[1], 16)) for a in ids])  # (by Plex's key)

    good = Taught(answers=40, decided=40, sets=[("measures", 0.9)], best="measures", weights=1)

    async def taught(*args: Any) -> sonic_rounds.Dial:
        return good if args[-1] == "heavy" else sonic_rounds.Dial()

    monkeypatch.setattr(sonic_rounds, "taught", taught)

    async def here(fn: Any, *args: Any, **_: Any) -> Any:
        return fn(*args)  # (the stand-in dial can't go to another process)

    monkeypatch.setattr(work_pool, "slow", here)
    data_dir = get_settings().data_dir
    async with get_sessionmaker()() as db:
        assert await sonic_dials.place(db, data_dir, library_id) == {
            "heavy": 5,
            "energy": 0,
            **dict.fromkeys(sonic_own.PRESETS, 0),  # (the ready-made ones: no words yet)
        }
        places = dict(
            (
                await db.execute(
                    text("SELECT item_key, heavy FROM track_analyses WHERE energy IS NULL")
                )
            ).all()
        )
        assert places == {300: -1.0, 301: -0.5, 303: 0.0, 304: 0.5, 305: 1.0}
        # Nothing new: nothing's worked out again.
        assert await sonic_dials.place(db, data_dir, library_id) == {}
    url = f"/api/libraries/{sid}/sonic"
    assert (await owner.get(f"{url}/heavier")).json()["placed"] == 5
    assert (await owner.get(url)).json()["dials"] == ["heavy"]  # the dial's in use
    assert (await owner.get(f"{url}/tracks/304")).json()["heavy"] == 0.5

    # A new answer, and the dial no longer good enough: the places are taken away.
    found = (await post(owner, f"{url}/heavier/next")).json()
    await post(owner, f"{url}/heavier/{found['id']}", json={"pick": "a"})
    good.sets = [("measures", 0.6)]
    async with get_sessionmaker()() as db:
        assert await sonic_dials.place(db, data_dir, library_id) == {"heavy": 0}
        assert (
            await db.scalar(text("SELECT count(*) FROM track_analyses WHERE heavy IS NOT NULL"))
            == 0
        )


async def test_the_dials_are_drawn_along_each_track(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When CLAP's numbers alone are good enough for a dial, every analysed track gets the
    dial along it, a digit for every ten seconds; when they aren't, it's taken away."""
    owner, sid = await owner_with_own_library(app)
    library_id = await _analysed(plex, tmp_path, {})
    path = tmp_path / "sonic.db"
    # (The results file has three stretches a track, all zeros: give two tracks some shape.)
    file = sqlite3.connect(path)
    for key, stretches in (
        (300, [[0, 0, 0, 0], [5, 0, 0, 0], [10, 0, 0, 0]]),
        (304, [[2, 0, 0, 0]] * 3),
    ):
        file.execute(
            "UPDATE vectors SET data = ? WHERE kind = 'clap_windows' AND audio_id = ?",
            (np.asarray(stretches, dtype="<f2").tobytes(), f"flac-md5:{key:032x}"),
        )
    file.commit()
    file.close()
    good = sonic_rounds.Dial(answers=40, decided=40, clap=(0.9, np.array([1.0, 0, 0, 0])))

    async def taught(*args: Any) -> sonic_rounds.Dial:
        return good if args[-1] == "energy" else sonic_rounds.Dial()

    monkeypatch.setattr(sonic_rounds, "taught", taught)
    data_dir = get_settings().data_dir
    async with get_sessionmaker()() as db:
        assert await sonic_dials.draw(db, data_dir, path, library_id) == {"heavy": 0, "energy": 5}
        assert await sonic_dials.draw(db, data_dir, path, library_id) == {}  # (nothing new)
    url = f"/api/libraries/{sid}/sonic"
    curves = (await owner.get(f"{url}/tracks/300")).json()["curves"]
    assert set(curves) == {"energy"}
    assert len(curves["energy"]) == 3 and curves["energy"][0] == "0" and curves["energy"][2] == "9"
    flat = (await owner.get(f"{url}/tracks/304")).json()["curves"]["energy"]
    assert len(set(flat)) == 1 and "0" < flat[0] < "9"

    # A new answer, and CLAP no longer good enough: the curves go.
    found = (await post(owner, f"{url}/heavier/next", params={"dial": "energy"})).json()
    await post(owner, f"{url}/heavier/{found['id']}", json={"pick": "a"})
    good.clap = (0.6, good.clap[1])  # type: ignore[index]
    async with get_sessionmaker()() as db:
        assert await sonic_dials.draw(db, data_dir, path, library_id) == {"energy": 0}
    assert (await owner.get(f"{url}/tracks/300")).json()["curves"] == {}

    # No answers to teach it with, but going by the network's direction (CLAP's numbers too,
    # as `place` has just said): drawn by that.
    good.clap = None
    good.answers = good.decided = 0
    good.guess, good.guess_from, good.best = True, "network", "network"
    good.weights = np.array([1.0, 0, 0, 0])
    async with get_sessionmaker()() as db:
        await db.execute(
            text("UPDATE sonic_imports SET dials = jsonb_set(dials, '{energy,set}', '\"network\"')")
        )
        await db.commit()
        assert await sonic_dials.draw(db, data_dir, path, library_id) == {"energy": 5}
        assert await sonic_dials.draw(db, data_dir, path, library_id) == {}  # (nothing new)
    curves = (await owner.get(f"{url}/tracks/300")).json()["curves"]
    assert curves["energy"][0] == "0" and curves["energy"][2] == "9"


def test_places_by_rank() -> None:
    assert list(sonic_dials._places(np.array([5.0, -3.0, 5.0, 0.0, 9.0]))) == [
        0.25,
        -1.0,
        0.25,
        -0.5,
        1.0,
    ]


def test_the_dial_learns_from_answers() -> None:
    """Tracks whose heaviness shows in some of their numbers, and a listener who answers by
    it: the dial agrees with answers it wasn't taught with, and puts new tracks in order."""
    rng = np.random.default_rng(0)
    draw = random.Random(0)  # noqa: S311
    heavy = {f"t{i}": float(rng.uniform(0, 1)) for i in range(340)}
    measures = {}
    vectors: dict[str, dict[str, np.ndarray]] = {"clap": {}, "effnet_track": {}}
    direction = rng.normal(size=32)
    for audio, how in heavy.items():
        found = {name: float(rng.uniform(0, 1)) for name in sonic_rounds.MEASURES}
        found |= {"aggressive": how + rng.normal(0, 0.1), "relaxed": 1 - how}
        found |= {"centroid_hz": 1000 + 3000 * how, "tempo_bpm": float(rng.uniform(60, 180))}
        del found["voice"]  # (a measurement the analysis couldn't make)
        measures[audio] = sonic_rounds._measures(found)
        clap = rng.normal(size=32) + 3 * how * direction
        vectors["clap"][audio] = clap / np.linalg.norm(clap)
        noise = rng.normal(size=32)  # (these numbers know nothing of heaviness)
        vectors["effnet_track"][audio] = noise / np.linalg.norm(noise)
    # (Each pair has tracks of its own, as pairs drawn from a big library do.)
    known = [a for a in heavy if int(a[1:]) < 300]
    draw.shuffle(known)
    pairs = []
    for a, b in zip(known[::2], known[1::2], strict=True):
        gap = heavy[a] - heavy[b]
        pairs.append((a, b, "same" if abs(gap) < 0.05 else "a" if gap > 0 else "b"))

    few = sonic_rounds.teach(pairs[:10], measures, vectors)
    assert (few.answers, few.taught, few.sets) == (10, False, [])

    dial = sonic_rounds.teach(pairs, measures, vectors)
    assert dial.answers == 150 and dial.decided < 150
    agreement = dict(dial.sets)
    assert list(agreement) == ["measures", "clap", "effnet", "all"]
    assert agreement["measures"] > 0.85 and agreement["clap"] > 0.8
    assert agreement["effnet"] < 0.65  # (noise: about a coin's toss)
    assert dial.best in {"measures", "all", "clap"}

    # Tracks it was never asked about fall into place.
    new = [a for a in heavy if int(a[1:]) >= 300]
    scores = dial.scores(measures, vectors, new)
    assert np.corrcoef(scores, [heavy[a] for a in new])[0, 1] > 0.85

    # Answers about the same few tracks over and over can't be held back from each other
    # (the dial would know the tracks, not the sound), so nothing is claimed.
    few_tracks = [(a, b, "a" if heavy[a] > heavy[b] else "b") for a, b in itertools.pairwise(known)]
    assert dict(sonic_rounds.teach(few_tracks, measures, vectors).sets)["measures"] == 0

    # A dial's examples: the heaviest few against the softest few, as answers nobody gave.
    # A first guess from those alone, with nothing said of how good it is.
    by = sorted(known, key=heavy.__getitem__)
    given = [(high, low, "a") for high in by[-8:] for low in by[:8]]
    guess = sonic_rounds.teach([], measures, vectors, given)
    assert (guess.taught, guess.guess, guess.answers, guess.sets) == (True, True, 0, [])
    assert np.corrcoef(guess.scores(measures, vectors, new), [heavy[a] for a in new])[0, 1] > 0.6
    # With answers enough it's scored by them alone, the examples still teaching it.
    both = sonic_rounds.teach(pairs, measures, vectors, given)
    assert (both.guess, both.answers) == (False, 150) and dict(both.sets)["measures"] > 0.85

    # The words at its ends point roughly along the dial (CLAP's numbers, as the sound's):
    # with no answers, that's the first guess...
    start = direction + rng.normal(0, 0.3, size=32)
    worded = sonic_rounds.teach([], measures, vectors, None, start)
    assert (worded.taught, worded.guess, worded.guess_from) == (True, True, "words")
    assert (worded.best, worded.sets) == ("words", [])
    assert np.corrcoef(worded.scores(measures, vectors, new), [heavy[a] for a in new])[0, 1] > 0.6
    # ...examples come before words...
    assert sonic_rounds.teach([], measures, vectors, given, start).guess_from == "artists"
    # ...and with answers it's one more thing tried, scored by all of them.
    tried = sonic_rounds.teach(pairs, measures, vectors, None, start)
    assert [name for name, _ in tried.sets][-1] == "words" and not tried.guess
    assert dict(tried.sets)["words"] > 0.7
    # Words that point the wrong way are never what's used.
    wrong = sonic_rounds.teach(pairs, measures, vectors, None, -start)
    assert dict(wrong.sets)["words"] < 0.3 and wrong.best != "words"
    # What humpback.network's listeners taught it comes before the words as a first guess
    # (it was taught by people), and with answers it's tried as well; neither is ever part
    # of the dial as taught here (`clap`, what this server gives).
    taught_there = direction + rng.normal(0, 0.2, size=32)
    netted = sonic_rounds.teach([], measures, vectors, None, start, taught_there)
    assert (netted.guess, netted.guess_from, netted.best) == (True, "network", "network")
    both_ways = sonic_rounds.teach(pairs, measures, vectors, None, start, taught_there)
    assert [name for name, _ in both_ways.sets][-2:] == ["words", "network"]
    assert dict(both_ways.sets)["network"] > 0.7
    alone = sonic_rounds.teach(pairs, measures, vectors, None, start)
    assert both_ways.clap is not None and alone.clap is not None
    assert np.allclose(both_ways.clap[1], alone.clap[1])
    # Numbers of another size (another model's) aren't tried.
    other = sonic_rounds.teach(pairs, measures, vectors, None, None, np.ones(8))
    assert "network" not in dict(other.sets)
    assert sonic_rounds.teach([], measures, vectors, None, None, np.ones(8)).guess_from is None
    # While nothing taught does better, the words are.
    poor = {"clap": vectors["clap"], "effnet_track": vectors["effnet_track"]}
    only = sonic_rounds.teach(pairs[:30], {}, poor, None, direction)
    assert only.best in {"words", "clap", "all"} and only.taught

    # Without one kind of numbers, the sets that need it are left out.
    without = sonic_rounds.teach(pairs, measures, {"clap": vectors["clap"]})
    assert [name for name, _ in without.sets] == ["measures", "clap"]


async def test_a_dial_of_your_own(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """The owner makes a dial up: two ends with names, and artists that stand for each. It
    has a first guess at once, rounds of its own, and every track gets its place on it."""
    owner, sid = await owner_with_own_library(app)
    library_id = await _analysed(plex, tmp_path, {})
    url = f"/api/libraries/{sid}/sonic"
    # (Three come ready-made with every library, and stay.)
    ready = (await owner.get(f"{url}/dials")).json()
    assert [(d["slug"], d["low"], d["high"], d["preset"]) for d in ready] == [
        ("bright", "Dark", "Bright", True),
        ("electronic", "Acoustic", "Electronic", True),
        ("happy", "Sad", "Happy", True),
    ]
    assert (await owner.delete(f"{url}/dials/happy", headers=CSRF)).status_code == 409
    same = {"low": "Dark", "high": " dark "}
    assert (await post(owner, f"{url}/dials", json=same)).status_code == 422

    # Portishead for dark, Radiohead for bright (an artist nobody has stands for nothing).
    body = {"low": "Dark", "high": "Bright", "low_artists": [101, 999], "high_artists": [100]}
    made = (await post(owner, f"{url}/dials", json=body)).json()
    slug = made["slug"]
    assert (made["low"], made["high"], made["examples"]) == ("Dark", "Bright", 4)
    assert made["low_artists"] == [{"item_key": 101, "title": "Portishead"}]
    assert (made["guess"], made["answers"], made["placed"], made["agreement"]) == (
        True,
        0,
        0,
        None,
    )
    # A first guess straight away, its ends shown.
    result = (await owner.get(f"{url}/heavier", params={"dial": slug})).json()
    assert (result["dial"], result["guess"], result["answers"]) == (slug, True, 0)
    assert result["sets"] == [] and len(result["heaviest"]) == 5

    # Within the hour every analysed track has its place, Glory Box darker than the
    # Radiohead that sounds nothing like it.
    data_dir = get_settings().data_dir
    async with get_sessionmaker()() as db:
        assert (await sonic_dials.place(db, data_dir, library_id))[slug] == 5
        rows = await db.execute(text("SELECT item_key, own FROM track_analyses"))
        places = {key: own[slug] for key, own in rows}
        assert await sonic_dials.place(db, data_dir, library_id) == {}  # (nothing new)
    # (Secret Song sounds just like Paranoid Android, so they share a place.)
    assert len(places) == 5 and places[300] == places[305]
    assert places[304] < min(places[301], places[303])
    mine = [d for d in (await owner.get(f"{url}/dials")).json() if not d["preset"]]
    assert [d["placed"] for d in mine] == [5]
    # In use: the playlist builder's dials have it from the status (anyone's, not the owner's).
    assert (await owner.get(url)).json()["own_dials"] == [
        {"slug": slug, "low": "Dark", "high": "Bright", "preset": False}
    ]

    # It has rounds of its own, asked of any kind of music.
    found = (await post(owner, f"{url}/heavier/next", params={"dial": slug})).json()
    answer = await post(owner, f"{url}/heavier/{found['id']}", json={"pick": "a"})
    assert answer.status_code == 204
    assert (await owner.get(f"{url}/heavier", params={"dial": slug})).json()["answers"] == 1
    assert (await owner.get(f"{url}/heavier")).json()["answers"] == 0
    assert (await post(owner, f"{url}/heavier/next", params={"dial": "nope"})).status_code == 404
    assert (await owner.get(f"{url}/heavier", params={"dial": "nope"})).status_code == 404

    # A dial with no examples is no guess: it waits for answers.
    bare = (await post(owner, f"{url}/dials", json={"low": "Dry", "high": "Wet"})).json()
    assert (bare["examples"], bare["guess"]) == (0, False)
    result = (await owner.get(f"{url}/heavier", params={"dial": bare["slug"]})).json()
    assert (result["guess"], result["best"], result["heaviest"]) == (False, None, [])
    # No more than a server can use.
    for i in range(sonic_own.MOST - 2):
        made = await post(owner, f"{url}/dials", json={"low": f"a{i}", "high": f"b{i}"})
        assert made.status_code == 201
    assert (await post(owner, f"{url}/dials", json=same | {"high": "x"})).status_code == 409

    # Taken away: its answers and the tracks' places go with it.
    assert (await owner.delete(f"{url}/dials/{slug}", headers=CSRF)).status_code == 204
    assert (await owner.delete(f"{url}/dials/{slug}", headers=CSRF)).status_code == 404
    left = (await owner.get(f"{url}/dials")).json()
    assert len([d for d in left if not d["preset"]]) == sonic_own.MOST - 1
    async with get_sessionmaker()() as db:
        assert await db.scalar(text("SELECT count(*) FROM sonic_heavier_rounds")) == 0
        assert (
            await db.scalar(text("SELECT count(*) FROM track_analyses WHERE own ? :s"), {"s": slug})
            == 0
        )


async def test_dials_left_off_the_dj_button(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """The owner chooses which dials show on the DJ button, for everyone: any of the four
    every library has, and the server's own; a removed dial is no longer left out."""
    owner, sid = await owner_with_own_library(app)
    await _analysed(plex, tmp_path, {})
    url = f"/api/libraries/{sid}/sonic"

    async def show(dial: str, shown: bool) -> httpx.Response:
        return await owner.put(f"{url}/tuner/{dial}", json={"shown": shown}, headers=CSRF)

    assert (await owner.get(url)).json()["tuner_hidden"] == []
    assert (await show("popularity", False)).json() == ["popularity"]
    assert (await show("bright", False)).json() == ["popularity", "bright"]
    assert (await show("bright", False)).json() == ["popularity", "bright"]  # (once)
    assert (await show("popularity", True)).json() == ["bright"]
    assert (await show("nope", False)).status_code == 404
    assert (await show("x" * 17, False)).status_code == 422
    made = (await post(owner, f"{url}/dials", json={"low": "Dry", "high": "Wet"})).json()
    assert (await show(made["slug"], False)).json() == ["bright", made["slug"]]
    # Everyone's status says so: the DJ button is theirs too.
    assert (await owner.get(url)).json()["tuner_hidden"] == ["bright", made["slug"]]
    assert (await owner.delete(f"{url}/dials/{made['slug']}", headers=CSRF)).status_code == 204
    assert (await owner.get(url)).json()["tuner_hidden"] == ["bright"]


async def test_the_words_at_a_dials_ends(app: FastAPI, plex: FakePlex, tmp_path: Path) -> None:
    """The owner names a dial's two ends, for everyone: any of the four every library has,
    and the server's own; an end left empty has the dial's own words again, and a removed
    dial's words go with it."""
    owner, sid = await owner_with_own_library(app)
    await _analysed(plex, tmp_path, {})
    url = f"/api/libraries/{sid}/sonic"

    async def name(dial: str, low: str | None, high: str | None) -> httpx.Response:
        return await owner.put(f"{url}/words/{dial}", json={"low": low, "high": high}, headers=CSRF)

    assert (await owner.get(url)).json()["dial_words"] == {}
    assert (await name("energy", " Zen ", "Techno Viking")).json() == {
        "energy": {"low": "Zen", "high": "Techno Viking"}
    }
    assert (await name("rating", "", "Simply the best")).json()["rating"] == {
        "low": None,
        "high": "Simply the best",
    }
    # (Both ends empty: the dial's own words again.)
    assert "energy" not in (await name("energy", "", None)).json()
    assert (await name("nope", "a", "b")).status_code == 404
    assert (await name("rating", "x" * 41, None)).status_code == 422
    made = (await post(owner, f"{url}/dials", json={"low": "Dry", "high": "Wet"})).json()
    assert (await name(made["slug"], "Desert", "Ocean")).status_code == 200
    # Everyone's status says so: the dials are theirs too.
    assert set((await owner.get(url)).json()["dial_words"]) == {"rating", made["slug"]}
    assert (await owner.delete(f"{url}/dials/{made['slug']}", headers=CSRF)).status_code == 204
    assert set((await owner.get(url)).json()["dial_words"]) == {"rating"}
