"""The words on album covers: everything but the model itself."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from humpback_sonic import covers
from humpback_sonic.mel import Floats


def _finder(*spots: tuple[float, float, float, float]) -> covers.Finder:
    """Says there's writing at these places (pixels of the cover), however big it's shown."""

    def find(pixels: Floats) -> Floats:
        k = pixels.shape[0] / covers.WHOLE
        out = np.zeros(pixels.shape[:2], np.float32)
        for left, top, right, bottom in spots:
            x0, y0, x1, y1 = (round((v + covers.PAD) * k) for v in (left, top, right, bottom))
            out[y0:y1, x0:x1] = 0.9
        return out

    return find


COVER = np.full((covers.SIDE, covers.SIDE, 3), 200, np.uint8)


def test_areas_that_touch_are_one() -> None:
    likely = np.zeros((6, 8), np.float32)
    likely[0:4, 0] = likely[0:4, 4] = 0.5  # a U: two sides that meet at the bottom
    likely[3, 0:5] = 0.5
    likely[5, 7] = 1.0  # and a speck, only near it at a corner
    found = sorted(covers.areas(likely, 0.3))
    assert [a[:5] for a in found] == [(0, 0, 5, 4, 11), (7, 5, 8, 6, 1)]
    assert found[0][5] == pytest.approx(0.5)


def test_resized_keeps_what_it_shows() -> None:
    half = np.zeros((100, 100, 3), np.float32)
    half[:, 50:] = 100
    small = covers.resized(half, 32)
    assert small.shape == (32, 32, 3)
    assert small[:, :12].max() < 3 and small[:, 20:].min() > 97


def test_boxes_have_room_round_the_words() -> None:
    [box] = covers.words_on(COVER, _finder((200, 100, 400, 130)))
    # (The words, and at least the room asked for on every side.)
    assert box[0] < 170 and box[1] < 70 and box[2] > 430 and box[3] > 160
    assert box[0] > 130 and box[1] > 40 and box[2] < 470 and box[3] < 200


def test_words_near_an_edge_and_near_each_other() -> None:
    boxes = covers.words_on(COVER, _finder((30, 20, 200, 50), (230, 20, 420, 50)))
    assert len(boxes) == 1 and boxes[0][:2] == (0.0, 0.0)
    # Far apart, they stay two; and one along the whole side doesn't swallow the cover.
    assert len(covers.words_on(COVER, _finder((30, 20, 200, 50), (30, 500, 200, 530)))) == 2


def test_a_big_square_is_a_picture() -> None:
    assert covers.words_on(COVER, _finder((100, 100, 500, 500))) == []


def test_looking_at_the_covers_asked_about(tmp_path: Path) -> None:
    np.savez_compressed(tmp_path / "a.npz", pixels=COVER)
    np.savez_compressed(tmp_path / "small.npz", pixels=COVER[:10, :10])
    (tmp_path / "broken.npz").write_bytes(b"nothing of the kind")
    loaded = []

    def finder() -> covers.Finder:
        loaded.append(1)
        return _finder((200, 100, 400, 130))

    assert covers.look(tmp_path, finder, on=lambda: False) == 0
    assert covers.look(tmp_path, finder) == 3
    [box] = json.loads((tmp_path / "a.json").read_text())["boxes"]
    assert 0 < box[0] < 200 / 600 and 400 / 600 < box[2] < 1
    for name in ("small", "broken"):
        assert json.loads((tmp_path / f"{name}.json").read_text()) == {"boxes": None}
    # Nothing left: the model isn't loaded again.
    assert covers.look(tmp_path, finder) == 0 and len(loaded) == 1
