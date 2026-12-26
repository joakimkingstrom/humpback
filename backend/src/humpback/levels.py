"""A track's loudness along it, worked out from its own file: what the player draws its
progress curve from (and the sound curve's bars over). And, from the same reading, how its
intro rises and its ending falls, finely, for smooth fades (the ramps Plex used to give).

The file is read: it's
decoded once (ffmpeg, to one low-rate channel, which is all loudness needs), cut into
as many stretches as there are points, and each stretch's level kept in dB. That takes about
a second a track, so it's done the first time a track is played and kept beside Humpback's
data, under the file's address and when it last changed: a changed file is read again.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import itertools
import json
import logging
import uuid
import weakref
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from humpback import work_pool
from humpback.config import Settings
from humpback.previews import PreviewError, _run_downloaded, _run_piped, ffmpeg_exe

if TYPE_CHECKING:
    from humpback.library_client import LibraryClient

log = logging.getLogger(__name__)

POINTS = 128
EDGE_S = 30.0  # seconds of each end measured for fades
STEP_S = 0.5  # a ramp's point every half second
RATE = 4000  # samples a second read: plenty for how loud it is
MOST_SECONDS = 3 * 3600  # a longer file isn't read
LIMIT_S = 90.0
QUIETEST = -90.0
# The loosest quiet ending that can be set (Settings → Play): an ending quieter than this all
# through its last EDGE_S is followed further back, as far as it stays this quiet (at most half
# the track), so a long quiet ending (rain, a hum) is known whole.
LONG_QUIET_DB = -3.0
# (Kept levels from before this are read again, once: two readings of one track at the same
# time could share a file, which left a silent gap in the curve.)
KEPT_VERSION = 3
_at_once = asyncio.Semaphore(2)  # files decoded at a time, in each web process
# One reading of a track at a time in each web process: whoever else asks waits, and gets
# what was kept. (Gone once nobody holds it.)
_reading: weakref.WeakValueDictionary[Path, asyncio.Lock] = weakref.WeakValueDictionary()


@dataclasses.dataclass(frozen=True)
class Measured:
    """`levels`: dB along the track, `POINTS` of them. `start` and `end`: its intro's and its
    ending's ramps, (dB against the whole track's level, seconds from the start or back from
    the end) pairs."""

    levels: list[float]
    start: list[list[float]]
    end: list[list[float]]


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


def _measured(sound: Path) -> tuple[list[float], list[list[float]], list[list[float]]]:
    """The levels and ramps of the sound in this file (in the quick work's process:
    humpback.work_pool). No levels: nothing."""
    samples = sound.read_bytes()
    levels = measure(samples)
    if not levels:
        return [], [], []
    return levels, *edges(samples)


def edges(samples: bytes) -> tuple[list[list[float]], list[list[float]]]:
    """How the intro rises and the ending falls: each half second of the first and last 30
    (half the track each, when it's shorter), in dB against the whole track's level, at the
    half second's middle. An ending quieter than LONG_QUIET_DB all through: as far back as it
    stays that quiet, and the half second that isn't. Nothing for silence or too little sound."""
    sound = np.frombuffer(samples[: len(samples) // 2 * 2], dtype="<i2").astype(np.float64)
    step = int(RATE * STEP_S)
    if len(sound) < 2 * step:
        return [], []
    sound /= 32768.0
    whole = float(np.mean(sound**2))
    if whole <= 0:
        return [], []
    level = 10.0 * np.log10(whole)
    half = len(sound) // 2 // step * step
    span = min(half, int(RATE * EDGE_S) // step * step)

    def ramp(part: np.ndarray, length: int, until: float | None = None) -> list[list[float]]:
        power = np.mean(part[:length].reshape(-1, step) ** 2, axis=1)
        out = []
        for k, p in enumerate(power):
            db = round(max(QUIETEST, float(10.0 * np.log10(p) - level)) if p > 0 else QUIETEST, 1)
            out.append([db, round((k + 0.5) * STEP_S, 2)])
            if until is not None and db >= until:
                break
        return out

    end = ramp(sound[::-1], span)
    if half > span and all(db < LONG_QUIET_DB for db, _ in end):
        end = ramp(sound[::-1], half, LONG_QUIET_DB)
    return ramp(sound, span), end


def _command(exe: str, source: str, out: Path) -> list[str]:
    return [
        exe, "-v", "error", "-nostdin", "-y", "-i", source, "-vn", "-map", "0:a:0",
        "-ac", "1", "-ar", str(RATE), "-t", str(MOST_SECONDS), "-f", "s16le", str(out),
    ]  # fmt: skip


def _kept(kept: Path) -> Measured | None:
    """What was kept of a track, or None: nothing, or from an older version."""
    try:
        found = json.loads(kept.read_text())
        if found["version"] < KEPT_VERSION or len(found["levels"]) != POINTS:
            return None
        return Measured(
            levels=[float(v) for v in found["levels"]], start=found["start"], end=found["end"]
        )
    except OSError, ValueError, KeyError, TypeError:
        return None


async def of_file(
    settings: Settings, client: LibraryClient, part_key: str, *, again: bool = False
) -> Measured | None:
    """The levels and ramps of the file `client` gives for `part_key`, kept under it. None
    when the file can't be read. (`again`: read again whatever's kept.)"""
    kept = kept_at(settings, part_key)
    lock = _reading.setdefault(kept, asyncio.Lock())
    async with lock:
        if not again and (found := await asyncio.to_thread(_kept, kept)):
            return found
        return await _read(settings, client, part_key, kept)


async def _read(
    settings: Settings, client: LibraryClient, part_key: str, kept: Path
) -> Measured | None:
    """Read the file, and keep what's measured."""
    await asyncio.to_thread(kept.parent.mkdir, parents=True, exist_ok=True)
    # (A name of its own for each reading: an ffmpeg whose request went away may still write.)
    sound = kept.with_name(f"{kept.stem}.{uuid.uuid4().hex}.pcm")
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
        try:
            levels, start, end = await work_pool.quick(_measured, sound)
        except work_pool.Unanswered:
            return None
        if not levels:
            return None
        measured = Measured(levels=levels, start=start, end=end)
        kept_text = json.dumps({**dataclasses.asdict(measured), "version": KEPT_VERSION})
        await asyncio.to_thread(kept.write_text, kept_text)
        return measured
    except (PreviewError, OSError) as exc:
        log.info("levels: the file couldn't be read: %s", exc)
        return None
    finally:
        sound.unlink(missing_ok=True)
