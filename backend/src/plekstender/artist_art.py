"""fanart.tv pictures for the library's artists (Play mode's artist pages): the most liked
background and HD logo, fetched the first time they're asked for and kept under
DATA_DIR/artist-art. Each artist is looked at again after a month (fanart.tv gains images);
one with none is remembered too, so it isn't asked about on every visit.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
from pathlib import Path
from typing import Literal

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender import discover_art, musicbrainz
from plekstender.artwork import images
from plekstender.artwork import service as artwork
from plekstender.artwork.fetch import FetchError, fetch
from plekstender.artwork.images import ImageError
from plekstender.artwork.sources import SourceError
from plekstender.config import Settings
from plekstender.db.instance import get_fanart_api_key
from plekstender.db.models import Artist

log = logging.getLogger(__name__)

Kind = Literal["background", "logo"]
# fanart.tv's kinds for each (the first that has one), and the size kept (a box).
FANART: dict[Kind, tuple[tuple[str, ...], int]] = {
    "background": (("artistbackground",), 1920),
    "logo": (("hdmusiclogo", "musiclogo"), 800),
}
LOOK_AGAIN = dt.timedelta(days=30)
MAX_BYTES = 15 * 1024 * 1024
_locks: dict[str, asyncio.Lock] = {}


def folder(settings: Settings) -> Path:
    return settings.data_dir / "artist-art"


def path(settings: Settings, mbid: str, kind: Kind) -> Path:
    return folder(settings) / f"{mbid}-{kind}.img"


def _checked(settings: Settings, mbid: str) -> Path:
    return folder(settings) / f"{mbid}.checked"


def _fresh(marker: Path) -> bool:
    try:
        return time.time() - marker.stat().st_mtime < LOOK_AGAIN.total_seconds()
    except OSError:
        return False


def known(settings: Settings, mbid: str | None) -> dict[Kind, bool] | None:
    """What fanart.tv has for the artist, from what's been fetched already (None: it hasn't
    been asked yet, or not lately): nothing is fetched here."""
    if not mbid or not musicbrainz.MBID.fullmatch(mbid) or not _fresh(_checked(settings, mbid)):
        return None
    return {kind: path(settings, mbid, kind).is_file() for kind in FANART}


async def picture(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, artist: Artist, kind: Kind
) -> bytes | None:
    """The artist's background or logo from fanart.tv (None: no API key, no MusicBrainz ID,
    or fanart.tv has none)."""
    api_key, _ = await get_fanart_api_key(db, settings)
    if not api_key:
        return None
    mbid = await artwork.artist_mbid(db, http, settings, artist)
    if not mbid or not musicbrainz.MBID.fullmatch(mbid):
        return None
    async with _locks.setdefault(mbid, asyncio.Lock()):
        if not _fresh(_checked(settings, mbid)):
            await _look_up(http, settings, api_key, mbid)
    try:
        return await asyncio.to_thread(path(settings, mbid, kind).read_bytes)
    except OSError:
        return None


async def _look_up(http: httpx.AsyncClient, settings: Settings, api_key: str, mbid: str) -> None:
    try:
        data = await discover_art.fanart_data(http, settings, api_key, mbid)
    except SourceError as exc:
        log.info("fanart.tv for %s: %s", mbid, exc)
        return  # (not remembered: asked again next time)
    for kind, (fanart_kinds, box) in FANART.items():
        target = path(settings, mbid, kind)
        url = discover_art.best(data, fanart_kinds)
        if not url:
            target.unlink(missing_ok=True)
            continue
        try:
            raw, _ = await fetch(http, url, max_bytes=MAX_BYTES)
            body, _ = await asyncio.to_thread(images.thumbnail, raw, box)
        except FetchError, ImageError:
            continue
        await asyncio.to_thread(discover_art.save, target, body)
    await asyncio.to_thread(discover_art.save, _checked(settings, mbid), b"")
