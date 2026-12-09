"""Covers from Plex, kept on disk once fetched.

A page of albums asks for 15 to 40 covers, and each was fetched from Plex (and resized by
it) again for everyone who looked. Plex's artwork paths end in a version, so a kept copy
never goes out of date: a new cover has a new path. The copies live in the data folder
and are trimmed to `MAX_CACHE_BYTES`, the least recently used first (a daily job)."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from pathlib import Path

from plekstender import disk_cache
from plekstender.config import Settings
from plekstender.plex.server import PlexServerClient

log = logging.getLogger(__name__)

MAX_CACHE_BYTES = 1024 * 1024 * 1024
# What's kept: an item's cover or background in a given version. (Not a playlist's or a
# mix's picture, which is one person's, nor a path without a version, which can change.)
KEPT = re.compile(r"^/library/metadata/(\d+)/(thumb|art)/(\d+)$")
# A copy used again is marked as used at most this often (s): it's what keeps it from being
# trimmed, and not worth a write for every request.
MARK_EVERY = 24 * 3600.0


def images_dir(settings: Settings) -> Path:
    return settings.data_dir / "cache" / "images"


def rating_key(path: str) -> int | None:
    """The library item a keepable artwork path is of (None: not one that's kept)."""
    found = KEPT.match(path)
    return int(found[1]) if found else None


def kept_path(settings: Settings, server_id: int, path: str, size: int) -> Path | None:
    found = KEPT.match(path)
    if found is None:
        return None
    key, kind, version = found.groups()
    # (A folder per hundred keys: none grows to tens of thousands of files.)
    return images_dir(settings) / str(server_id) / key[-2:] / f"{key}-{kind}-{version}-{size}.jpg"


def _read(path: Path) -> bytes | None:
    try:
        data = path.read_bytes()
        if time.time() - path.stat().st_mtime > MARK_EVERY:
            path.touch()
    except OSError:
        return None
    return data or None


def _write(path: Path, data: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"{path.name}.{id(data)}.part")
        partial.write_bytes(data)
        partial.replace(path)
    except OSError as exc:  # (a full or read-only disk: the picture is still served)
        log.warning("A cover couldn't be kept at %s: %s", path, exc)


async def photo(
    settings: Settings, client: PlexServerClient, server_id: int, path: str, size: int
) -> tuple[bytes, str]:
    """As `client.photo`: the kept copy when there is one, else from Plex (and kept, when
    it's a JPEG of something keepable). For a caller that has checked the person may see it:
    a kept copy isn't checked against Plex again."""
    kept = kept_path(settings, server_id, path, size)
    if kept is not None:
        data = await asyncio.to_thread(_read, kept)
        if data is not None:
            return data, "image/jpeg"
    data, content_type = await client.photo(path, size)
    if kept is not None and content_type == "image/jpeg" and data:
        await asyncio.to_thread(_write, kept, data)
    return data, content_type


def trim_cache(settings: Settings, max_bytes: int = MAX_CACHE_BYTES) -> int:
    """Remove the least recently used covers beyond `max_bytes`. Returns files removed."""
    return disk_cache.trim(images_dir(settings), max_bytes)
