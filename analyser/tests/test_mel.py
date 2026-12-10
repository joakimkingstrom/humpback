from __future__ import annotations

import numpy as np
import pytest

from humpback_sonic import mel

from .conftest import tone


def test_effnet_mel_shape_and_scale() -> None:
    frames = mel.effnet_mel(tone(1000, 2, 16000, 0.5))
    assert frames.shape == (125, 96)
    assert frames.dtype == np.float32
    # A 1 kHz tone lights up the band around 1 kHz and nothing far from it.
    loudest = int(frames[60].argmax())
    assert 20 < loudest < 40
    assert frames[60, 90] < 0.01
    assert mel.effnet_mel(np.zeros(16000, np.float32)).max() == 0
    assert mel.effnet_mel(np.zeros(0, np.float32)).shape == (0, 96)


def test_effnet_mel_is_the_same_in_pieces() -> None:
    audio = np.random.default_rng(0).normal(0, 0.1, 16000 * 70).astype(np.float32)
    whole = mel.effnet_mel(audio)
    assert len(whole) > 4096  # more than one piece
    start = mel.effnet_mel(audio[: 16000 * 5])
    np.testing.assert_allclose(whole[:300], start[:300], rtol=1e-4, atol=1e-5)


def test_clap_mel_shape_and_padding() -> None:
    window = tone(1000, 10, 48000, 0.5)
    full = mel.clap_mel(window)
    assert full.shape == (1001, 64)
    assert full.dtype == np.float32
    # Three seconds are repeated to fill the ten.
    short = mel.clap_mel(window[: 48000 * 3])
    assert short.shape == (1001, 64)
    assert float(np.abs(short[50:950] - full[50:950]).mean()) < 0.5
    assert mel.clap_mel(np.zeros(480000, np.float32)).max() == pytest.approx(-100.0)


def test_filters_have_unit_area() -> None:
    filters = mel.slaney_filters(513, 64, 48000, 50, 14000)
    hz_per_bin = 24000 / 512
    np.testing.assert_allclose(filters.sum(axis=0) * hz_per_bin, 1.0, rtol=0.2)
    assert (filters >= 0).all()
