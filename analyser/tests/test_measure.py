from __future__ import annotations

import numpy as np
import pytest

from humpback_sonic import measure, mel

from .conftest import tone

RATE = 48000


def stats(left: np.ndarray, right: np.ndarray) -> dict[str, float]:
    s = measure.StreamStats()
    stereo = np.stack([left, right], axis=1).astype(np.float32)
    for start in range(0, len(stereo), 7001):  # in uneven pieces, as a decoder gives them
        s.feed(stereo[start : start + 7001])
    return s.results()


def test_loudness_of_a_sine_is_what_bs1770_says() -> None:
    # A 997 Hz sine of peak 0.1 in both channels reads -20 LUFS (the standard's own example,
    # scaled).
    sine = tone(997, 10, RATE, 0.1)
    r = stats(sine, sine)
    assert r["loudness_lufs"] == pytest.approx(-20.0, abs=0.1)
    assert r["loudness_range_lu"] == pytest.approx(0.0, abs=0.1)
    assert r["peak_dbfs"] == pytest.approx(-20.0, abs=0.1)
    assert r["crest_db"] == pytest.approx(3.01, abs=0.1)
    assert r["clipped_share"] == 0


def test_loudness_ignores_silence_around_the_music() -> None:
    sine = tone(997, 10, RATE, 0.1)
    padded = np.concatenate(
        [np.zeros(RATE * 10, np.float32), sine, np.zeros(RATE * 10, np.float32)]
    )
    assert stats(padded, padded)["loudness_lufs"] == pytest.approx(-20.0, abs=0.2)


def test_stereo_width() -> None:
    sine = tone(440, 2, RATE)
    assert stats(sine, sine)["stereo_width"] == pytest.approx(0.0, abs=1e-6)
    assert stats(sine, sine)["stereo_correlation"] == pytest.approx(1.0, abs=1e-6)
    assert stats(sine, -sine)["stereo_width"] == pytest.approx(1.0, abs=1e-6)
    noise = np.random.default_rng(1).normal(0, 0.1, (2, RATE * 2)).astype(np.float32)
    assert stats(noise[0], noise[1])["stereo_width"] == pytest.approx(0.5, abs=0.05)


def test_clipping_is_counted() -> None:
    square = np.sign(tone(100, 1, RATE)).astype(np.float32)
    assert stats(square, square)["clipped_share"] > 0.99


def lowpassed_noise(cutoff: float, seconds: float = 6) -> np.ndarray:
    noise = np.random.default_rng(0).normal(0, 0.1, int(RATE * seconds))
    spectrum = np.fft.rfft(noise)
    spectrum[np.fft.rfftfreq(len(noise), 1 / RATE) > cutoff] = 0
    return np.fft.irfft(spectrum).astype(np.float32)


@pytest.mark.parametrize("cutoff", [16000, 19000])
def test_cutoff_finds_where_a_lossy_file_stops(cutoff: int) -> None:
    found = measure.spectrum_measures(lowpassed_noise(cutoff), 44100)["cutoff_hz"]
    assert found == pytest.approx(cutoff, abs=300)


def test_cutoff_is_capped_by_the_files_own_rate() -> None:
    found = measure.spectrum_measures(lowpassed_noise(24000), 44100)["cutoff_hz"]
    assert 21000 < found <= 22050


def test_bass_shares() -> None:
    low = measure.spectrum_measures(tone(40, 4, RATE), RATE)
    mid = measure.spectrum_measures(tone(120, 4, RATE), RATE)
    high = measure.spectrum_measures(tone(3000, 4, RATE), RATE)
    assert low["sub_bass_share"] > 0.9
    assert mid["bass_share"] > 0.9
    assert high["sub_bass_share"] + high["bass_share"] < 0.01
    assert high["centroid_hz"] == pytest.approx(3000, rel=0.02)


