"""The DJ dials: how calm or loud songs are, and how the dials lean a shuffled pick."""

from __future__ import annotations

import random
from collections import Counter

import pytest

from humpback.playlists.builder import Song, keeping, pick, suiting, that_can_say, weights
from humpback.playlists.definition import Definition, Dials
from humpback.playlists.energy import item_energy, song_energy, word_score
from humpback.playlists.hits import New, Place, fame, hit, hits, popularity_weights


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
        item_key=key, title=f"Song {key}", artist_key=1, artist="A", album=None, thumb=None,
        duration_ms=None, popularity=popularity, rating=rating, pct=pct, energy=energy,
        heavy=heavy,
    )  # fmt: skip


def test_dials_weigh_songs() -> None:
    songs = [song(1, 100, 10, 0.0, 1.0), song(2, 0, 2, 1.0, -1.0), song(3)]
    songs[0].place, songs[1].place = Place(1, 60, 1.0), Place(55, 60, 0.01)
    songs[2].place = Place(12, 60, 0.3)
    assert weights(songs, Dials()) == [1.0, 1.0, 1.0]
    hits = weights(songs, Dials(popularity=2))
    assert hits[0] > hits[2] > hits[1]
    favourites = weights(songs, Dials(rating=2))
    assert favourites[0] > favourites[2] > favourites[1]  # unrated in the middle
    calm = weights(songs, Dials(energy=-2))
    assert calm[1] > calm[2] > calm[0]
    # The far end against the other end: a clear choice, though not quite a rule.
    assert calm[1] / calm[0] > 50
    # Heavy leans the same way, by its own place (none: in the middle).
    songs = [song(1, heavy=1.0), song(2, heavy=-1.0), song(3)]
    heavy = weights(songs, Dials(heavy=2))
    assert heavy[0] > heavy[2] > heavy[1] and heavy[0] / heavy[1] > 50
    # One of the server's own dials too (by its slug), and with the others.
    songs = [song(1), song(2), song(3)]
    songs[0].own, songs[1].own = {"d1": 1.0}, {"d1": -1.0, "d2": 1.0}
    assert weights(songs, Dials(), {"d1": 0}) == [1.0, 1.0, 1.0]
    assert len(set(weights(songs, Dials(), {"gone": 2}))) == 1
    dark = weights(songs, Dials(), {"d1": -2})
    assert dark[1] > dark[2] > dark[0] and dark[1] / dark[0] > 50


def test_the_type_of_music_is_a_rule() -> None:
    """On a radio, energy, heavy and the server's own dials keep out what isn't of the type."""
    songs = [song(k, energy=k / 100 - 1, heavy=1 - k / 100) for k in range(201)]
    for s in songs:
        s.own = {"electronic": s.energy or 0.0}
    assert keeping(songs, Dials()) == songs
    assert keeping(songs, Dials(popularity=2, crowd=2, rating=2)) == songs  # (they only lean)
    assert min(s.energy or 0 for s in keeping(songs, Dials(energy=1))) == 0
    assert min(s.energy or 0 for s in keeping(songs, Dials(energy=2))) == 0.5
    assert max(s.heavy or 0 for s in keeping(songs, Dials(heavy=-2))) == -0.5
    assert min(s.own["electronic"] for s in keeping(songs, Dials(), {"electronic": 2})) == 0.5
    # A song without a place isn't of the type.
    assert song(999) not in keeping([*songs, song(999)], Dials(heavy=1))
    # A dial that none has a place on (not taught, taken away) can't say anything.
    said = that_can_say([song(1)], Dials(heavy=2, crowd=1, popularity=1, rating=1), {"gone": 2})
    assert said == (Dials(rating=1), {})
    kept = that_can_say(songs, Dials(heavy=2), {"electronic": 1, "happy": 0})
    assert kept == (Dials(heavy=2), {"electronic": 1})
    # Too few left to play (loud and soft here at once): it gives way just as far as it must.
    few = keeping(songs, Dials(energy=1, heavy=1))
    assert 10 <= len(few) < 60 and all(abs(s.energy or 0) <= 0.25 for s in few)


def test_the_crowd_an_artist_draws() -> None:
    """Turned, how well known the artist is decides, not the popularity dial's second step."""
    songs = [song(1), song(2), song(3)]
    for s, crowd, known in zip(songs, (-0.95, 0.0, 0.95), (0.1, 1.0, 2.0), strict=True):
        s.crowd, s.place = crowd, Place(1, 60, 1.0, known)
    buskers, usual, arena = weights(songs, Dials(crowd=2))
    assert arena > 20 * usual > 20 * buskers * 0.9
    buskers, usual, arena = weights(songs, Dials(crowd=-2, popularity=2))
    assert buskers > 20 * usual > 20 * arena * 0.9
    assert suiting(songs, Dials(crowd=-2, popularity=2)) == [True, False, False]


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
    assert [s.item_key for s in first] == list(range(20))


