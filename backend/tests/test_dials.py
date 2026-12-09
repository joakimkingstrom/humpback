"""The DJ dials: how calm or loud songs are, and how the dials lean a shuffled pick."""

from __future__ import annotations

import random
from collections import Counter

from plekstender.playlists.builder import Song, pick, weights
from plekstender.playlists.definition import Definition, Dials
from plekstender.playlists.energy import item_energy, song_energy, word_score


def test_words_say_how_calm_or_loud() -> None:
    assert word_score("mood", "Aggressive") == 1.0
    assert word_score("mood", "Calm/Peaceful") == -1.0
    assert word_score("mood", "Dreamy/Unknown") == word_score("mood", "dreamy")  # a known part
    assert word_score("style", "Death Metal") == 1.0
    assert word_score("genre", "Ambient") == -1.0
    assert word_score("mood", "Death Metal") is None  # a style, not a mood
    assert word_score("genre", "Polka") is None
    # Moods count more than styles and genres; unknown words say nothing.
    assert item_energy([("mood", "Peaceful"), ("genre", "Rock"), ("genre", "Polka")]) == (
        (-1.0 * 1.0 + 0.4 * 0.6) / 1.6
    )
    assert item_energy([("genre", "Polka")]) is None
    # A song: its own words count most, then its album's, then its artist's.
    assert song_energy(None, None, None) is None
    assert song_energy(None, None, 0.5) == 0.5
    assert song_energy(1.0, -1.0, None) == (1.5 - 1.0) / 2.5


def song(key: int, popularity: int = 0, rating: float | None = None, pct: float = 0.0,
         energy: float | None = None, heavy: float | None = None) -> Song:  # fmt: skip
    return Song(
        rating_key=key, title=f"Song {key}", artist_key=1, artist="A", album=None, thumb=None,
        duration_ms=None, popularity=popularity, rating=rating, pct=pct, energy=energy,
        heavy=heavy,
    )  # fmt: skip


def test_dials_weigh_songs() -> None:
    songs = [song(1, 100, 10, 0.0, 1.0), song(2, 0, 2, 1.0, -1.0), song(3)]
    assert weights(songs, Dials()) == [1.0, 1.0, 1.0]
    hits = weights(songs, Dials(popularity=2))
    assert hits[0] > hits[2] > hits[1]
    favourites = weights(songs, Dials(rating=2))
    assert favourites[0] > favourites[2] > favourites[1]  # unrated in the middle
    calm = weights(songs, Dials(energy=-2))
    assert calm[1] > calm[2] > calm[0]
    # The far end against the other end: about 25 times likelier.
    assert 20 < calm[1] / calm[0] < 30
    # Heavy leans the same way, by its own place (none: in the middle).
    songs = [song(1, heavy=1.0), song(2, heavy=-1.0), song(3)]
    heavy = weights(songs, Dials(heavy=2))
    assert heavy[0] > heavy[2] > heavy[1] and 20 < heavy[0] / heavy[1] < 30
    # One of the server's own dials too (by its slug), and with the others.
    songs = [song(1), song(2), song(3)]
    songs[0].own, songs[1].own = {"d1": 1.0}, {"d1": -1.0, "d2": 1.0}
    assert weights(songs, Dials(), {"d1": 0, "gone": 2}) == [1.0, 1.0, 1.0]
    dark = weights(songs, Dials(), {"d1": -2})
    assert dark[1] > dark[2] > dark[0] and 20 < dark[1] / dark[0] < 30


def test_a_dialled_pick_leans_but_still_mixes() -> None:
    loud = [song(k, energy=1.0) for k in range(100)]
    calm = [song(k, energy=-1.0) for k in range(100, 200)]
    d = Definition(whole_library=True, limit=20, dials=Dials(energy=-2))
    rng = random.Random(7)  # noqa: S311
    counts: Counter[str] = Counter()
    for _ in range(50):
        for s in pick(loud + calm, d, rng):
            counts["calm" if s.energy and s.energy < 0 else "loud"] += 1
    assert counts["calm"] > counts["loud"] * 8
    assert counts["loud"] > 0
    # Most popular first ignores the dials.
    first = pick(loud + calm, d.model_copy(update={"order": "popular"}), rng)
    assert [s.rating_key for s in first] == list(range(20))
