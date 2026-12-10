"""AirPlay to an Apple TV: what's playing as a still now-playing screen.

An Apple TV plays what Safari hands it by fetching the address itself (it can't sign in), and
shows a video's picture. So while AirPlay is on, the player plays a video of each track: a
1080p picture (the cover big, blurred behind, the title, the artist and the album, in the app's
font) for as long as the track, with its sound (lossless files as ALAC, the rest as AAC 256).
A speaker (a HomePod) just plays the sound. Made once and cached with the transcodes; reached
by a signed key for the person's library (`casting.sign_grant`).

Cheap by design: the picture is encoded once as a 10-second clip, which the track then loops
without encoding video again. A 5-minute track: about 1 s of CPU and a brief ~250 MB for the
clip, then about half a second (ALAC) or 5 s (AAC) for the sound, in under 30 MB.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from humpback.artwork import text
from humpback.config import Settings
from humpback.db.models import Track
from humpback.player.transcode import TIMEOUT, TranscodeError, transcodes_dir
from humpback.playlists.images import fonts_dir
from humpback.plex.server import PlexServerClient
from humpback.previews import Command, PreviewError, _run_downloaded, _run_piped, ffmpeg_exe

log = logging.getLogger(__name__)

W, H = 1920, 1080
COVER = 720
FONT = "Bricolage Grotesque"
HEADING = "Faculty Glyphic"  # the logo's font, for the title (it has one weight)
VERSION = 1  # (a new look makes new files)

_locks: dict[Path, asyncio.Lock] = {}
_semaphore = asyncio.Semaphore(1)  # (video takes more than audio: one at a time)

Font = ImageFont.FreeTypeFont | ImageFont.ImageFont


def cached_path(settings: Settings, track: Track, words: str, lossless: bool) -> Path:
    key = f"{VERSION}|{track.part_key}|{words}|{lossless}".encode()
    digest = hashlib.sha256(key).hexdigest()[:12]
    return transcodes_dir(settings) / str(track.server_id) / f"{track.rating_key}-{digest}-tv.mp4"


async def _fonts(http: httpx.AsyncClient, settings: Settings) -> tuple[Font, Font, Font]:
    """The app's font for the title, the artist and the small print (Pillow's own without one)."""
    try:
        heading = await text.font_path(http, fonts_dir(settings), HEADING, 400)
        regular = await text.font_path(http, fonts_dir(settings), FONT, 400)
        bold = await text.font_path(http, fonts_dir(settings), FONT, 700)
        return (
            ImageFont.truetype(str(heading), 84),
            ImageFont.truetype(str(regular), 46),
            ImageFont.truetype(str(bold), 30),
        )
    except (text.FontError, OSError) as exc:
        log.info("Now-playing screen font: %s; Pillow's own", exc)
        return ImageFont.load_default(84), ImageFont.load_default(46), ImageFont.load_default(30)


def _lines(draw: ImageDraw.ImageDraw, words: str, font: Font, width: int, most: int) -> list[str]:
    """`words` wrapped to `width`, at most `most` lines (the last cut short with …)."""
    out: list[str] = []
    line = ""
    for word in words.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            out.append(line)
            line = word
    if line:
        out.append(line)
    if len(out) > most:
        out = out[:most]
        last = out[-1]
        while last and draw.textlength(last + "…", font=font) > width:
            last = last[:-1]
        out[-1] = last.rstrip() + "…"
    return out


def render(
    cover: bytes | None,
    title: str,
    byline: str,
    fonts: tuple[Font, Font, Font],
) -> bytes:
    """The screen, as a PNG."""
    big, medium, small = fonts
    image = Image.new("RGB", (W, H), "#0b1c2c")
    art: Image.Image | None = None
    if cover:
        try:
            art = Image.open(io.BytesIO(cover)).convert("RGB")
        except OSError:
            art = None
    if art is not None:
        # Behind: the cover filling the screen, blurred and darkened.
        scale = max(W / art.width, H / art.height)
        back = art.resize((round(art.width * scale), round(art.height * scale)))
        left, top = (back.width - W) // 2, (back.height - H) // 2
        back = back.crop((left, top, left + W, top + H)).filter(ImageFilter.GaussianBlur(60))
        image = Image.blend(back, Image.new("RGB", (W, H), "#000000"), 0.55)
        # The cover, with rounded corners and a soft shadow.
        x, y = 150, (H - COVER) // 2
        shadow = Image.new("L", (W, H), 0)
        ImageDraw.Draw(shadow).rounded_rectangle(
            (x + 10, y + 24, x + COVER + 10, y + COVER + 24), 28, fill=150
        )
        image.paste(
            Image.new("RGB", (W, H), "#000000"), mask=shadow.filter(ImageFilter.GaussianBlur(30))
        )
        mask = Image.new("L", (COVER, COVER), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, COVER, COVER), 24, fill=255)
        image.paste(art.resize((COVER, COVER)), (x, y), mask)
    draw = ImageDraw.Draw(image)
    tx, width = 960, W - 960 - 140
    title_lines = _lines(draw, title, big, width, 3)
    by_lines = _lines(draw, byline, medium, width, 2)
    height = len(title_lines) * 100 + 24 + len(by_lines) * 60
    y = (H - height) // 2
    for line in title_lines:
        draw.text((tx, y), line, font=big, fill="#eaf4f4")
        y += 100
    y += 24
    for line in by_lines:
        draw.text((tx, y), line, font=medium, fill="#d8d4cc")
        y += 60
    draw.text((W - 80, H - 70), "humpback", font=small, fill="#94aab6", anchor="rs")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _still(exe: str, picture: Path, out: Path) -> list[str]:
    """The picture as a 10-second clip (10 frames a second, so the track can end within a tenth
    of a second; all but the first frame nearly empty). Encoded once: the track loops it."""
    return [exe, "-hide_banner", "-nostats", "-loglevel", "error",
            "-loop", "1", "-framerate", "10", "-i", str(picture), "-t", "10",
            "-c:v", "libx264", "-tune", "stillimage", "-preset", "veryfast",
            "-x264-params", "rc-lookahead=0:threads=1", "-pix_fmt", "yuv420p",
            "-r", "10", "-g", "100", "-f", "mp4", "-y", str(out)]  # fmt: skip


def _command(clip: Path, lossless: bool, seconds: float | None) -> Command:
    """The track's sound under the clip, looped as it is (no video encoding: a second or so)."""
    sound = ["-c:a", "alac"] if lossless else ["-c:a", "aac", "-b:a", "256k"]
    length = ["-t", f"{seconds:.3f}"] if seconds else ["-shortest"]

    def make(exe: str, source: str, out: Path) -> list[str]:
        return [exe, "-hide_banner", "-nostats", "-loglevel", "error",
                "-i", source, "-stream_loop", "-1", "-i", str(clip),
                "-map", "1:v", "-map", "0:a:0", "-map_metadata", "-1", "-c:v", "copy",
                # (AirPlay goes up to 48 kHz: hi-res comes down to its family.)
                "-af", "aformat=sample_rates=44100|48000", *sound, *length,
                "-movflags", "+faststart", "-f", "mp4", "-y", str(out)]  # fmt: skip

    return make


