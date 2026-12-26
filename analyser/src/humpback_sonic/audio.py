"""Reading a music file once: the sound at the two rates the models want, the measurements
that need every sample, the tags that say which recording it is, and an identity for the audio
itself that survives retagging, renaming and moving.

Decoding is FFmpeg's, through PyAV (its wheels carry FFmpeg, so nothing else to install).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import av
import numpy as np

from humpback_sonic.measure import BLOCKS_PER_S, StreamStats, block_power, bounds_of
from humpback_sonic.mel import Floats

EXTENSIONS = frozenset(
    {
        ".flac",
        ".mp3",
        ".m4a",
        ".mp4",
        ".aac",
        ".ogg",
        ".oga",
        ".opus",
        ".wav",
        ".aiff",
        ".aif",
        ".wv",
        ".ape",
        ".wma",
        ".mka",
        ".dsf",
        ".alac",
    }
)

# Longer than this and only the start is analysed (DJ mixes, audiobooks): it bounds memory.
MAX_SECONDS = 30 * 60

# Tag names for the identifiers, lower-cased, as FFmpeg reports them for the different formats
# (Vorbis comments, ID3's TXXX frames, MP4's freeform atoms).
_RECORDING_TAGS = ("musicbrainz_trackid", "musicbrainz track id", "musicbrainz_recordingid")
_TRACK_TAGS = ("musicbrainz_releasetrackid", "musicbrainz release track id")
_RELEASE_TAGS = ("musicbrainz_albumid", "musicbrainz album id")
_ACOUSTID_TAGS = ("acoustid_id", "acoustid id")


class Unreadable(Exception):
    """The file has no audio that can be decoded."""


class NotAudio(Unreadable):
    """The file has no sound in it at all (a video cover beside the music)."""


@dataclass
class Decoded:
    audio_id: str
    mono16: Floats
    mono48: Floats
    stats: StreamStats
    duration_s: float
    sample_rate: int
    channels: int
    codec: str
    truncated: bool
    tags: dict[str, str] = field(default_factory=dict)
    # Only the loudest stretch was kept (`decode(loudest=…)`): the sound and the measurements
    # are of that stretch, the duration and the identity of the whole file.
    excerpt: bool = False
    # ...and then, from skimming the whole file: where its sound starts and ends
    # (measure.bounds), and how much quieter the whole is than the stretch, in dB.
    bounds: dict[str, float] = field(default_factory=dict)
    quieter_db: float = 0.0

    def tag(self, names: tuple[str, ...]) -> str | None:
        for name in names:
            if value := self.tags.get(name):
                return value.split("\x00")[0].split(";")[0].strip() or None
        return None

    @property
    def recording_mbid(self) -> str | None:
        return self.tag(_RECORDING_TAGS)

    @property
    def track_mbid(self) -> str | None:
        return self.tag(_TRACK_TAGS)

    @property
    def release_mbid(self) -> str | None:
        return self.tag(_RELEASE_TAGS)

    @property
    def acoustid(self) -> str | None:
        return self.tag(_ACOUSTID_TAGS)


def flac_md5(path: Path) -> str | None:
    """The MD5 of the decoded audio that a FLAC file carries in its header: the same however
    the file is compressed or tagged. None when the file isn't FLAC or the encoder left it out.
    """
    try:
        with path.open("rb") as f:
            head = f.read(4)
            if head[:3] == b"ID3":  # an ID3 tag in front of the FLAC stream: skip it
                size_bytes = f.read(6)[2:]
                size = 0
                for b in size_bytes:
                    size = (size << 7) | (b & 0x7F)
                f.seek(10 + size)
                head = f.read(4)
            if head != b"fLaC":
                return None
            block = f.read(4 + 34)
            if len(block) < 38 or block[0] & 0x7F != 0:
                return None
            md5 = block[4 + 18 :]
            return None if md5 == bytes(16) else md5.hex()
    except OSError:
        return None


def quick_id(path: Path) -> str | None:
    """The audio's identity when it can be had without reading the whole file (FLAC only)."""
    md5 = flac_md5(path)
    return f"flac-md5:{md5}" if md5 else None


