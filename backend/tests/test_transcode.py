"""Transcoding: tracks converted with ffmpeg (a lower quality, CD quality from hi-res, or a
format the browser can't play), cached and served in ranges; and shared links' cap."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import update

from plekstender import casting, origins, sharing
from plekstender.config import get_settings
from plekstender.db import get_sessionmaker
from plekstender.db.models import Track
from plekstender.player import transcode
from plekstender.previews import ffmpeg_exe
from tests.fakes import CSRF, FakePlex, client_for
from tests.test_sync import owner_with_library

PLAYER = "test-player-0001"


def flac(tmp: Path, name: str, rate: int, bits: int, seconds: float = 3.0) -> bytes:
    """A FLAC file of a tone at `rate` Hz, `bits` deep."""
    out = tmp / f"{name}.flac"
    fmt = "s16" if bits == 16 else "s32"
    subprocess.run(  # noqa: S603 - test fixture, fixed arguments
        [
            ffmpeg_exe(get_settings()),
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate={rate}:duration={seconds}",
            "-ac",
            "2",
            "-c:a",
            "flac",
            "-sample_fmt",
            fmt,
            "-y",
            str(out),
        ],
        check=True,
    )
    return out.read_bytes()


def probe(tmp: Path, data: bytes, suffix: str) -> str:
    """What ffmpeg says about a file (its streams)."""
    path = tmp / f"probe{suffix}"
    path.write_bytes(data)
    done = subprocess.run(  # noqa: S603 - test helper, fixed arguments
        [ffmpeg_exe(get_settings()), "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stderr


def describe(tmp: Path, data: bytes, suffix: str) -> str:
    """What ffmpeg says the audio is (codec, rate, sample format)."""
    return next(line for line in probe(tmp, data, suffix).splitlines() if "Audio:" in line)


@pytest.fixture(scope="module")
def files(tmp_path_factory: pytest.TempPathFactory) -> dict[str, bytes]:
    tmp = tmp_path_factory.mktemp("transcode")
    return {"cd": flac(tmp, "cd", 44100, 16), "hires": flac(tmp, "hires", 96000, 24)}


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    sharing.forget_counts()
    yield
    origins.forget()
    sharing.forget_counts()


def test_targets_and_caps() -> None:
    assert transcode.media_type("aac192") == "audio/mp4"
    assert transcode.media_type("cd44") == "audio/flac"
    assert transcode.codec_args("aac128")[-6:] == [
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        "-f",
        "mp4",
    ]
    assert "s16" in transcode.codec_args("cd48") and "aresample=48000" in " ".join(
        transcode.codec_args("cd48")
    )

    def track(kbps: int) -> Track:  # (a 4-minute file at an average of `kbps`)
        return Track(file_size=kbps * 240_000 // 8, duration_ms=240_000)

    assert transcode.capped(track(900), "original") is None
    assert transcode.capped(track(320), "320") is None  # already within it
    assert transcode.capped(track(900), "192") == "aac192"
    assert transcode.capped(track(950), "cd") is None  # CD-quality FLAC
    assert transcode.capped(track(3000), "cd") == "cd44"  # hi-res
    assert transcode.capped(Track(file_size=None, duration_ms=None), "128") == "aac128"


@pytest.mark.db
async def test_converted_streams(
    app: FastAPI, plex: FakePlex, files: dict[str, bytes], tmp_path: Path
) -> None:
    plex.library.part_files = {300: files["cd"], 301: files["hires"]}
    owner, sid = await owner_with_library(app, plex)
    base = f"/api/servers/{sid}/player/tracks"

    # AAC at a bitrate: an MP4 file, in ranges.
    aac = await owner.get(f"{base}/300/stream", params={"player": PLAYER, "t": "aac128"})
    assert aac.status_code == 200, aac.text
    assert aac.headers["content-type"] == "audio/mp4"
    assert aac.headers["accept-ranges"] == "bytes"
    assert aac.content[4:8] == b"ftyp"
    assert "aac" in describe(tmp_path, aac.content, ".m4a")
    size = len(aac.content)
    assert int(aac.headers["content-length"]) == size
    part = await owner.get(
        f"{base}/300/stream",
        params={"player": PLAYER, "t": "aac128"},
        headers={"Range": "bytes=100-199"},
    )
    assert part.status_code == 206
    assert part.content == aac.content[100:200]
    assert part.headers["content-range"] == f"bytes 100-199/{size}"
    tail = await owner.get(
        f"{base}/300/stream",
        params={"player": PLAYER, "t": "aac128"},
        headers={"Range": "bytes=-10"},
    )
    assert tail.content == aac.content[-10:]
    past = await owner.get(
        f"{base}/300/stream",
        params={"player": PLAYER, "t": "aac128"},
        headers={"Range": f"bytes={size}-"},
    )
    assert past.status_code == 416

    # Made once: the second time it's the cached file (Plex isn't asked again).
    cached = list((get_settings().data_dir / "transcodes").rglob("300-*-aac128.m4a"))
    assert len(cached) == 1
    plex.library.part_files = {}
    again = await owner.get(f"{base}/300/stream", params={"player": PLAYER, "t": "aac128"})
    assert again.status_code == 200 and again.content == aac.content
    plex.library.part_files = {300: files["cd"], 301: files["hires"]}

    # Hi-res to CD quality: FLAC, 16-bit at 44.1 kHz.
    cd = await owner.get(f"{base}/301/stream", params={"player": PLAYER, "t": "cd44"})
    assert cd.status_code == 200, cd.text
    assert cd.headers["content-type"] == "audio/flac"
    audio = describe(tmp_path, cd.content, ".flac")
    assert "flac" in audio and "44100 Hz" in audio and "s16" in audio
    assert len(cd.content) < len(files["hires"])

    # Something ffmpeg can't read: a clear failure, nothing cached.
    plex.library.part_files = {302: b"not audio at all" * 100}
    bad = await owner.get(f"{base}/302/stream", params={"player": PLAYER, "t": "aac192"})
    assert bad.status_code == 502
    assert not list((get_settings().data_dir / "transcodes").rglob("302-*"))

    assert (
        await owner.get(f"{base}/300/stream", params={"player": PLAYER, "t": "mp3"})
    ).status_code == 422


@pytest.mark.db
async def test_shared_links_are_capped(
    app: FastAPI, plex: FakePlex, files: dict[str, bytes]
) -> None:
    plex.library.part_files = {300: files["cd"]}
    owner, sid = await owner_with_library(app, plex)
    origins.add("https://music.example.org")
    on = {"enabled": True, "expiry": "never", "bandwidth_mb": 2000, "quality": "128"}
    turned = await owner.put("/api/admin/sharing", json=on, headers=CSRF)
    assert turned.status_code == 200, turned.text
    assert turned.json()["quality"] == "128"
    link = (
        await owner.post(
            f"/api/servers/{sid}/shares",
            json={"kind": "album", "rating_key": 200, "expiry": "never"},
            headers=CSRF,
        )
    ).json()
    stranger = client_for(app)

    # Within the cap (the fake library's files are tiny): as it is.
    small = await stranger.get(f"/api/s/{link['token']}/tracks/0/stream")
    assert small.headers["content-type"] == "audio/flac"
    assert small.content == files["cd"]

    # Above it: converted to AAC at 128 kbps.
    async with get_sessionmaker()() as db:
        await db.execute(update(Track).where(Track.rating_key == 300).values(file_size=40_000_000))
        await db.commit()
    big = await stranger.get(f"/api/s/{link['token']}/tracks/0/stream")
    assert big.status_code == 200, big.text
    assert big.headers["content-type"] == "audio/mp4"
    assert big.content[4:8] == b"ftyp"


def test_airplay_grants() -> None:
    settings = get_settings()
    grant = casting.sign_grant(settings, 7, now=1000)
    assert casting.verify_grant(settings, grant, now=1000) == 7
    assert casting.verify_grant(settings, grant, now=1000 + casting.LINK_FOR + 1) is None
    _, until, mac = grant.split(".")
    assert casting.verify_grant(settings, f"8.{until}.{mac}", now=1000) is None
    # A track's cast link isn't a grant, nor the other way round.
    link = casting.sign(settings, 7, 300, now=1000)
    assert casting.verify_grant(settings, link, now=1000) is None
    assert casting.verify(settings, grant, now=1000) is None


@pytest.mark.db
async def test_airplay_screen(
    app: FastAPI, plex: FakePlex, files: dict[str, bytes], tmp_path: Path
) -> None:
    plex.library.part_files = {300: files["cd"]}
    # (Google Fonts out of reach: the screen uses Pillow's own font.)
    plex.router.get(url__regex=r"https://fonts\.(google|googleapis|gstatic)\.com/.*").respond(404)
    owner, sid = await owner_with_library(app, plex)
    made = await owner.post(f"/api/servers/{sid}/airplay", headers=CSRF)
    assert made.status_code == 200, made.text
    base = made.json()["base"].removeprefix("http://testserver")
    assert base.startswith("/api/cast/tv/")

    # The Apple TV (no login): the track as a still video, with its sound (lossless: ALAC).
    tv = client_for(app)
    video = await tv.get(f"{base}/300.mp4", params={"l": "1"})
    assert video.status_code == 200, video.text
    assert video.headers["content-type"] == "video/mp4"
    assert video.content[4:8] == b"ftyp"
    said = probe(tmp_path, video.content, ".mp4")
    assert "Video: h264" in said and "1920x1080" in said
    assert "Audio: alac" in said
    part = await tv.get(f"{base}/300.mp4", params={"l": "1"}, headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and part.content == video.content[:100]

    # Lossy: AAC. Someone else's track, or a forged key: nothing.
    aac = await tv.get(f"{base}/300.mp4")
    assert aac.status_code == 200
    assert "Audio: aac" in probe(tmp_path, aac.content, ".mp4")
    assert (await tv.get(f"{base}/999.mp4")).status_code == 404
    assert (await tv.get("/api/cast/tv/1.99999999999.forged/300.mp4")).status_code == 404
