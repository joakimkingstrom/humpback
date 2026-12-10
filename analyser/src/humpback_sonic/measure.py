"""Measurements straight from the sound: no models, just arithmetic.

They're estimates, good for comparing tracks and for filters, not laboratory figures:
loudness follows ITU-R BS.1770 closely (within a few tenths of a LU of FFmpeg's ebur128), the
key and tempo are the usual simple methods and are sometimes wrong (the tempo by a factor of
two, the key by a fifth or its relative).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray

from humpback_sonic.mel import EFFNET_FPS, Floats

RATE = 48000
_SEGMENT = 4800  # 100 ms: loudness blocks are built from these

# BS.1770's K-weighting at 48 kHz: a high shelf, then a high-pass.
_K_SHELF = (
    (1.53512485958697, -2.69169618940638, 1.19839281085285),
    (1.0, -1.69065929318241, 0.73248077421585),
)
_K_HIGHPASS = ((1.0, -2.0, 1.0), (1.0, -1.99004745483398, 0.99007225036621))

KEYS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
# Krumhansl and Kessler's key profiles: how much each pitch class belongs in a key.
_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def _k_weighting() -> NDArray[np.float64]:
    """|H(f)|² of the K-weighting at a 100 ms segment's FFT bins, with Parseval's factors."""
    w = np.exp(-2j * np.pi * np.arange(_SEGMENT // 2 + 1) / _SEGMENT)
    gain = np.ones(len(w))
    for b, a in (_K_SHELF, _K_HIGHPASS):
        h = (b[0] + b[1] * w + b[2] * w**2) / (a[0] + a[1] * w + a[2] * w**2)
        gain *= np.abs(h) ** 2
    gain[1:-1] *= 2.0  # the negative frequencies
    return gain / _SEGMENT**2


_K = _k_weighting()


def _db(x: float) -> float:
    return float(10.0 * np.log10(max(x, 1e-12)))


class StreamStats:
    """What needs both channels and every sample, gathered while the file is decoded, so the
    stereo sound never has to be kept: loudness, peak, clipping and stereo width."""

    def __init__(self) -> None:
        self._rest = np.zeros((0, 2), np.float32)
        self._powers: list[NDArray[np.float64]] = []  # K-weighted power per 100 ms, both channels
        self.samples = 0
        self.peak = 0.0
        self.clipped = 0
        self._ll = self._rr = self._lr = 0.0

    def feed(self, stereo: Floats) -> None:
        """More sound: (samples, 2) at 48 kHz."""
        self.samples += len(stereo)
        absolute = np.abs(stereo)
        self.peak = max(self.peak, float(absolute.max(initial=0.0)))
        self.clipped += int((absolute >= 0.999).any(axis=1).sum())
        left, right = stereo[:, 0].astype(np.float64), stereo[:, 1].astype(np.float64)
        self._ll += float(left @ left)
        self._rr += float(right @ right)
        self._lr += float(left @ right)

        data = np.concatenate([self._rest, stereo]) if len(self._rest) else stereo
        whole = len(data) // _SEGMENT
        if whole:
            segments = data[: whole * _SEGMENT].reshape(whole, _SEGMENT, 2)
            spectrum = np.abs(np.fft.rfft(segments, axis=1)) ** 2  # (whole, bins, 2)
            self._powers.append(np.einsum("sbc,b->s", spectrum, _K))
        self._rest = data[whole * _SEGMENT :].copy()

    def _block_loudness(self, segments: int) -> NDArray[np.float64]:
        powers = np.concatenate(self._powers) if self._powers else np.zeros(0)
        if len(powers) < segments:
            return np.zeros(0)
        blocks = np.convolve(powers, np.ones(segments) / segments, mode="valid")
        return -0.691 + 10.0 * np.log10(np.maximum(blocks, 1e-12))

    def results(self) -> dict[str, float]:
        out: dict[str, float] = {}
        # Integrated loudness: 400 ms blocks, gated at -70 LUFS and then 10 LU under the mean.
        momentary = self._block_loudness(4)
        loud = momentary[momentary > -70.0]
        if len(loud):
            mean = 10.0 * np.log10(np.mean(10.0 ** (loud / 10.0)))
            loud = loud[loud > mean - 10.0]
            out["loudness_lufs"] = float(10.0 * np.log10(np.mean(10.0 ** (loud / 10.0))))
        # Loudness range: 3 s blocks, gated at -70 and 20 LU under the mean; 10th to 95th centile.
        short = self._block_loudness(30)
        short = short[short > -70.0]
        if len(short):
            mean = 10.0 * np.log10(np.mean(10.0 ** (short / 10.0)))
            short = short[short > mean - 20.0]
            low, high = np.percentile(short, [10, 95])
            out["loudness_range_lu"] = float(high - low)
        if self.samples:
            rms = (self._ll + self._rr) / (2 * self.samples)
            out["peak_dbfs"] = _db(self.peak**2)
            out["crest_db"] = _db(self.peak**2) - _db(rms)
            out["clipped_share"] = self.clipped / self.samples
            if self._ll > 0 and self._rr > 0:
                out["stereo_correlation"] = self._lr / float(np.sqrt(self._ll * self._rr))
            mid = self._ll + self._rr + 2 * self._lr
            side = self._ll + self._rr - 2 * self._lr
            if mid + side > 0:
                out["stereo_width"] = side / (mid + side)  # 0 mono … 0.5 unrelated channels
        return out


def spectrum_measures(mono: Floats, source_rate: int) -> dict[str, float]:
    """From the mono sound at 48 kHz: where the energy sits, how noisy it is, and where the
    frequencies stop (a lossy file's give-away)."""
    size, hop = 4096, 2048
    if len(mono) < size:
        return {}
    window = np.hanning(size).astype(np.float32)
    freqs = np.fft.rfftfreq(size, 1.0 / RATE)
    band = (freqs >= 300) & (freqs <= 8000)
    power_sum = np.zeros(len(freqs))
    flatness: list[NDArray[np.float64]] = []
    count = 0
    frames = np.lib.stride_tricks.sliding_window_view(mono, size)[::hop]
    for start in range(0, len(frames), 512):
        piece = np.abs(np.fft.rfft(frames[start : start + 512] * window, axis=1)).astype(np.float64)
        power = piece**2
        power_sum += power.sum(axis=0)
        count += len(piece)
        in_band = power[:, band] + 1e-20
        flatness.append(np.exp(np.log(in_band).mean(axis=1)) / in_band.mean(axis=1))
    ltas = power_sum / count
    out: dict[str, float] = {}

    audible = (freqs >= 20) & (freqs <= 20000)
    total = float(ltas[audible].sum())
    if total <= 0:
        return {}
    out["sub_bass_share"] = float(ltas[(freqs >= 20) & (freqs < 60)].sum()) / total
    out["bass_share"] = float(ltas[(freqs >= 60) & (freqs < 250)].sum()) / total
    out["centroid_hz"] = float((ltas[audible] * freqs[audible]).sum() / total)
    out["flatness"] = float(np.median(np.concatenate(flatness)))

    # Where the frequencies stop: the highest one still within 65 dB of the 1–4 kHz level, on a
    # spectrum smoothed over about 250 Hz. A file from a lossy source stops at 16–20 kHz.
    smooth = np.convolve(ltas, np.ones(21) / 21, mode="same")
    level = 10.0 * np.log10(np.maximum(smooth, 1e-30))
    reference = float(np.median(level[(freqs >= 1000) & (freqs <= 4000)]))
    nyquist = min(RATE, source_rate or RATE) / 2
    above = np.nonzero((level >= reference - 65.0) & (freqs <= nyquist))[0]
    if len(above):
        out["cutoff_hz"] = float(freqs[above[-1]])

    return out


def key(mono16: Floats) -> dict[str, float | str]:
    """The key, from the mono sound at 16 kHz: fold the notes from 55 Hz to 2 kHz onto the
    twelve pitch classes, and see which key's profile fits best.

    Half-second frames, so that neighbouring bass notes (a few Hz apart) fall in different
    bins; each bin counts for the note it's nearest, less the further off pitch it is.
    """
    size, hop, rate = 8192, 4096, 16000
    if len(mono16) < size:
        return {}
    window = np.hanning(size).astype(np.float32)
    freqs = np.fft.rfftfreq(size, 1.0 / rate)
    tonal = (freqs >= 55) & (freqs <= 2000)
    semitones = 12 * np.log2(freqs[tonal] / 261.6256)
    nearest = np.round(semitones)
    weight = np.cos((semitones - nearest) * np.pi) ** 2  # 1 on the note, 0 halfway to the next
    # A semitone spans more bins the higher it is: share its weight between them.
    weight /= np.bincount((nearest - nearest.min()).astype(int), weights=weight)[
        (nearest - nearest.min()).astype(int)
    ]
    classes = nearest.astype(int) % 12
    chroma = np.zeros(12)
    frames = np.lib.stride_tricks.sliding_window_view(mono16, size)[::hop]
    for start in range(0, len(frames), 256):
        magnitude = np.abs(np.fft.rfft(frames[start : start + 256] * window, axis=1))[:, tonal]
        chroma += np.bincount(classes, weights=magnitude.sum(axis=0) * weight, minlength=12)
    if chroma.std() == 0:
        return {}
    best = (-2.0, 0, "major")
    for mode, profile in (("major", _MAJOR), ("minor", _MINOR)):
        for tonic in range(12):
            fit = float(np.corrcoef(chroma, np.roll(profile, tonic))[0, 1])
            if fit > best[0]:
                best = (fit, tonic, mode)
    return {"key": KEYS[best[1]], "mode": best[2], "key_strength": best[0]}


def bounds(mono: Floats) -> dict[str, float]:
    """Where the sound really starts and ends, and how long it takes to die away at the end
    (a long fade-out, or under a second for a cold ending)."""
    return bounds_of(block_power(mono, RATE // BLOCKS_PER_S))


# Where the sound starts and ends is told to this fineness: 50 ms.
BLOCKS_PER_S = 20


def block_power(mono: Floats, block: int) -> Any:
    """The mean power of each whole block of this many samples."""
    whole = len(mono) // block
    # (Summed block by block: squaring the whole track at once takes hundreds of megabytes.)
    blocks = mono[: whole * block].reshape(whole, block)
    return np.einsum("ij,ij->i", blocks, blocks, dtype=np.float64) / block


def bounds_of(power: Any) -> dict[str, float]:
    """The same from the track's power, 50 ms at a time."""
    if len(power) < 4:
        return {}
    level = 10.0 * np.log10(np.maximum(power, 1e-12))
    sounding = np.nonzero(level > -60.0)[0]
    if not len(sounding):
        return {}
    start, end = int(sounding[0]), int(sounding[-1]) + 1
    usual = float(np.median(level[start:end]))
    full = np.nonzero(level[start:end] >= usual - 6.0)[0]
    last_full = start + int(full[-1]) + 1 if len(full) else end
    return {
        "start_s": start / BLOCKS_PER_S,
        "end_s": end / BLOCKS_PER_S,
        "fade_out_s": (end - last_full) / BLOCKS_PER_S,
    }


def rhythm(mel: Floats) -> dict[str, float]:
    """Tempo and how busy the music is, from the 62.5-frames-a-second log-mel spectrogram."""
    if len(mel) < int(EFFNET_FPS * 8):
        return {}
    flux = np.maximum(np.diff(mel, axis=0), 0.0).sum(axis=1).astype(np.float64)
    kernel = int(EFFNET_FPS)
    envelope = np.maximum(flux - np.convolve(flux, np.ones(kernel) / kernel, mode="same"), 0.0)
    if envelope.std() == 0:
        return {}
    out: dict[str, float] = {}

    # Onsets: peaks that stand out from the envelope, at least 50 ms apart.
    threshold = envelope.mean() + envelope.std()
    peaks = (
        (envelope[1:-1] > threshold)
        & (envelope[1:-1] >= envelope[:-2])
        & (envelope[1:-1] > envelope[2:])
    )
    out["onsets_per_s"] = float(peaks.sum()) / (len(mel) / EFFNET_FPS)

    # Tempo: the lag at which the envelope best repeats, leaning towards 120 BPM.
    centred = envelope - envelope.mean()
    size = 1 << int(np.ceil(np.log2(2 * len(centred))))
    spectrum = np.fft.rfft(centred, size)
    auto = np.fft.irfft(spectrum * np.conj(spectrum))[: len(centred)]
    if auto[0] <= 0:
        return out
    auto /= auto[0]
    lags = np.arange(int(EFFNET_FPS * 60 / 240), int(EFFNET_FPS * 60 / 40) + 1)
    bpm = EFFNET_FPS * 60.0 / lags
    prior = np.exp(-0.5 * (np.log2(bpm / 120.0) / 0.9) ** 2)
    i = int(np.argmax(auto[lags] * prior))
    if i in (0, len(lags) - 1):
        # The best is an end of what's looked for: the envelope repeats nowhere in between
        # (it only falls away, or climbs), so there's no tempo to give, only the end itself.
        return out
    lag = float(lags[i])
    # Between the frames, by a parabola through the neighbours.
    a, b, c = auto[lags[i] - 1], auto[lags[i]], auto[lags[i] + 1]
    if a - 2 * b + c != 0:
        lag += 0.5 * (a - c) / (a - 2 * b + c)
    out["tempo_bpm"] = float(EFFNET_FPS * 60.0 / lag)
    out["tempo_strength"] = float(auto[lags[i]])
    return out
