"""The mel spectrograms the models were trained on, in plain numpy.

Each model only understands the exact picture of sound it was trained with, so these follow
the originals closely: Essentia's `TensorflowInputMusiCNN` for Discogs-EffNet,
transformers' `ClapFeatureExtractor` for CLAP, and VGGish's log-mel for YAMNet.
tests/test_reference.py checks the first two against numbers made with those libraries.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import numpy as np
from numpy.typing import NDArray

Floats = NDArray[Any]  # float32 in practice; numpy's own types are too loose to say so

EFFNET_RATE = 16000
EFFNET_FRAME = 512
EFFNET_HOP = 256
EFFNET_BANDS = 96
EFFNET_FPS = EFFNET_RATE / EFFNET_HOP

YAMNET_RATE = 16000
YAMNET_FRAME = 400  # 25 ms
YAMNET_HOP = 160  # 10 ms
YAMNET_FFT = 512
YAMNET_BANDS = 64
YAMNET_PATCH = 96  # frames to a patch: 0.96 s
YAMNET_PATCH_HOP = 48  # a patch every 0.48 s
YAMNET_PATCH_S = YAMNET_PATCH_HOP * YAMNET_HOP / YAMNET_RATE

CLAP_RATE = 48000
CLAP_FFT = 1024
CLAP_HOP = 480
CLAP_BANDS = 64
CLAP_WINDOW = 480000  # 10 seconds: what the model takes at a time
CLAP_FRAMES = 1001


def _hz_to_slaney(hz: NDArray[np.float64]) -> NDArray[np.float64]:
    """Slaney's mel scale: linear below 1 kHz, logarithmic above."""
    mel = hz * 3.0 / 200.0
    log_region = hz >= 1000.0
    mel[log_region] = 15.0 + np.log(hz[log_region] / 1000.0) / (np.log(6.4) / 27.0)
    return mel


def _slaney_to_hz(mel: NDArray[np.float64]) -> NDArray[np.float64]:
    hz = mel * 200.0 / 3.0
    log_region = mel >= 15.0
    hz[log_region] = 1000.0 * np.exp((np.log(6.4) / 27.0) * (mel[log_region] - 15.0))
    return hz


def slaney_filters(bins: int, bands: int, rate: int, low: float, high: float) -> Floats:
    """Triangular mel filters on Slaney's scale, each with unit area (bins × bands)."""
    freqs = np.linspace(0.0, rate / 2.0, bins)
    edges = _slaney_to_hz(
        np.linspace(
            _hz_to_slaney(np.array([low]))[0], _hz_to_slaney(np.array([high]))[0], bands + 2
        )
    )
    widths = np.diff(edges)
    slopes = edges[None, :] - freqs[:, None]
    down = -slopes[:, :-2] / widths[:-1]
    up = slopes[:, 2:] / widths[1:]
    filters = np.maximum(0.0, np.minimum(down, up))
    filters *= 2.0 / (edges[2:] - edges[:-2])
    return filters.astype(np.float32)