def audio_end(path: Path) -> int | None:
    """Where the audio stops in a file with tags after it (ID3v1, Lyrics3, APEv2, as MP3s
    have them): the decoder hands those over as the end of the last packet. None when
    there are none."""
    try:
        with path.open("rb") as f:
            whole = end = f.seek(0, 2)

            def tail(count: int) -> bytes:
                if end < count:
                    return b""
                f.seek(end - count)
                return f.read(count)

            while True:
                if tail(128)[:3] == b"TAG":
                    end -= 128
                elif (ape := tail(32))[:8] == b"APETAGEX":
                    size = int.from_bytes(ape[12:16], "little")
                    header = 32 if int.from_bytes(ape[20:24], "little") & 0x80000000 else 0
                    if not 32 <= size <= end - header:
                        break
                    end -= size + header
                elif (lyrics := tail(15))[6:] == b"LYRICS200" and lyrics[:6].isdigit():
                    if int(lyrics[:6]) + 15 > end:
                        break
                    end -= int(lyrics[:6]) + 15
                else:
                    break
            return end if end < whole else None
    except OSError:
        return None


class _Packets:
    """The SHA-256 of a file's compressed audio packets, in order, with whatever tags
    follow the audio left out: new tags mustn't make it other audio."""

    def __init__(self, path: Path) -> None:
        self.digest = hashlib.sha256()
        self.end = audio_end(path)

    def feed(self, packet: Any) -> None:
        data = bytes(packet)
        if self.end is not None and packet.pos is not None and packet.pos >= 0:
            data = data[: max(0, self.end - packet.pos)]
        self.digest.update(data)

    def identity(self) -> str:
        return f"packets-sha256:{self.digest.hexdigest()}"


def packets_id(path: Path) -> str | None:
    """The audio's identity from its compressed packets, with nothing decoded: the whole
    file is read, which is quick beside analysing it. For a file that was analysed before
    and has changed since: new tags leave its packets as they were. (The same as an
    analysis gives a file with no FLAC MD5; None when the file can't be read.)"""
    try:
        container = av.open(str(path))
    except (av.error.FFmpegError, OSError, ValueError):
        return None
    with container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            return None
        digest = _Packets(path)
        try:
            for packet in container.demux(stream):
                if packet.size:
                    digest.feed(packet)
        except (av.error.FFmpegError, ValueError):
            pass  # (a damaged ending: an analysis hashes what could be read, too)
    return digest.identity()


# A file must be this much longer than the stretch asked for, for only the stretch to be read.
EXCERPT_MARGIN_S = 30.0


def decode(path: Path, loudest: float | None = None) -> Decoded:
    """Read one file. Raises Unreadable when there's nothing to analyse.

    With `loudest`, the file is read twice. First all of it, plainly, for how loud it is all
    the way through (which costs little: it's making the sound ready for the models that
    takes the time): that gives its identity, its length, where its sound starts and ends,
    and its loudest stretch of that many seconds. Then that stretch alone is read for the
    models. A file not a good deal longer than the stretch is read whole, as without."""
    if loudest:
        try:
            skimmed = _skim(path)
            if skimmed.seconds > loudest + EXCERPT_MARGIN_S:
                return _decode(path, skimmed, loudest)
        except Unreadable:
            pass  # (odd timestamps, a damaged file: read it the plain way)
    return _decode(path, None, None)


@dataclass
class _Skimmed:
    """What one plain reading of a whole file tells."""

    identity: str
    seconds: float
    truncated: bool
    # The mono sound's power, 50 ms at a time.
    power: Any

    def loudest(self, seconds: float) -> tuple[float, float]:
        """The stretch of this many seconds with the most power in it."""
        width = int(seconds * BLOCKS_PER_S)
        total = np.concatenate([[0.0], np.cumsum(self.power)])
        start = int(np.argmax(total[width:] - total[:-width]))
        return start / BLOCKS_PER_S, (start + width) / BLOCKS_PER_S

    def quieter_db(self, stretch: tuple[float, float]) -> float:
        """How much quieter the whole is than this stretch of it: both with their quiet
        passages left out, the way loudness is measured."""
        part = self.power[int(stretch[0] * BLOCKS_PER_S) : int(stretch[1] * BLOCKS_PER_S)]
        return _gated_db(part) - _gated_db(self.power)


