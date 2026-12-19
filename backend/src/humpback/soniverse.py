"""The soniverse: a library's artists placed by what they sound like, in 3D and in 2D, for
Explore → Library → Soniverse.

Each artist is their fingerprint (humpback.sonic_artists.fingerprints). The places come from
a layout of our own, much like UMAP: each artist is pulled towards the artists they sound
most like and pushed away from a few others picked at random, round after round, until the
clusters settle. The 2D map is a layout of its own, not the 3D one flattened, and it lets
genre pull harder, so genres keep to themselves on a flat map.

Worked out with the sonic neighbours (at most once a day), each time starting from where
everybody was the day before and turned to match, so the map stays where people left it.

An artist's genre is one of eight broad genres, or Other, from the styles the analyser
heard in their tracks; their style is the likeliest of those in that genre.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import numpy as np

# The broad genres, in the order the map lists them.
GENRES = ("rock", "pop", "electronic", "hiphop", "funk", "jazz", "classical", "folk", "other")
# The analyser's top-level genres (Discogs), as broad genres. Anything else is Other.
BROAD = {
    "Rock": "rock",
    "Pop": "pop",
    "Electronic": "electronic",
    "Hip Hop": "hiphop",
    "Funk / Soul": "funk",
    "Blues": "funk",
    "Jazz": "jazz",
    "Classical": "classical",
    "Folk, World, & Country": "folk",
}

# How many artists each one is pulled towards, and pushed away from for each of those.
NEAR = 15
PUSHES = 5
# The curve UMAP fits for a smallest distance of 0.5 between points: room inside a cluster.
A, B = 0.58, 1.34
ROUNDS_NEW = 300
ROUNDS_AGAIN = 80
# How much the genre pulls, in 3D and in 2D: part of what decides who's near whom, and how
# many others of their genre (not Other) each artist is pulled towards a little each round,
# so a genre stays one cloud with its styles inside.
PULL_3D = 0.25
PULL_2D = 0.3
GENRE_LINKS_3D = 1
GENRE_LINKS_2D = 1
GENRE_WEIGHT = 0.3
# How far an artist reaches when counting how crowded it is around them (the map's size is 1).
CROWD_REACH = 0.2
AT_ONCE = 1000


@dataclass
class Point:
    x: float
    y: float
    z: float
    u: float
    v: float
    crowd3: float
    crowd2: float
    genre: str
    style: str | None


def genre_of(styles: list[list[Any]]) -> tuple[str, str | None]:
    """An artist's broad genre and likeliest style in it, from their tracks' styles (all of
    them together: [["Rock---Doom Metal", 0.62], ...])."""
    by_genre: dict[str, float] = defaultdict(float)
    by_style: dict[tuple[str, str], float] = defaultdict(float)
    for entry in styles:
        try:
            label, score = str(entry[0]), float(entry[1])
        except IndexError, TypeError, ValueError:
            continue
        top, _, style = label.partition("---")
        genre = BROAD.get(top, "other")
        by_genre[genre] += score
        by_style[(genre, style or top)] += score
    if not by_genre:
        return "other", None
    genre = max(by_genre, key=lambda g: (by_genre[g], -GENRES.index(g)))
    mine = {style: score for (g, style), score in by_style.items() if g == genre}
    return genre, max(mine, key=lambda s: (mine[s], s)) if mine else None


def _with_genre(matrix: Any, genres: list[str], pull: float) -> Any:
    """The fingerprints with the genre in them too, as much as `pull`, each row one long."""
    one = np.zeros((len(genres), len(GENRES)), dtype=np.float32)
    for row, genre in enumerate(genres):
        one[row, GENRES.index(genre)] = pull
    out = np.hstack([matrix, one])
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def _neighbours(features: Any, near: int) -> tuple[Any, Any]:
    """Each row's nearest rows (not itself) and how far they are (1 - cosine), nearest first."""
    n = len(features)
    index = np.zeros((n, near), dtype=np.int64)
    far = np.zeros((n, near), dtype=np.float32)
    for start in range(0, n, AT_ONCE):
        scores = features[start : start + AT_ONCE] @ features.T
        rows = np.arange(len(scores))
        scores[rows, start + rows] = -np.inf
        top = np.argpartition(-scores, near - 1, axis=1)[:, :near]
        order = np.argsort(-np.take_along_axis(scores, top, axis=1), axis=1)
        top = np.take_along_axis(top, order, axis=1)
        index[start : start + len(scores)] = top
        far[start : start + len(scores)] = np.maximum(
            1.0 - np.take_along_axis(scores, top, axis=1), 0.0
        )
    return index, far