@lru_cache(maxsize=1)
def _effnet_filters() -> Floats:
    return slaney_filters(EFFNET_FRAME // 2 + 1, EFFNET_BANDS, EFFNET_RATE, 0.0, 8000.0)


@lru_cache(maxsize=1)
def _clap_filters() -> Floats:
    return slaney_filters(CLAP_FFT // 2 + 1, CLAP_BANDS, CLAP_RATE, 50.0, 14000.0)


@lru_cache(maxsize=1)
def _yamnet_filters() -> Floats:
    """VGGish's mel filters: HTK's mel scale, 125 to 7500 Hz, triangles peaking at 1 (bins ×
    bands), and nothing from the lowest bin."""
    bins = YAMNET_FFT // 2 + 1

    def to_mel(hz: NDArray[np.float64]) -> NDArray[np.float64]:
        return 1127.0 * np.log(1.0 + hz / 700.0)

    spectrum = to_mel(np.linspace(0.0, YAMNET_RATE / 2.0, bins))
    edges = np.linspace(to_mel(np.array(125.0)), to_mel(np.array(7500.0)), YAMNET_BANDS + 2)
    low, centre, high = edges[:-2], edges[1:-1], edges[2:]
    rising = (spectrum[:, None] - low) / (centre - low)
    falling = (high - spectrum[:, None]) / (high - centre)
    filters = np.maximum(0.0, np.minimum(rising, falling))
    filters[0, :] = 0.0
    return filters.astype(np.float32)


def _frames(audio: Floats, size: int, hop: int, count: int) -> Floats:
    """`count` frames of `size` samples, `hop` apart, as a view (audio must be long enough)."""
    return np.lib.stride_tricks.sliding_window_view(audio, size)[::hop][:count]


def effnet_mel(audio: Floats) -> Floats:
    """16 kHz mono → (frames, 96) log-mel, 62.5 frames a second.

    As Essentia: frames of 512 centred on every 256th sample (the first on sample 0, the edges
    padded with silence), a Hann window, the power in 96 mel bands up to 8 kHz, then
    log10(1 + 10000·x).
    """
    half = EFFNET_FRAME // 2
    count = int(np.ceil(len(audio) / EFFNET_HOP))
    if count == 0:
        return np.zeros((0, EFFNET_BANDS), np.float32)
    padded = np.concatenate(
        [
            np.zeros(half, np.float32),
            audio.astype(np.float32, copy=False),
            np.zeros(EFFNET_FRAME, np.float32),
        ]
    )
    window = np.hanning(EFFNET_FRAME).astype(np.float32)
    out = np.empty((count, EFFNET_BANDS), np.float32)
    filters = _effnet_filters()
    for start in range(0, count, 4096):  # in pieces: a long track's frames are a lot of memory
        piece = _frames(padded[start * EFFNET_HOP :], EFFNET_FRAME, EFFNET_HOP, 4096)
        piece = piece[: count - start]
        power = np.abs(np.fft.rfft(piece * window, axis=1)).astype(np.float32) ** 2
        out[start : start + len(piece)] = np.log10(1.0 + 10000.0 * (power @ filters))
    return out


def clap_mel(window: Floats) -> Floats:
    """Ten seconds at 48 kHz mono → (1001, 64) log-mel in dB, as CLAP's own feature extractor.

    Shorter audio is repeated until it fills the ten seconds ("repeatpad").
    """
    audio = window.astype(np.float32, copy=False)
    if len(audio) < CLAP_WINDOW:
        audio = np.tile(audio, int(np.ceil(CLAP_WINDOW / max(1, len(audio)))))
    audio = audio[:CLAP_WINDOW]
    padded = np.pad(audio, CLAP_FFT // 2, mode="reflect")
    # A periodic Hann window, as transformers' window_function makes it.
    hann = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(CLAP_FFT) / CLAP_FFT)).astype(np.float32)
    frames = _frames(padded, CLAP_FFT, CLAP_HOP, CLAP_FRAMES)
    power = np.abs(np.fft.rfft(frames * hann, axis=1)).astype(np.float32) ** 2
    mel = np.maximum(power @ _clap_filters(), 1e-10)
    return (10.0 * np.log10(mel)).astype(np.float32)


def yamnet_patches(audio: Floats) -> Floats:
    """16 kHz mono → (patches, 96, 64): log-mel as VGGish makes it (frames of 400 samples every
    160, a periodic Hann window, the magnitude in 64 mel bands, then log(x + 0.01)), cut into
    0.96 s patches every 0.48 s. Under one patch: none."""
    sound = audio.astype(np.float32, copy=False)
    count = 1 + (len(sound) - YAMNET_FRAME) // YAMNET_HOP if len(sound) >= YAMNET_FRAME else 0
    if count < YAMNET_PATCH:
        return np.zeros((0, YAMNET_PATCH, YAMNET_BANDS), np.float32)
    hann = (0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(YAMNET_FRAME) / YAMNET_FRAME)).astype(
        np.float32
    )
    frames = _frames(sound, YAMNET_FRAME, YAMNET_HOP, count)
    magnitude = np.abs(np.fft.rfft(frames * hann, YAMNET_FFT, axis=1)).astype(np.float32)
    logmel = np.log(magnitude @ _yamnet_filters() + 0.01).astype(np.float32)
    starts = range(0, count - YAMNET_PATCH + 1, YAMNET_PATCH_HOP)
    return np.stack([logmel[s : s + YAMNET_PATCH] for s in starts])