def _artist(first: int, popularity: list[int]) -> list[Song]:
    out = []
    for i, p in enumerate(popularity):
        s = song(first + i, p)
        s.place = Place(i + 1, len(popularity), p / popularity[0])
        out.append(s)
    return out


def test_how_many_hits_an_artist_has() -> None:
    # Radio friendly: the top ten, a tenth of a big catalogue, a third of a small one.
    assert [round(hits(n, 1)) for n in (12, 30, 60, 100, 150, 900)] == [4, 10, 10, 10, 15, 30]
    # All the hits: three to five.
    assert [round(hits(n, 2)) for n in (6, 12, 60, 130, 900)] == [2, 3, 3, 4, 5]
    # A band with one big song has the one; one with many has them all.
    one = _artist(1, [1000, *[50] * 39])
    assert [hit(s.place, 1) > 0.5 for s in one[:3]] == [True, False, False]
    many = _artist(1, [1000 - 4 * i for i in range(130)])
    assert sum(hit(s.place, 1) > 0.5 for s in many) in range(13, 16)
    assert sum(hit(s.place, 2) > 0.5 for s in many) in range(3, 6)


def test_a_known_artists_hits_come_first() -> None:
    """A song's a hit by its own artist alone; how well known they are is a second step."""
    known, usual, obscure = (fame(top, 70) for top in (99, 70, 5))
    assert (known, usual, obscure) == (2.0, 1.0, 0.1)
    assert fame(5, None) == 1.0
    songs = [song(1), song(2), song(3)]
    songs[0].place = Place(1, 1, 1.0, obscure)
    songs[1].place = Place(2, 60, 0.8, known)
    songs[2].place = Place(40, 60, 0.05, known)
    assert hit(songs[0].place, 2) == hit(songs[1].place, 2) == 1.0
    w = popularity_weights(songs, 2)
    assert w[1] > 10 * w[0] > 10 * w[2]


def test_a_new_releases_own_hits_count() -> None:
    """Hardly anybody's listened to it yet, so it's placed among its own songs for a year."""

    def of(much: float, place: float | None, near: float = 1.0) -> Place:
        return Place(50, 60, 0.02, new=New(much, place, 12, near))

    old = Place(50, 60, 0.02)
    assert hit(of(1, 1), 1) == 1.0
    assert hit(of(0.5, 1), 1) == 0.5
    assert hit(of(0, 1), 1) == hit(old, 1) < 0.01
    # Not all of it: the release's lesser songs aren't hits, nor what's far from its biggest.
    assert hit(of(1, 10), 1) < 0.01
    assert hit(of(1, 1, 0.025), 1) == pytest.approx(0.1)
    # Nobody's counted them: they share what hits a release of twelve has.
    assert hit(of(1, None), 1) == pytest.approx(hits(12, 1) / 12)
    # One that's a hit by all they've made stays one.
    assert hit(Place(1, 60, 1.0, new=New(0.1, 9, 12, 0.1)), 1) == 1.0
    # A new song isn't a B-side for being new.
    songs = [song(1), song(2), song(3)]
    songs[0].place, songs[1].place, songs[2].place = old, of(1, 2), of(1, 12)
    w = popularity_weights(songs, -2)
    assert w[0] > 5 * w[1]
    assert w[2] == pytest.approx(w[0], rel=0.05)


def test_the_popularity_dial_plays_mostly_hits() -> None:
    """Among many artists' songs, most picks are hits: the top ten or so, then the top few."""
    songs = [s for a in range(40) for s in _artist(a * 100, [10**6 // (i + 2) for i in range(60)])]
    places = {s.item_key: s.place.place for s in songs if s.place}

    def share(turn: int, most: int) -> float:
        w = popularity_weights(songs, turn)
        top = sum(x for x, s in zip(w, songs, strict=True) if places[s.item_key] <= most)
        return top / sum(w)

    assert share(0, 10) < 0.2
    assert share(1, 12) > 0.75
    assert share(2, 5) > 0.75
    # The other way: hardly a hit, and at the far end mostly the lower half.
    assert share(-1, 5) < 0.04
    assert share(-2, 30) < 0.25
    # Nothing known of any of them: they're all the same.
    assert popularity_weights([song(1), song(2)], 2) == [1.0, 1.0]
