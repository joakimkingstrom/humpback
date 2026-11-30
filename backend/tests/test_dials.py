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
         energy: float | None = None) -> Song:  # fmt: skip
    return Song(
        rating_key=key, title=f"Song {key}", artist_key=1, artist="A", album=None, thumb=None,
        duration_ms=None, popularity=popularity, rating=rating, pct=pct, energy=energy,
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


def test_a_to_z_picks_like_a_shuffle_then_sorts() -> None:
    songs = [
        Song(rating_key=k, title=t, artist_key=1, artist=a, album=None, thumb=None,
             duration_ms=None, popularity=100 - k, rating=None)
        for k, (a, t) in enumerate([("radiohead", "Lucky"), ("Portishead", "Roads"),
                                    ("Radiohead", "Airbag"), ("Air", "La femme d'argent")])
    ]  # fmt: skip
    d = Definition(whole_library=True, order="az", limit=None)
    assert [(s.artist, s.title) for s in pick(songs, d, random.Random(1))] == [  # noqa: S311
        ("Air", "La femme d'argent"),
        ("Portishead", "Roads"),
        ("Radiohead", "Airbag"),
        ("radiohead", "Lucky"),
    ]
    # With a size: a random few (not the first letters only), still A-Z.
    few = pick(songs * 1, d.model_copy(update={"limit": 2}), random.Random(3))  # noqa: S311
    assert len(few) == 2
    assert few == sorted(few, key=lambda s: ((s.artist or "").casefold(), s.title.casefold()))
