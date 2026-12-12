"""A track's loudness along it, worked out from its sound."""

from __future__ import annotations

import numpy as np

from humpback.levels import POINTS, QUIETEST, measure


def test_levels_follow_the_sound() -> None:
    rate = 4000
    t = np.arange(rate * 4) / rate
    tone = np.sin(2 * np.pi * 220 * t)
    # A quiet half, then a loud one, then silence.
    sound = np.concatenate([tone * 0.05, tone * 0.8, np.zeros(rate * 4)])
    levels = measure((sound * 32767).astype("<i2").tobytes())
    assert len(levels) == POINTS
    quiet, loud, silent = levels[10], levels[60], levels[-5]
    assert silent == QUIETEST
    assert 23 < loud - quiet < 25  # 0.8 against 0.05 is 24 dB
    assert -6 < loud < -4  # a sine at 0.8: about -5 dB


def test_too_little_sound_has_no_levels() -> None:
    assert measure(b"") == []
    assert measure(b"\x00\x01" * 20) == []