def _links(index: Any, far: Any) -> tuple[Any, Any, Any]:
    """The pulls between artists and how strong each is (0-1): strong to the nearest, weaker
    further away, by how spread out each artist's own neighbours are; one pull a pair."""
    n, near = index.shape
    closest = far[:, :1]
    spread = np.maximum((far - closest).mean(axis=1, keepdims=True), 1e-3)
    weight = np.exp(-(far - closest) / spread).ravel()
    a = np.repeat(np.arange(n), near)
    b = index.ravel()
    # (Both ways together: the chance of either, 1 - (1 - w)(1 - w').)
    lo, hi = np.minimum(a, b), np.maximum(a, b)
    pair = lo * n + hi
    keys, where = np.unique(pair, return_inverse=True)
    left = np.zeros(len(keys))
    np.add.at(left, where, np.log1p(-np.minimum(weight, 0.999999)))
    return keys // n, keys % n, 1.0 - np.exp(left)


def _start(features: Any, dims: int, before: Any | None, index: Any, rng: Any) -> Any:
    """Where everybody starts: where they were last time, if they were there (and new artists
    among the ones they sound like), else the fingerprints' main directions."""
    centred = features - features.mean(axis=0)
    _, _, turn = np.linalg.svd(centred, full_matrices=False)
    spread = centred @ turn[:dims].T
    spread = spread / max(float(np.abs(spread).max()), 1e-9) * 10.0
    if before is None:
        return spread.astype(np.float64)
    out = np.array(before, dtype=np.float64)
    known = ~np.isnan(out).any(axis=1)
    if not known.any():
        return spread.astype(np.float64)
    for row in np.flatnonzero(~known):
        theirs = [k for k in index[row] if known[k]]
        out[row] = (
            out[theirs].mean(axis=0) + rng.normal(0, 0.05, dims)
            if theirs
            else rng.normal(0, 1, dims) * out[known].std(axis=0)
        )
    return out


def layout(
    matrix: Any,
    genres: list[str],
    dims: int,
    pull: float,
    seed: int = 0,
    before: Any | None = None,
    genre_links: int = 0,
) -> Any:
    """Places for the artists (`matrix`: their fingerprints, `genres` their broad genres) in
    `dims` dimensions, the middle at 0 and nearly all of them within 1 of it. With `before`
    (last time's places in the same order, NaN for artists new since), it starts from there
    and turns the result to match."""
    n = len(matrix)
    if n == 0:
        return np.zeros((0, dims))
    if n < 4:  # (too few to lay out: in a row)
        out = np.zeros((n, dims))
        out[:, 0] = np.linspace(-0.5, 0.5, n) if n > 1 else 0.0
        return out
    rng = np.random.default_rng(seed)
    features = _with_genre(matrix, genres, pull)
    index, far = _neighbours(features, min(NEAR, n - 1))
    a, b, weight = _links(index, far)
    places = _start(features, dims, before, index, rng)
    again = before is not None and not np.isnan(np.asarray(before, dtype=np.float64)).all()
    if again:  # (yesterday's places, at the size the rounds work in)
        places = places / max(float(np.abs(places).max()), 1e-9) * 10.0
    rounds = ROUNDS_AGAIN if again else ROUNDS_NEW
    step0 = 0.3 if again else 1.0
    named = np.array(genres)
    groups = [np.flatnonzero(named == g) for g in GENRES if g != "other" and genres.count(g) > 1]
    for done in range(rounds):
        step = step0 * (1.0 - done / rounds)
        on = rng.random(len(weight)) < weight / weight.max()
        i, j = a[on], b[on]
        if genre_links:  # (a few others of their genre, new ones each round)
            ours = [np.repeat(g, genre_links) for g in groups]
            theirs = [rng.choice(g, len(g) * genre_links) for g in groups]
            if ours:
                gi, gj = np.concatenate(ours), np.concatenate(theirs)
                keep = (gi != gj) & (rng.random(len(gi)) < GENRE_WEIGHT)
                i, j = np.concatenate([i, gi[keep]]), np.concatenate([j, gj[keep]])
        move = np.zeros_like(places)
        count = np.zeros(n)
        apart = places[i] - places[j]
        d2 = (apart * apart).sum(axis=1, keepdims=True)
        with np.errstate(divide="ignore", invalid="ignore"):
            pull_by = np.where(d2 > 0, -2.0 * A * B * d2 ** (B - 1.0) / (1.0 + A * d2**B), 0.0)
        towards = np.clip(pull_by * apart, -4.0, 4.0)
        np.add.at(move, i, towards)
        np.add.at(move, j, -towards)
        np.add.at(count, i, 1)
        np.add.at(count, j, 1)
        for side in (i, j):
            other = rng.integers(0, n, (len(side), PUSHES))
            apart = places[side][:, None, :] - places[other]
            d2 = (apart * apart).sum(axis=2, keepdims=True)
            push_by = 2.0 * B / ((0.001 + d2) * (1.0 + A * d2**B))
            away = np.clip(push_by * apart, -4.0, 4.0)
            away[other == side[:, None]] = 0.0
            np.add.at(move, side, away.sum(axis=1) / PUSHES)
        places += step * move / np.maximum(count, 1.0)[:, None] ** 0.5
    places -= places.mean(axis=0)
    if again:
        places = _match(places, np.asarray(before, dtype=np.float64))
    reach = float(np.percentile(np.linalg.norm(places, axis=1), 95))
    return places / max(reach, 1e-9)


