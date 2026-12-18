"""A track's loudness along it, worked out from its sound."""

from __future__ import annotations

import numpy as np

from humpback.levels import LONG_QUIET_DB, POINTS, QUIETEST, edges, measure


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


def test_the_intro_and_the_ending_are_measured_finely_for_fades() -> None:
    rate = 4000
    t = np.arange(rate * 60) / rate
    tone = np.sin(2 * np.pi * 220 * t) * 0.5
    # A minute: two quiet seconds in, then loud, fading out over its last ten seconds.
    shape = np.ones_like(t)
    shape[: rate * 2] = 0.05
    shape[-rate * 10 :] = np.linspace(1, 0, rate * 10)
    sound = ((tone * shape) * 32767).astype("<i2").tobytes()
    start, end = edges(sound)
    # Every half second of the first and last 30, at each half second's middle.
    assert len(start) == len(end) == 60
    assert [p[1] for p in start[:3]] == [0.25, 0.75, 1.25]
    # The quiet intro is about 26 dB under the rest (0.05 against 1), then it's at the level.
    assert start[0][0] < -20 and abs(start[6][0]) < 2
    # The ending falls away towards silence, and is at the level 15 seconds back.
    assert end[0][0] < -20 and end[0][0] < end[4][0] < end[12][0]
    assert abs(end[30][0]) < 2


def test_too_little_sound_has_no_ramps() -> None:
    assert edges(b"") == ([], [])
    assert edges(b"\x00\x00" * 8000) == ([], [])  # (silence)


def test_a_long_quiet_ending_is_followed_back_as_far_as_it_stays_quiet() -> None:
    rate = 4000
    t = np.arange(rate * 300) / rate
    tone = np.sin(2 * np.pi * 220 * t) * 0.5
    # Five minutes: loud, then rain (far quieter) for its last two.
    shape = np.ones_like(t)
    shape[-rate * 120 :] = 0.01
    sound = ((tone * shape) * 32767).astype("<i2").tobytes()
    start, end = edges(sound)
    assert len(start) == 60  # (the intro as ever)
    # Back past the 30 seconds, to where the music is: the first loud half second ends it.
    assert all(db < LONG_QUIET_DB for db, _ in end[:-1])
    assert end[-1][0] >= LONG_QUIET_DB and 120 < end[-1][1] < 121


def test_an_ending_quiet_all_through_stops_at_half_the_track() -> None:
    rate = 4000
    t = np.arange(rate * 100) / rate
    tone = np.sin(2 * np.pi * 220 * t) * 0.5
    shape = np.ones_like(t)
    shape[-rate * 80 :] = 0.01
    _, end = edges(((tone * shape) * 32767).astype("<i2").tobytes())
    assert len(end) == 100 and end[-1][1] == 49.75


def test_a_fade_out_shorter_than_30_seconds_keeps_the_usual_ramp() -> None:
    rate = 4000
    t = np.arange(rate * 300) / rate
    tone = np.sin(2 * np.pi * 220 * t) * 0.5
    shape = np.ones_like(t)
    shape[-rate * 20 :] = 0.01
    _, end = edges(((tone * shape) * 32767).astype("<i2").tobytes())
    assert len(end) == 60
