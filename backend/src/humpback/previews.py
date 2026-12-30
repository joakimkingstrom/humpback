"""Track previews: 40-second AAC clips cut from the file, and how quiet each intro is.

The file is read from the media service, which is not a playback: no play is counted.
ffmpeg reads it from a pipe. The same pass measures leading silence with
`silencedetect`, so clips can start where the music does and games can avoid silent
intros. Clips are cached under DATA_DIR/previews.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import logging
import os
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import disk_cache
from humpback.config import Settings
from humpback.db.models import Track, TrackIntro
from humpback.errors import LibraryError
from humpback.library_client import LibraryClient

log = logging.getLogger(__name__)

CLIP_SECONDS = 40
# How much of it is played backwards in the quiz.
BACKWARDS_SECONDS = 15
# Quieter than this counts as silence (most masters' quiet passages are well above it).
SILENCE_DB = -40
SILENCE_MIN_SECONDS = 0.5
# An intro this long without music makes a clip (or a game round) pointless.
QUIET_INTRO_MS = 8000
# Files are read through a pipe; formats that need random access (MP4 with the index at the
# end) are downloaded first, up to this size.
MAX_DOWNLOAD = 400 * 1024 * 1024
FFMPEG_TIMEOUT = 90
MAX_CACHE_BYTES = 600 * 1024 * 1024
CONCURRENCY = 2

_semaphore = asyncio.Semaphore(CONCURRENCY)
_locks: dict[tuple[int, int], asyncio.Lock] = {}
_SILENCE = re.compile(r"silence_(start|end): (-?[\d.]+)")


class PreviewError(Exception):
    """The clip couldn't be made (no file, the file out of reach, unreadable audio)."""


@dataclass
class Clip:
    path: Path
    intro_ms: int  # leading silence: where the music starts

    @property
    def quiet_intro(self) -> bool:
        return self.intro_ms >= QUIET_INTRO_MS


def ffmpeg_exe(settings: Settings) -> str:
    """`FFMPEG_PATH` (the images' own ffmpeg), else the one imageio-ffmpeg brings (a
    development dependency), else whichever is installed."""
    if settings.ffmpeg_path:
        return settings.ffmpeg_path
    try:
        import imageio_ffmpeg
    except ImportError:
        return shutil.which("ffmpeg") or "ffmpeg"
    return str(imageio_ffmpeg.get_ffmpeg_exe())


def previews_dir(settings: Settings) -> Path:
    return settings.data_dir / "previews"


def clip_path(settings: Settings, library_id: int, item_key: int) -> Path:
    return previews_dir(settings) / str(library_id) / f"{item_key}.m4a"


def leading_silence_ms(log_text: str) -> int:
    """From ffmpeg's silencedetect output: how long the clip is silent from its start."""
    start: float | None = None
    for kind, value in _SILENCE.findall(log_text):
        if kind == "start":
            start = float(value)
        elif start is not None and start <= 0.05:
            return round(float(value) * 1000)
        else:
            return 0
    # Silent from the start to the end of the clip.
    return CLIP_SECONDS * 1000 if start is not None and start <= 0.05 else 0


def _command(exe: str, source: str, target: Path) -> list[str]:
    return [
        exe,
        "-hide_banner",
        "-nostats",
        "-loglevel",
        "info",
        "-i",
        source,
        "-t",
        str(CLIP_SECONDS),
        "-map",
        "0:a:0",
        "-vn",
        "-af",
        f"silencedetect=noise={SILENCE_DB}dB:d={SILENCE_MIN_SECONDS}",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        "-f",
        "mp4",
        "-y",
        str(target),
    ]


# How ffmpeg is told what to make: (ffmpeg, the source, the target) -> its command line.
Command = Callable[[str, str, Path], list[str]]