def _gated_db(power: Any) -> float:
    """The mean level of 400 ms blocks, without those under -70 dB or 10 dB under the mean
    (integrated loudness's gates, on the plain power)."""
    per = BLOCKS_PER_S * 2 // 5
    whole = len(power) // per
    blocks = power[: whole * per].reshape(whole, per).mean(axis=1) if whole else power
    blocks = blocks[blocks > 1e-7]
    if not len(blocks):
        return -120.0
    blocks = blocks[blocks > blocks.mean() / 10.0]
    return 10.0 * float(np.log10(blocks.mean()))


def _front(frame: av.AudioFrame) -> Floats:
    """The frame as (samples, 2): mono doubled, surround's front left and right."""
    count = len(frame.layout.channels)
    data = frame.to_ndarray().reshape(-1, count)
    return np.repeat(data, 2, axis=1) if count == 1 else data[:, :2]


def _skim(path: Path) -> _Skimmed:
    try:
        container = av.open(str(path))
    except (av.error.FFmpegError, OSError, ValueError) as e:
        raise Unreadable(str(e)) from e
    with container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise NotAudio("no audio stream")
        context: Any = stream.codec_context
        rate = int(context.sample_rate or 0)
        if rate <= 0:
            raise Unreadable("no sample rate")
        plain = av.AudioResampler(format="flt", rate=rate)  # (the samples as they are)
        block = max(1, rate // BLOCKS_PER_S)
        md5 = flac_md5(path)
        digest = _Packets(path)
        powers: list[Any] = []
        left = np.zeros(0, dtype=np.float32)
        samples = 0
        truncated = False
        try:
            for packet in container.demux(stream):
                if packet.size and not md5:
                    digest.feed(packet)
                if truncated:
                    if md5:
                        break
                    continue  # still hashing the rest: the identity is of the whole file
                for frame in packet.decode():
                    for out in plain.resample(cast(av.AudioFrame, frame)):
                        mono = np.concatenate([left, _front(out).mean(axis=1)])
                        samples += len(mono) - len(left)
                        whole = len(mono) // block * block
                        powers.append(block_power(mono[:whole], block))
                        left = mono[whole:]
                if samples >= MAX_SECONDS * rate:
                    truncated = True
        except (av.error.FFmpegError, ValueError) as e:
            if samples < rate:
                raise Unreadable(str(e)) from e
            # A damaged ending: analyse what could be read.
    if samples < rate:
        raise Unreadable("less than a second of audio")
    return _Skimmed(
        identity=f"flac-md5:{md5}" if md5 else digest.identity(),
        seconds=samples / rate,
        truncated=truncated,
        power=np.concatenate(powers),
    )


def _decode(path: Path, skimmed: _Skimmed | None, loudest: float | None) -> Decoded:
    try:
        container = av.open(str(path))
    except (av.error.FFmpegError, OSError, ValueError) as e:
        raise Unreadable(str(e)) from e
    with container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise NotAudio("no audio stream")
        context: Any = stream.codec_context
        rate = int(context.sample_rate or 0)
        channels = int(context.channels or 0)
        tags = {
            str(k).lower(): str(v) for k, v in {**stream.metadata, **container.metadata}.items()
        }

        # The channels are kept as they are and mixed here: FFmpeg's own downmix to mono is
        # 3 dB louder than the plain average the models were trained on.
        to48 = av.AudioResampler(format="flt", rate=48000)
        to16 = av.AudioResampler(format="flt", rate=16000)
        stats = StreamStats()
        digest = _Packets(path)
        parts48: list[Floats] = []
        parts16: list[Floats] = []
        seconds = 0.0
        truncated = False
        length = float(stream.duration * stream.time_base) if stream.duration else 0.0
        md5 = flac_md5(path)
        stretch = skimmed.loudest(loudest) if skimmed and loudest else None

        def take(frame: av.AudioFrame | None) -> None:
            nonlocal seconds
            for out in to48.resample(frame):
                stereo = _front(out)
                stats.feed(stereo)
                parts48.append(stereo.mean(axis=1))
                seconds += len(stereo) / 48000
            for out in to16.resample(frame):
                parts16.append(_front(out).mean(axis=1))

        try:
            if stretch:
                # (The identity is known from the skim: go straight to the stretch.)
                container.seek(int(stretch[0] / stream.time_base), stream=stream)
            for packet in container.demux(stream):
                if packet.size and not stretch:
                    digest.feed(packet)
                if truncated:
                    continue  # still hashing the rest: the identity is of the whole file
                if stretch and packet.pts is not None:
                    at = float(packet.pts * packet.time_base)
                    if at >= stretch[1]:
                        break
                    if at < stretch[0]:
                        continue
                for frame in packet.decode():
                    take(cast(av.AudioFrame, frame))
                if seconds >= MAX_SECONDS:
                    truncated = True
            take(None)
        except (av.error.FFmpegError, ValueError) as e:
            if seconds < 1.0:
                raise Unreadable(str(e)) from e
            # A damaged ending: analyse what could be read.

    if not parts48 or seconds < 1.0:
        raise Unreadable("less than a second of audio")
    mono48 = np.concatenate(parts48)
    if skimmed and stretch:
        if not seconds <= (stretch[1] - stretch[0]) * 1.5:
            raise Unreadable("the stretch couldn't be found")  # (no timestamps: read it all)
        return Decoded(
            audio_id=skimmed.identity,
            mono16=np.concatenate(parts16),
            mono48=mono48,
            stats=stats,
            duration_s=skimmed.seconds,
            sample_rate=rate,
            channels=channels,
            codec=str(context.name),
            truncated=skimmed.truncated,
            tags=tags,
            excerpt=True,
            bounds=bounds_of(skimmed.power),
            quieter_db=skimmed.quieter_db(stretch),
        )
    return Decoded(
        audio_id=f"flac-md5:{md5}" if md5 else digest.identity(),
        mono16=np.concatenate(parts16),
        mono48=mono48,
        stats=stats,
        duration_s=max(seconds, length),
        sample_rate=rate,
        channels=channels,
        codec=str(context.name),
        truncated=truncated,
        tags=tags,
    )


def edges(
    path: Path, seconds: float, duration: float | None = None
) -> tuple[Floats, Floats | None]:
    """A file's first and last `seconds` as 16 kHz mono, with what's between skipped (a seek to
    near the end); all of it, as the first and None for the last, when it's no longer than the
    two. `duration`: the file's, when known already. Raises Unreadable."""
    try:
        container = av.open(str(path))
    except (av.error.FFmpegError, OSError, ValueError) as e:
        raise Unreadable(str(e)) from e
    size = int(seconds * 16000)
    with container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise NotAudio("no audio stream")
        if duration is None and stream.duration:
            duration = float(stream.duration * stream.time_base)
        if duration is None and container.duration:
            duration = container.duration / 1_000_000
        # Long enough to be worth a seek past the middle (else it's all read).
        seek = duration is not None and duration > 2 * seconds + 10

        def sound(start: float | None) -> Iterator[Floats]:
            """16 kHz mono from the start, or from a seek to `start` seconds."""
            to16 = av.AudioResampler(format="flt", rate=16000)
            if start:
                container.seek(int(start / stream.time_base), stream=stream)
            for packet in container.demux(stream):
                for frame in packet.decode():
                    for out in to16.resample(cast(av.AudioFrame, frame)):
                        yield _front(out).mean(axis=1)
            for out in to16.resample(None):
                yield _front(out).mean(axis=1)

        def last(parts: Iterator[Floats], keep: list[Floats]) -> None:
            """The parts, keeping only enough of the last to make `size` samples."""
            held = 0
            for part in parts:
                keep.append(part)
                held += len(part)
                while held - len(keep[0]) >= size:
                    held -= len(keep.pop(0))

        start: list[Floats] = []
        end: list[Floats] = []
        try:
            parts = sound(None)
            got = 0
            for part in parts:
                start.append(part)
                got += len(part)
                if got >= (size if seek else 2 * size):
                    break
            if seek:
                assert duration is not None
                # (A little early: a seek lands on the packet before the time asked for.)
                last(sound(max(seconds, duration - seconds - 5)), end)
            else:
                last(parts, end)  # (the rest, if there's any)
        except (av.error.FFmpegError, ValueError) as e:
            if sum(map(len, start)) < 16000:
                raise Unreadable(str(e)) from e
    first = np.concatenate(start) if start else np.zeros(0, np.float32)
    if len(first) < 16000:
        raise Unreadable("less than a second of audio")
    if not end:
        return first, None  # (all of it)
    if not seek:
        # Read through: the start is all of it up to twice `seconds`, and the end the rest.
        whole_tail = np.concatenate([first[size:], *end])[-size:]
        return first[:size], whole_tail
    return first[:size], np.concatenate(end)[-size:]
