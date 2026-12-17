"""Make a world file for the network's map (humpback.federation.world_map) from one
library's analysis.

    uv run --with umap-learn python scripts/make_world.py SOURCE OUT.json

SOURCE is a folder with three files copied from a server:
  clap.npy    the CLAP numbers, one row a track (DATA_DIR/sonic/clap-<name>.npy)
  clap.json   the tracks' audio ids, in the same order
  tracks.tsv  audio id, album key, and the track's three likeliest styles, tab-separated

What comes out is described in the network's specification (page 11, the map). Made the same way
from the same files it is the same file: every random choice is seeded.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

MODEL = "laion/clap-htsat-unfused"
DIMS = 64
CELLS = 1024
REGIONS = 30
SEED = 1


def kmeans(points: np.ndarray, count: int, rounds: int, rng: np.random.Generator) -> np.ndarray:
    """Centres for `count` cells: k-means++ to start, then Lloyd's rounds."""
    centres = np.empty((count, points.shape[1]), dtype=np.float32)
    centres[0] = points[rng.integers(len(points))]
    nearest = ((points - centres[0]) ** 2).sum(axis=1)
    for i in range(1, count):
        centres[i] = points[rng.choice(len(points), p=nearest / nearest.sum())]
        nearest = np.minimum(nearest, ((points - centres[i]) ** 2).sum(axis=1))
    for _ in range(rounds):
        cells = place(points, centres)
        for i in range(count):
            members = points[cells == i]
            if len(members):
                centres[i] = members.mean(axis=0)
            else:  # (an empty cell starts again at the point furthest from its centre)
                centres[i] = points[rng.integers(len(points))]
    return centres


def place(points: np.ndarray, centres: np.ndarray) -> np.ndarray:
    out = np.empty(len(points), dtype=np.int32)
    squares = (centres**2).sum(axis=1)
    for start in range(0, len(points), 20_000):
        block = points[start : start + 20_000]
        out[start : start + len(block)] = (squares - 2 * block @ centres.T).argmin(axis=1)
    return out


def named(styles: Counter[str]) -> str:
    """A cell's name: the two narrow genres most of its tracks are."""
    top = [style.split("---")[-1] for style, _ in styles.most_common(2)]
    return " · ".join(top)


def b64(array: np.ndarray) -> str:
    return base64.b64encode(array.tobytes()).decode()


def main(source: Path, out: Path) -> None:
    rng = np.random.default_rng(SEED)
    ids: list[str] = json.loads((source / "clap.json").read_text())
    about: dict[str, tuple[str, list[str]]] = {}
    for line in (source / "tracks.tsv").read_text().splitlines():
        audio_id, album, *styles = line.split("\t")
        about[audio_id] = (album, [s for s in styles if s])
    rows = [i for i, audio_id in enumerate(ids) if audio_id in about]
    numbers = np.load(source / "clap.npy", mmap_mode="r")[rows].astype(np.float32)
    numbers /= np.maximum(np.linalg.norm(numbers, axis=1, keepdims=True), 1e-9)
    print(f"{len(rows)} tracks")

    # 512 numbers to 64: the directions the library varies most along.
    mean = numbers.mean(axis=0)
    centred = numbers - mean
    _, vectors = np.linalg.eigh(centred.T @ centred)
    axes = np.ascontiguousarray(vectors[:, ::-1][:, :DIMS].T).astype("<f4")
    # (A direction's sign is arbitrary: fix it, so the file is the same every time.)
    axes *= np.where(axes[np.arange(DIMS), np.abs(axes).argmax(axis=1)] < 0, -1, 1)[:, None]
    # (As the file holds them, 16-bit floats, so a reader gets the same cells.)
    mean = mean.astype("<f2").astype(np.float32)
    axes = axes.astype("<f2").astype(np.float32)
    shrunk = (numbers - mean) @ axes.T
    # ...and each to 8 bits, between where nearly all tracks fall.
    low = np.percentile(shrunk, 0.5, axis=0).astype("<f4")
    high = np.percentile(shrunk, 99.5, axis=0).astype("<f4")
    small = np.clip(np.rint((shrunk - low) / (high - low) * 255), 0, 255).astype(np.float32)

    centres = np.clip(np.rint(kmeans(small, CELLS, 30, rng)), 0, 255).astype(np.uint8)
    cells = place(small, centres.astype(np.float32))
    sizes = np.bincount(cells, minlength=CELLS)
    print(f"cells: {sizes.min()} to {sizes.max()} tracks, {int((sizes == 0).sum())} empty")

    styles: dict[int, Counter[str]] = defaultdict(Counter)
    for row, cell in zip(rows, cells, strict=True):
        for weight, style in zip((3, 2, 1), about[ids[row]][1], strict=False):
            styles[int(cell)][style] += weight

    # Where each cell sits on the map.
    import umap  # (only this script needs it)

    flat = umap.UMAP(n_neighbors=15, min_dist=0.3, random_state=SEED).fit_transform(
        centres.astype(np.float32)
    )
    flat -= flat.min(axis=0)
    flat /= flat.max(axis=0)
    where = np.rint(flat * 65535).astype("<u2")

    # Regions: neighbouring cells on the map, some thirty of them.
    region_centres = kmeans(flat.astype(np.float32), REGIONS, 50, rng)
    regions = place(flat.astype(np.float32), region_centres).astype(np.uint8)
    region_names = []
    for region in range(REGIONS):
        total: Counter[str] = Counter()
        for cell in np.flatnonzero(regions == region):
            total.update(styles[int(cell)])
        region_names.append(named(total))

    world = {
        "format": 1,
        "model": MODEL,
        "dims": DIMS,
        "cells": CELLS,
        "made_from": {"servers": 1, "tracks": len(rows)},
        "mean": b64(mean.astype("<f2")),
        "axes": b64(axes.astype("<f2")),
        "low": b64(low),
        "high": b64(high),
        "centres": b64(centres),
        "where": b64(where),
        "names": [named(styles[cell]) for cell in range(CELLS)],
        "regions": b64(regions),
        "region_names": region_names,
    }
    body = json.dumps(world, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    out.write_text(body + "\n")
    print(f"{out}: {len(body) // 1000} KB, world {hashlib.sha256(body.encode()).hexdigest()[:16]}")
    print("regions:", "; ".join(region_names[:8]), "…")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
