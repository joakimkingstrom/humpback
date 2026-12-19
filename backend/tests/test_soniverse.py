"""The soniverse's layout (humpback.soniverse): artists placed by what they sound like."""

from __future__ import annotations

import numpy as np

from humpback import soniverse


def _clusters(rng: np.random.Generator, sizes: list[int]) -> tuple[np.ndarray, list[str]]:
    """Artists in a few clusters, far apart, each cluster a genre of its own."""
    rows, genres = [], []
    for index, size in enumerate(sizes):
        middle = rng.normal(0, 1, 64)
        rows += [middle + rng.normal(0, 0.3, 64) for _ in range(size)]
        genres += [soniverse.GENRES[index]] * size
    matrix = np.array(rows, dtype=np.float32)
    matrix -= matrix.mean(axis=0)
    return matrix / np.linalg.norm(matrix, axis=1, keepdims=True), genres


def test_genre_and_style_from_the_tracks_styles() -> None:
    heard = [["Rock---Doom Metal", 0.6], ["Rock---Stoner Rock", 0.3], ["Pop---Indie Pop", 0.5]]
    assert soniverse.genre_of(heard) == ("rock", "Doom Metal")
    assert soniverse.genre_of([["Funk / Soul---Soul", 0.4]]) == ("funk", "Soul")
    assert soniverse.genre_of([["Reggae---Dub", 0.9]]) == ("other", "Dub")
    assert soniverse.genre_of([]) == ("other", None)
    assert soniverse.genre_of([["broken"], None]) == ("other", None)  # type: ignore[list-item]


def test_the_layout_keeps_clusters_together_and_apart() -> None:
    matrix, genres = _clusters(np.random.default_rng(3), [40, 40, 40])
    for dims, pull in ((3, soniverse.PULL_3D), (2, soniverse.PULL_2D)):
        places = soniverse.layout(matrix, genres, dims, pull)
        assert places.shape == (120, dims)
        middles = [places[k * 40 : (k + 1) * 40].mean(axis=0) for k in range(3)]
        inside = max(
            np.linalg.norm(places[k * 40 : (k + 1) * 40] - middles[k], axis=1).mean()
            for k in range(3)
        )
        between = min(
            np.linalg.norm(middles[a] - middles[b]) for a in range(3) for b in range(a + 1, 3)
        )
        assert between > 2 * inside
        # (Nearly everybody within 1 of the middle.)
        assert np.percentile(np.linalg.norm(places, axis=1), 95) <= 1.0001


def test_the_map_stays_where_it_was() -> None:
    matrix, genres = _clusters(np.random.default_rng(4), [30, 30, 30])
    first = soniverse.layout(matrix, genres, 3, soniverse.PULL_3D)
    before = first.copy()
    before[:3] = np.nan  # (three artists new since)
    again = soniverse.layout(matrix, genres, 3, soniverse.PULL_3D, seed=9, before=before)
    moved = np.linalg.norm(again[3:] - first[3:], axis=1)
    assert np.median(moved) < 0.15
    # The new ones land among the artists they sound like.
    for row in range(3):
        mates = first[(row // 30) * 30 + 3 : (row // 30 + 1) * 30].mean(axis=0)
        assert np.linalg.norm(again[row] - mates) < 0.6


def test_crowding_runs_from_spread_out_to_crowded() -> None:
    rng = np.random.default_rng(5)
    places = np.vstack([rng.normal(0, 0.03, (60, 3)), rng.normal(0, 0.8, (60, 3))])
    crowd = soniverse.crowding(places)
    assert crowd.min() >= 0 and crowd.max() <= 1
    assert crowd[:60].mean() > 0.8 > 0.4 > crowd[60:].mean()
    assert list(soniverse.crowding(np.zeros((0, 3)))) == []


def test_few_artists_and_genres_in_the_points() -> None:
    assert soniverse.place([], np.zeros((0, 4)), {}) == {}
    matrix = np.eye(3, 4, dtype=np.float32)
    points = soniverse.place([7, 8, 9], matrix, {7: [["Jazz---Bop", 0.8]]})
    assert points[7].genre == "jazz" and points[7].style == "Bop"
    assert points[8].genre == "other" and points[8].style is None
    assert {round(p.x, 3) for p in points.values()} == {-0.5, 0.0, 0.5}
