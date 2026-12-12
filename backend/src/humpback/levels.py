"""A track's loudness along it, worked out from its own file: what the player draws its
progress curve from (and the sound curve's bars over).

A Plex library has this from Plex's analysis. Humpback's own library reads the file: it's
decoded once (ffmpeg, to one low-rate channel, which is all loudness needs), cut into
as many stretches as there are points, and each stretch's level kept in dB. That takes about
a second a track, so it's done the first time a track is played and kept beside Humpback's
data, under the file's address and when it last changed: a changed file is read again.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from humpback.config import Settings
from humpback.previews import PreviewError, _run_downloaded, _run_piped, ffmpeg_exe

if TYPE_CHECKING:
    from humpback.plex.server import PlexServerClient

log = logging.getLogger(__name__)

POINTS = 128
RATE = 4000  # samples a second read: plenty for how loud it is
MOST_SECONDS = 3 * 3600  # a longer file isn't read
LIMIT_S = 90.0
QUIETEST = -90.0
_at_once = asyncio.Semaphore(2)  # files decoded at a time, in each web process


def kept_at(settings: Settings, part_key: str) -> Path:
    name = hashlib.sha256(part_key.encode()).hexdigest()[:40]
    return settings.data_dir / "levels" / name[:2] / f"{name}.json"


def measure(samples: bytes, points: int = POINTS) -> list[float]:
    """Levels (dB, `points` of them) for sound as 16-bit samples: each stretch's mean power."""
    sound = np.frombuffer(samples[: len(samples) // 2 * 2], dtype="<i2").astype(np.float64)
    if len(sound) < points:
        return []
    sound /= 32768.0
    edges = np.linspace(0, len(sound), points + 1).astype(int)
    out = []
    for start, end in itertools.pairwise(edges):
        power = float(np.mean(sound[start:end] ** 2)) if end > start else 0.0
        out.append(round(max(QUIETEST, 10.0 * np.log10(power)) if power > 0 else QUIETEST, 1))
    return out


def _command(exe: str, source: str, out: Path) -> list[str]:
    return [
        exe, "-v", "error", "-nostdin", "-y", "-i", source, "-vn", "-map", "0:a:0",
        "-ac", "1", "-ar", str(RATE), "-t", str(MOST_SECONDS), "-f", "s16le", str(out),
    ]  # fmt: skip


async def of_file(
    settings: Settings, client: PlexServerClient, part_key: str
) -> list[float] | None:
    """The levels of the file `client` gives for `part_key`, kept under it. None when the
    file can't be read."""
    kept = kept_at(settings, part_key)
    try:
        found = json.loads(await asyncio.to_thread(kept.read_text))
        if isinstance(found, list) and len(found) == POINTS:
            return [float(v) for v in found]
    except OSError, ValueError:
        pass
    await asyncio.to_thread(kept.parent.mkdir, parents=True, exist_ok=True)
    sound = kept.with_name(f"{kept.stem}.{os.getpid()}.pcm")
    exe = ffmpeg_exe(settings)
    try:
        async with _at_once:
            # Read as it arrives, or (a file that can't be read that way) from a copy.
            code, text = await _run_piped(exe, client, part_key, sound, _command, LIMIT_S)
            if code != 0 or not sound.exists() or sound.stat().st_size == 0:
                code, text = await _run_downloaded(exe, client, part_key, sound, _command, LIMIT_S)
        if code != 0 or not sound.exists():
            log.info("levels: the file couldn't be read: %s", text[-300:])
            return None
        levels = await asyncio.to_thread(lambda: measure(sound.read_bytes()))
        if not levels:
            return None
        await asyncio.to_thread(kept.write_text, json.dumps(levels))
        return levels
    except (PreviewError, OSError) as exc:
        log.info("levels: the file couldn't be read: %s", exc)
        return None
    finally:
        sound.unlink(missing_ok=True)
