"""Sounds made for the tests (no music files, no models)."""

from __future__ import annotations

import wave
from pathlib import Path
from typing import ClassVar

import av
import numpy as np
import pytest
from numpy.typing import NDArray

from humpback_sonic import talk

Floats = NDArray[np.float32]


def tone(hz: float, seconds: float, rate: int = 48000, level: float = 0.1) -> Floats:
    t = np.arange(int(seconds * rate)) / rate
    return (level * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def write_wav(path: Path, left: Floats, right: Floats | None = None, rate: int = 44100) -> None:
    channels = np.stack([left, left if right is None else right], axis=1)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((np.clip(channels, -1, 1) * 32767).astype("<i2").tobytes())


def write_flac(path: Path, mono: Floats, rate: int = 44100, title: str = "") -> None:
    with av.open(str(path), "w") as out:
        stream = out.add_stream("flac", rate=rate, layout="stereo")
        if title:
            out.metadata["title"] = title
            out.metadata["MUSICBRAINZ_TRACKID"] = "2d23539c-cf0a-4727-8b6c-8d6dff572c58"
        samples = (np.clip(np.stack([mono, mono]), -1, 1) * 32767).astype(np.int16)
        frame = av.AudioFrame.from_ndarray(samples, format="s16p", layout="stereo")
        frame.sample_rate = rate
        for packet in stream.encode(frame):
            out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)


@pytest.fixture
def music(tmp_path: Path) -> Path:
    """A small "library": two albums, a hidden folder, and a file that isn't audio."""
    folder = tmp_path / "music"
    (folder / "Artist" / "Album").mkdir(parents=True)
    (folder / ".downloads").mkdir()
    rate = 44100
    write_flac(folder / "Artist" / "Album" / "01 A.flac", tone(440, 12, rate), rate, title="A")
    write_wav(folder / "Artist" / "Album" / "02 E.wav", tone(660, 12, rate), rate=rate)
    write_wav(folder / ".downloads" / "half.wav", tone(880, 12, rate), rate=rate)
    (folder / "Artist" / "Album" / "cover.jpg").write_bytes(b"not a picture")
    (folder / "Artist" / "Album" / "03 broken.mp3").write_bytes(b"not music at all" * 100)
    return folder


class FakeAnalyser:
    """Stands in for the models: numbers that depend on the sound, made without them."""

    style_names: ClassVar[list[str]] = [f"Genre---Style {i}" for i in range(400)]

    def effnet(self, frames: Floats):  # type: ignore[no-untyped-def]
        from humpback_sonic.models import EffnetResult

        seed = frames.mean(axis=0)
        return EffnetResult(
            embedding=np.resize(seed, 1280).astype(np.float32),
            track_embedding=np.resize(seed, 512).astype(np.float32),
            styles=np.linspace(0, 1, 400, dtype=np.float32),
            values={"aggressive": 0.25},
        )

    def clap(self, mono48: Floats, every: int = 1) -> Floats:
        windows = len(range(0, max(1, len(mono48) // 480000), every))
        out = np.ones((windows, 512), np.float32)
        out[:, 0] = float(np.abs(mono48).mean()) * 100
        return out / np.linalg.norm(out, axis=1, keepdims=True)

    # YAMNet's classes that talk.py reads, and what it hears: talk where the sound is quiet
    # (a level under 0.05), music elsewhere.
    event_index: ClassVar[dict[str, int]] = {
        name: i for i, name in enumerate((*talk.TALK, *talk.SINGING, *talk.CROWD, talk.MUSIC))
    }

    def events(self, mono16: Floats) -> Floats:
        from humpback_sonic import mel

        hop = mel.YAMNET_PATCH_HOP * mel.YAMNET_HOP
        size = mel.YAMNET_PATCH * mel.YAMNET_HOP
        count = max(0, 1 + (len(mono16) - size) // hop)
        out = np.zeros((count, len(self.event_index)), np.float32)
        for i in range(count):
            level = float(np.abs(mono16[i * hop : i * hop + size]).max())
            out[i, self.event_index["Speech" if 0 < level < 0.05 else "Music"]] = 0.9
        return out


@pytest.fixture
def analyser() -> FakeAnalyser:
    return FakeAnalyser()


@pytest.fixture(autouse=True)
def _no_models_for_the_benchmark(monkeypatch: pytest.MonkeyPatch) -> None:
    """(The benchmark loads the models itself: here it gets the stand-in.)"""
    from humpback_sonic import benchmark

    monkeypatch.setattr(benchmark, "_models", lambda _folder: FakeAnalyser())