async def _run_piped(
    exe: str,
    client: LibraryClient,
    part_key: str,
    target: Path,
    make: Command = _command,
    limit_s: float = FFMPEG_TIMEOUT,
) -> tuple[int, str]:
    """ffmpeg reading the file from a pipe while it streams from the media service."""
    proc = await asyncio.create_subprocess_exec(
        *make(exe, "pipe:0", target),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    assert proc.stdin is not None and proc.stderr is not None
    stderr = asyncio.create_task(proc.stderr.read())

    async def feed() -> None:
        assert proc.stdin is not None
        try:
            async with client.stream_part(part_key) as resp:
                if resp.status_code != 200:
                    raise PreviewError(f"The file couldn't be read (HTTP {resp.status_code}).")
                async for chunk in resp.aiter_bytes(256 * 1024):
                    proc.stdin.write(chunk)
                    await proc.stdin.drain()
        except BrokenPipeError, ConnectionResetError:
            pass  # ffmpeg has what it needs (-t) and stopped reading
        finally:
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                proc.stdin.close()

    feeder = asyncio.create_task(feed())
    try:
        code = await asyncio.wait_for(proc.wait(), limit_s)
    except TimeoutError:
        proc.kill()
        raise PreviewError("Making the preview took too long.") from None
    finally:
        if not feeder.done():
            feeder.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await feeder
    if feeder.done() and not feeder.cancelled() and (exc := feeder.exception()):
        if isinstance(exc, PreviewError):
            raise exc
        if isinstance(exc, (httpx.HTTPError, LibraryError)):
            raise PreviewError("The file couldn't be reached.") from exc
    return code, (await stderr).decode(errors="replace")


async def _run_downloaded(
    exe: str,
    client: LibraryClient,
    part_key: str,
    target: Path,
    make: Command = _command,
    limit_s: float = FFMPEG_TIMEOUT,
) -> tuple[int, str]:
    """ffmpeg on a downloaded copy (for files that can't be read from a pipe)."""
    fd, name = tempfile.mkstemp(suffix=Path(part_key).suffix[:8], dir=target.parent)
    try:
        size = 0
        with os.fdopen(fd, "wb") as out:
            async with client.stream_part(part_key) as resp:
                if resp.status_code != 200:
                    raise PreviewError(f"The file couldn't be read (HTTP {resp.status_code}).")
                async for chunk in resp.aiter_bytes(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_DOWNLOAD:
                        raise PreviewError("The file is too large to preview.")
                    out.write(chunk)
        proc = await asyncio.create_subprocess_exec(
            *make(exe, name, target),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, err = await asyncio.wait_for(proc.communicate(), limit_s)
        except TimeoutError:
            proc.kill()
            raise PreviewError("Making the preview took too long.") from None
        return proc.returncode or 0, err.decode(errors="replace")
    except (httpx.HTTPError, LibraryError) as exc:
        raise PreviewError("The file couldn't be reached.") from exc
    finally:
        await asyncio.to_thread(Path(name).unlink, missing_ok=True)


async def make_clip(settings: Settings, client: LibraryClient, part_key: str, target: Path) -> int:
    """Cut the clip to `target`; returns the intro's leading silence in ms."""
    exe = ffmpeg_exe(settings)
    await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
    # (Each process writes a file of its own until it's whole.)
    partial = target.with_suffix(f".{os.getpid()}.part.m4a")
    async with _semaphore:
        code, log_text = await _run_piped(exe, client, part_key, partial)
        if code != 0 or not partial.exists() or partial.stat().st_size == 0:
            log.debug("piped preview failed (%s), downloading: %s", code, log_text[-500:])
            code, log_text = await _run_downloaded(exe, client, part_key, partial)
        if code != 0 or not partial.exists() or partial.stat().st_size == 0:
            partial.unlink(missing_ok=True)
            log.warning("preview of %s failed: %s", part_key, log_text[-800:])
            raise PreviewError("This track's file couldn't be read.")
    partial.replace(target)
    return leading_silence_ms(log_text)


async def get_clip(
    db: AsyncSession,
    settings: Settings,
    client: LibraryClient,
    track: Track,
) -> Clip:
    """The track's cached clip, made (and its intro measured) the first time."""
    path = clip_path(settings, track.library_id, track.item_key)
    async with _locks.setdefault((track.library_id, track.item_key), asyncio.Lock()):
        intro = await db.get(TrackIntro, (track.library_id, track.item_key))
        if intro is not None and await asyncio.to_thread(path.exists):
            return Clip(path, intro.leading_silence_ms)
        if not track.part_key:
            raise PreviewError("There's no file for this track.")
        # Making a clip takes seconds (up to FFMPEG_TIMEOUT, and waits its turn): don't hold
        # a database connection meanwhile, or a few at once can run the pool dry.
        await db.commit()
        try:
            silence = await make_clip(settings, client, track.part_key, path)
        except OSError as exc:  # (disk full, ffmpeg missing, a file moved underneath)
            log.warning("preview of %s failed: %s", track.item_key, exc)
            raise PreviewError("The preview couldn't be made.") from exc
        stmt = insert(TrackIntro).values(
            library_id=track.library_id,
            item_key=track.item_key,
            leading_silence_ms=silence,
            analysed_at=dt.datetime.now(dt.UTC),
        )
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[TrackIntro.library_id, TrackIntro.item_key],
                set_={
                    "leading_silence_ms": stmt.excluded.leading_silence_ms,
                    "analysed_at": stmt.excluded.analysed_at,
                },
            )
        )
        await db.commit()
        return Clip(path, silence)


def _backwards(start_ms: int) -> Command:
    """The first seconds of a clip's music, from the last to the first."""
    start = start_ms / 1000

    def command(exe: str, source: str, target: Path) -> list[str]:
        cut = f"atrim={start}:{start + BACKWARDS_SECONDS},asetpts=PTS-STARTPTS,areverse"
        fades = "afade=t=in:d=0.05"
        coding = ["-c:a", "aac", "-b:a", "160k", "-ac", "2", "-map_metadata", "-1"]
        return [
            *(exe, "-hide_banner", "-nostats", "-loglevel", "error", "-i", source),
            *("-map", "0:a:0", "-vn", "-af", f"{cut},{fades}", *coding),
            *("-movflags", "+faststart", "-f", "mp4", "-y", str(target)),
        ]

    return command


async def get_backwards(
    db: AsyncSession, settings: Settings, client: LibraryClient, track: Track
) -> Path:
    """A track's intro played backwards (the quiz), made from its clip the first time."""
    clip = await get_clip(db, settings, client, track)
    target = clip.path.with_suffix(".back.m4a")
    async with _locks.setdefault((track.library_id, track.item_key), asyncio.Lock()):
        if await asyncio.to_thread(target.exists):
            return target
        partial = target.with_suffix(f".{os.getpid()}.part.m4a")
        # (A clip that's silent all through starts at its start.)
        start = clip.intro_ms if clip.intro_ms < (CLIP_SECONDS - BACKWARDS_SECONDS) * 1000 else 0
        async with _semaphore:
            proc = await asyncio.create_subprocess_exec(
                *_backwards(start)(ffmpeg_exe(settings), str(clip.path), partial),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                _, err = await asyncio.wait_for(proc.communicate(), FFMPEG_TIMEOUT)
            except TimeoutError:
                proc.kill()
                raise PreviewError("Turning the track round took too long.") from None
        if proc.returncode != 0 or not partial.exists():
            partial.unlink(missing_ok=True)
            log.warning("turning %s round failed: %s", track.item_key, err[-500:])
            raise PreviewError("This track's file couldn't be read.")
        partial.replace(target)
        return target


def trim_cache(settings: Settings, max_bytes: int = MAX_CACHE_BYTES) -> int:
    """Remove the least recently made clips beyond `max_bytes`. Returns files removed."""
    return disk_cache.trim(previews_dir(settings), max_bytes, "*.m4a")
