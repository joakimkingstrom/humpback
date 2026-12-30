"""Where the words are on album covers, for Humpback's quiz to hide them.

Humpback puts the covers it wants looked at in `covers/` beside the results file, each as plain
pixels (`<name>.npz`, its `pixels` 600 by 600 by 3), since this program's FFmpeg reads music
only. What's found goes beside each as `<name>.json`: `{"boxes": [[left, top, right, bottom],
...]}`, 0 to 1 of the cover's sides, with room to spare round the words (`null`: it couldn't be
looked at). Humpback reads those and takes both files away. The folder is made here, so one that's
there says this program knows how.

The finder is PaddleOCR's (PP-OCRv4's text detection): it says how likely each pixel is to be the
middle of some writing. It's shown the cover at four sizes, as it misses the biggest letters at a
big size and the smallest at a small one. A box too many only hides a little more of the
cover, and a word that peeks out gives the answer away, so it leans towards hiding."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from humpback_sonic import models
from humpback_sonic.mel import Floats

FOLDER = "covers"
EVERY = 20.0  # seconds between looks for covers to do
AGAIN = 600.0  # after something went wrong (no way to the finder's file, say)

SIDE = 600  # the covers' size
PAD = 90  # room round it, so writing at its edge is found
WHOLE = SIDE + 2 * PAD
SIZES = (320, 480, 736, 960)  # what the finder's shown (it wants multiples of 32)
LIKELY = 0.3  # a pixel that may be writing
SURE = 0.6  # an area that is, on average
LEAST = 30  # pixels
# A line of writing is long and thin. An area this thick (of the cover's side) is a picture; one
# somewhat thick is writing only when the finder's sure, and it fills its box.
THICK = 0.3
THICKISH = 0.17
# How far beyond the finder's area the box goes: it marks the middle of the letters.
ROOM = 10.0
ROOM_SHARE = 0.75  # and this much of the area's height
NEAR = 12.0  # boxes this close become one,
WASTE = 1.45  # if it isn't bigger than this many times the two
EDGE = 18.0  # a box this near the cover's edge goes up to it

Box = tuple[float, float, float, float]  # left, top, right, bottom
Finder = Callable[[Floats], Floats]


@cache
def _weights(size: int, to: int) -> Floats:
    """How much of each of `size` pixels goes into each of `to` (Lanczos, as Pillow does it)."""
    scale = size / to
    wide = max(scale, 1.0)
    middle = (np.arange(to) + 0.5) * scale
    x = (np.arange(size)[None, :] + 0.5 - middle[:, None]) / wide
    w = np.where(np.abs(x) < 3, np.sinc(x) * np.sinc(x / 3), 0.0)
    return (w / w.sum(axis=1, keepdims=True)).astype(np.float32)


def resized(pixels: Floats, to: int) -> Floats:
    """A square picture (side, side, 3) at another size."""
    w = _weights(pixels.shape[0], to)
    out = np.einsum("ij,jkc->ikc", w, pixels, optimize=True)
    return np.asarray(np.einsum("ij,kjc->kic", w, out, optimize=True), np.float32)


def areas(likely: Floats, over: float) -> list[tuple[int, int, int, int, int, float]]:
    """The connected areas above `over`: left, top, right, bottom, how many pixels, and how likely
    they are on average. Row by row: each run of pixels joins those it touches in the row above."""
    parent: list[int] = []
    runs: list[tuple[int, int, int, float]] = []  # row, start, end, sum

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    on = likely > over
    above: list[int] = []
    for y in np.flatnonzero(on.any(axis=1)).tolist():
        edges = np.flatnonzero(np.diff(np.concatenate(([0], on[y].astype(np.int8), [0]))))
        above = [i for i in above if runs[i][0] == y - 1]
        here: list[int] = []
        for start, end in zip(edges[::2].tolist(), edges[1::2].tolist(), strict=True):
            me = len(runs)
            runs.append((y, start, end, float(likely[y, start:end].sum())))
            parent.append(me)
            here.append(me)
            for other in above:
                if runs[other][1] < end and start < runs[other][2]:
                    parent[root(other)] = root(me)
        above = here
    found: dict[int, list[float]] = {}
    for i, (y, start, end, total) in enumerate(runs):
        a = found.setdefault(root(i), [start, y, end, y + 1, 0, 0.0])
        a[0], a[1] = min(a[0], start), min(a[1], y)
        a[2], a[3] = max(a[2], end), max(a[3], y + 1)
        a[4] += end - start
        a[5] += total
    return [
        (int(a[0]), int(a[1]), int(a[2]), int(a[3]), int(a[4]), a[5] / a[4]) for a in found.values()
    ]


def _area(b: Box) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _shared(a: Box, b: Box) -> Box:
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def joined(boxes: list[Box]) -> list[Box]:
    """Boxes near each other as one (a title's words, a line's letters), unless that hides much
    more than they do."""
    out = list(boxes)
    again = True
    while again:
        again = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                both = _shared(a, b)
                if both[0] - both[2] >= NEAR or both[1] - both[3] >= NEAR:
                    continue
                one = min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])
                if _area(one) <= WASTE * (_area(a) + _area(b) - _area(both)):
                    out[i] = one
                    del out[j]
                    again = True
                    break
            if again:
                break
    return out


def words_on(pixels: Any, find: Finder) -> list[Box]:
    """Where a cover's words are, as boxes in pixels of its SIDE."""
    cover = np.asarray(pixels, np.float32)
    if cover.shape != (SIDE, SIDE, 3):
        raise ValueError(f"a cover of {cover.shape}, not {SIDE} by {SIDE}")
    whole = np.empty((WHOLE, WHOLE, 3), np.float32)
    whole[:] = cover.reshape(-1, 3).mean(axis=0)
    whole[PAD:-PAD, PAD:-PAD] = cover
    boxes: list[Box] = []
    for size in SIZES:
        k = WHOLE / size
        for left, top, right, bottom, count, sure in areas(find(resized(whole, size)), LIKELY):
            if count < LEAST or sure < SURE:
                continue
            thick = min(right - left, bottom - top) * k
            full = count / ((right - left) * (bottom - top))
            if thick > THICK * SIDE or (thick > THICKISH * SIDE and (sure < 0.8 or full < 0.6)):
                continue
            room = ROOM + ROOM_SHARE * thick
            box = (
                max(0.0, left * k - PAD - room),
                max(0.0, top * k - PAD - room),
                min(float(SIDE), right * k - PAD + room),
                min(float(SIDE), bottom * k - PAD + room),
            )
            if box[2] > box[0] and box[3] > box[1]:
                boxes.append(box)
    return [
        (
            0.0 if b[0] < EDGE else b[0],
            0.0 if b[1] < EDGE else b[1],
            float(SIDE) if b[2] > SIDE - EDGE else b[2],
            float(SIDE) if b[3] > SIDE - EDGE else b[3],
        )
        for b in joined(boxes)
    ]