async def screen_video(
    settings: Settings,
    http: httpx.AsyncClient,
    client: PlexServerClient,
    track: Track,
    cover: bytes | None,
    title: str,
    byline: str,
    lossless: bool,
) -> Path:
    """The track as a still now-playing video: from the cache, or made now."""
    if not track.part_key:
        raise TranscodeError("This track has no file")
    path = cached_path(settings, track, f"{title}|{byline}", lossless)
    async with _locks.setdefault(path, asyncio.Lock()):
        if await asyncio.to_thread(path.exists):
            await asyncio.to_thread(path.touch)
            return path
        await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
        fonts = await _fonts(http, settings)
        # (Each process writes files of its own until the video is whole.)
        picture = path.with_name(f"{path.name}.{os.getpid()}.png")
        clip = path.with_name(f"{path.name}.{os.getpid()}.clip.mp4")
        png = await asyncio.to_thread(render, cover, title, byline, fonts)
        await asyncio.to_thread(picture.write_bytes, png)
        partial = path.with_name(f"{path.name}.{os.getpid()}.part")
        exe = ffmpeg_exe(settings)
        seconds = track.duration_ms / 1000 if track.duration_ms else None
        make = _command(clip, lossless, seconds)
        try:
            async with _semaphore:
                still = await asyncio.create_subprocess_exec(
                    *_still(exe, picture, clip),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                )
                _, err = await asyncio.wait_for(still.communicate(), TIMEOUT)
                if still.returncode != 0:
                    raise TranscodeError(f"The picture couldn't be made: {err.decode()[-300:]}")
                code, said = await _run_piped(exe, client, track.part_key, partial, make, TIMEOUT)
                if code != 0 or not partial.exists() or partial.stat().st_size == 0:
                    code, said = await _run_downloaded(
                        exe, client, track.part_key, partial, make, TIMEOUT
                    )
        except (PreviewError, OSError, TimeoutError) as exc:
            partial.unlink(missing_ok=True)
            raise TranscodeError("This track couldn't be made into a screen") from exc
        finally:
            picture.unlink(missing_ok=True)
            clip.unlink(missing_ok=True)
        if code != 0 or not partial.exists() or partial.stat().st_size == 0:
            partial.unlink(missing_ok=True)
            log.warning("now-playing screen for %s failed: %s", track.rating_key, said[-800:])
            raise TranscodeError("This track couldn't be made into a screen")
        partial.replace(path)
        return path