def scale(root_hz: float, steps: list[int], rate: int = 16000) -> np.ndarray:
    notes = [tone(root_hz * 2 ** (s / 12), 0.6, rate) for s in steps]
    # The tonic and the fifth held underneath, so the key is unambiguous.
    melody = np.concatenate(notes * 3)
    drone = tone(root_hz / 2, len(melody) / rate, rate) + 0.5 * tone(
        root_hz * 0.75, len(melody) / rate, rate
    )
    return (melody + drone).astype(np.float32)


def test_key_of_a_scale() -> None:
    major = [0, 2, 4, 5, 7, 9, 11, 12]
    minor = [0, 2, 3, 5, 7, 8, 10, 12]
    c = measure.key(scale(261.63, major))
    assert (c["key"], c["mode"]) == ("C", "major")
    a = measure.key(scale(220.0, minor))
    assert (a["key"], a["mode"]) == ("A", "minor")
    f_sharp = measure.key(scale(185.0, major))
    assert (f_sharp["key"], f_sharp["mode"]) == ("F#", "major")


def test_key_of_bass_notes_a_semitone_apart() -> None:
    # 65.4 Hz (C) and 69.3 Hz (C#) are 4 Hz apart: the frames have to be long enough to tell.
    assert measure.key(scale(65.41 * 2, [0, 4, 7, 12]))["key"] == "C"
    assert measure.key(scale(69.30 * 2, [0, 4, 7, 12]))["key"] == "C#"


@pytest.mark.parametrize("bpm", [90, 120, 150])
def test_tempo_of_a_click_track(bpm: int) -> None:
    rate = 16000
    audio = np.zeros(rate * 30, np.float32)
    click = (np.random.default_rng(0).normal(0, 0.5, 400) * np.hanning(400)).astype(np.float32)
    for beat in np.arange(0, 29.5, 60 / bpm):
        at = int(beat * rate)
        audio[at : at + 400] += click
    r = measure.rhythm(mel.effnet_mel(audio))
    assert r["tempo_bpm"] == pytest.approx(bpm, rel=0.03)
    assert r["onsets_per_s"] == pytest.approx(bpm / 60, rel=0.15)


def test_no_tempo_when_nothing_repeats() -> None:
    # A steady hiss has no beat: the best "repeat" is an end of what's looked for, which
    # used to come out as a tempo of 250 (or 40).
    hiss = np.random.default_rng(1).normal(0, 0.1, 16000 * 30).astype(np.float32)
    swell = hiss * np.linspace(0.05, 1.0, len(hiss), dtype=np.float32)
    for audio in (hiss, swell):
        r = measure.rhythm(mel.effnet_mel(audio))
        assert "tempo_bpm" not in r or 41 < r["tempo_bpm"] < 249


def test_bounds_and_fade_out() -> None:
    silence = np.zeros(RATE, np.float32)
    cold = np.concatenate([silence, tone(440, 4, RATE), silence * 2])
    r = measure.bounds(cold)
    assert r["start_s"] == pytest.approx(1.0, abs=0.06)
    assert r["end_s"] == pytest.approx(5.0, abs=0.06)
    assert r["fade_out_s"] < 0.2

    fade = tone(440, 10, RATE) * np.concatenate([np.ones(RATE * 4), np.linspace(1, 0, RATE * 6)])
    assert measure.bounds(fade.astype(np.float32))["fade_out_s"] > 2.0


def test_short_or_silent_audio_gives_nothing_rather_than_nonsense() -> None:
    assert measure.spectrum_measures(np.zeros(100, np.float32), RATE) == {}
    assert measure.spectrum_measures(np.zeros(RATE, np.float32), RATE) == {}
    assert measure.key(np.zeros(16000 * 2, np.float32)) == {}
    assert measure.bounds(np.zeros(RATE, np.float32)) == {}
    assert measure.rhythm(np.zeros((2000, 96), np.float32)) == {}
    assert measure.StreamStats().results() == {}