def waiting(folder: Path) -> list[Path]:
    """The covers not looked at yet."""
    return sorted(p for p in folder.glob("*.npz") if not p.with_suffix(".json").exists())


def look(folder: Path, finder: Callable[[], Finder], on: Callable[[], bool] = lambda: True) -> int:
    """Look at the covers waiting (`finder` is only called when there are some). Returns how
    many."""
    done = 0
    find: Finder | None = None
    for path in waiting(folder):
        if not on():
            break
        find = find or finder()
        boxes: list[list[float]] | None
        try:
            with np.load(path) as kept:
                found = words_on(kept["pixels"], find)
            boxes = [[round(v / SIDE, 4) for v in box] for box in found]
        except FileNotFoundError:  # (taken away meanwhile)
            continue
        except Exception as exc:  # (a broken file: said so, and not tried for ever)
            print(f"The cover {path.name} couldn't be looked at ({exc}).", flush=True)
            boxes = None
        partial = path.with_suffix(".part")
        partial.write_text(json.dumps({"boxes": boxes}))
        partial.replace(path.with_suffix(".json"))
        done += 1
    return done


def keep_looking(results: Path, models_folder: Path | None, on: Callable[[], bool]) -> None:
    """Look at covers as they come, beside the analysis (a first look at the music can take
    days), one at a time, while `on` says so."""
    folder = results / FOLDER
    # (An Event's wait, not time.sleep: that's the watch loop's to fake in tests.)
    rest = threading.Event()

    def run() -> None:
        while True:
            pause = EVERY
            try:
                folder.mkdir(exist_ok=True)
                if on() and (done := look(folder, lambda: models.Writing(models_folder).find, on)):
                    print(f"Looked for words on {done} album covers.", flush=True)
            except Exception as exc:
                print(f"Album covers couldn't be looked at ({exc}); later.", flush=True)
                pause = AGAIN
            rest.wait(pause)

    threading.Thread(target=run, name="covers", daemon=True).start()