def _match(places: Any, before: Any) -> Any:
    """`places` turned (and mirrored, if that's closer) to sit as near as they can to where
    the same artists were before."""
    known = ~np.isnan(before).any(axis=1)
    if known.sum() < places.shape[1] + 1:
        return places
    was = before[known] - before[known].mean(axis=0)
    now = places[known] - places[known].mean(axis=0)
    u, _, vt = np.linalg.svd(now.T @ was)
    return places @ (u @ vt)


def crowding(places: Any) -> Any:
    """How crowded it is around each artist, 0 (among the most spread out) to 1 (among the
    most crowded): the artists within reach, the nearer counting more, on a log scale."""
    n = len(places)
    if n == 0:
        return np.zeros(0)
    total = np.zeros(n)
    for start in range(0, n, AT_ONCE):
        part = places[start : start + AT_ONCE]
        d2 = ((part[:, None, :] - places[None, :, :]) ** 2).sum(axis=2)
        total[start : start + len(part)] = (
            np.exp(-d2 / (2 * (CROWD_REACH / 2) ** 2)).sum(axis=1) - 1.0
        )
    scaled = np.log1p(np.maximum(total, 0.0))
    low, top = (float(np.percentile(scaled, q)) for q in (3, 97))
    if top - low < 1e-9:
        return np.zeros(n)
    return np.clip((scaled - low) / (top - low), 0.0, 1.0)


def place(
    keys: list[int],
    matrix: Any,
    styles: dict[int, list[list[Any]]],
    before: dict[int, Point] | None = None,
    seed: int = 0,
) -> dict[int, Point]:
    """Every artist's place on the soniverse (`keys` and `matrix`: their fingerprints;
    `styles`: all their tracks' styles; `before`: last time's places)."""
    if not keys:
        return {}
    found = [genre_of(styles.get(key, [])) for key in keys]
    genres = [genre for genre, _ in found]
    was3 = was2 = None
    if before and any(key in before for key in keys):
        nan = (math.nan,) * 3
        was3 = np.array([(p.x, p.y, p.z) if (p := before.get(k)) else nan for k in keys])
        was2 = np.array([(p.u, p.v) if (p := before.get(k)) else nan[:2] for k in keys])
    in3 = layout(matrix, genres, 3, PULL_3D, seed, was3, GENRE_LINKS_3D)
    in2 = layout(matrix, genres, 2, PULL_2D, seed + 1, was2, GENRE_LINKS_2D)
    c3, c2 = crowding(in3), crowding(in2)
    return {
        key: Point(
            x=round(float(in3[row, 0]), 5),
            y=round(float(in3[row, 1]), 5),
            z=round(float(in3[row, 2]), 5),
            u=round(float(in2[row, 0]), 5),
            v=round(float(in2[row, 1]), 5),
            crowd3=round(float(c3[row]), 4),
            crowd2=round(float(c2[row]), 4),
            genre=genre,
            style=style[:100] if style else None,
        )
        for row, (key, (genre, style)) in enumerate(zip(keys, found, strict=True))
    }
