"""Reading a music file once: the sound at the two rates the models want, the measurements
that need every sample, the tags that say which recording it is, and an identity for the audio
itself that survives retagging, renaming and moving.

Decoding is FFmpeg's, through PyAV (its wheels carry FFmpeg, so nothing else to install).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import av
import numpy as np

from plek_sonic.measure import StreamStats
from plek_sonic.mel import Floats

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
    # Only a stretch from the middle was read (`decode(middle=…)`): the sound and the
    # measurements are of that stretch, the duration and the identity of the whole file.
    excerpt: bool = False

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


# A file must be this much longer than the stretch asked for, for only the stretch to be read.
EXCERPT_MARGIN_S = 30.0


def decode(path: Path, middle: float | None = None) -> Decoded:
    """Read one file. Raises Unreadable when there's nothing to analyse.

    With `middle`, only that many seconds from the middle of the track are decoded, when the
    file says how long it is and is a good deal longer than that (else all of it, as without).
    The identity is still of the whole file: a FLAC carries it in its header, and for the rest
    every packet is read (which costs little) though only the stretch's are decoded."""
    if middle:
        try:
            return _decode(path, middle)
        except Unreadable:
            pass  # (odd timestamps, a damaged middle: read it the plain way)
    return _decode(path, None)


def _decode(path: Path, middle: float | None) -> Decoded:
    try:
        container = av.open(str(path))
    except (av.error.FFmpegError, OSError, ValueError) as e:
        raise Unreadable(str(e)) from e
    with container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise Unreadable("no audio stream")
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
        digest = hashlib.sha256()
        parts48: list[Floats] = []
        parts16: list[Floats] = []
        seconds = 0.0
        truncated = False
        length = float(stream.duration * stream.time_base) if stream.duration else 0.0
        md5 = flac_md5(path)
        stretch: tuple[float, float] | None = None
        if middle and length > middle + EXCERPT_MARGIN_S:
            stretch = ((length - middle) / 2, (length + middle) / 2)

        def front(frame: av.AudioFrame) -> Floats:
            """The frame as (samples, 2): mono doubled, surround's front left and right."""
            count = len(frame.layout.channels)
            data = frame.to_ndarray().reshape(-1, count)
            return np.repeat(data, 2, axis=1) if count == 1 else data[:, :2]

        def take(frame: av.AudioFrame | None) -> None:
            nonlocal seconds
            for out in to48.resample(frame):
                stereo = front(out)
                stats.feed(stereo)
                parts48.append(stereo.mean(axis=1))
                seconds += len(stereo) / 48000
            for out in to16.resample(frame):
                parts16.append(front(out).mean(axis=1))

        try:
            if stretch and md5:
                # (The identity is in the header: go straight to the stretch.)
                container.seek(int(stretch[0] / stream.time_base), stream=stream)
            for packet in container.demux(stream):
                if packet.size and not (stretch and md5):
                    digest.update(bytes(packet))
                if truncated:
                    continue  # still hashing the rest: the identity is of the whole file
                if stretch and packet.pts is not None:
                    at = float(packet.pts * packet.time_base)
                    if at >= stretch[1]:
                        if md5:
                            break
                        continue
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
    if stretch and not seconds <= middle * 1.5:  # type: ignore[operator]
        raise Unreadable("the stretch couldn't be found")  # (no timestamps: read it all)
    return Decoded(
        audio_id=f"flac-md5:{md5}" if md5 else f"packets-sha256:{digest.hexdigest()}",
        mono16=np.concatenate(parts16),
        mono48=np.concatenate(parts48),
        stats=stats,
        duration_s=max(seconds, length),
        sample_rate=rate,
        channels=channels,
        codec=str(context.name),
        truncated=truncated,
        tags=tags,
        excerpt=stretch is not None,
    )
