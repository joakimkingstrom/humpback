"""Playlist images on a server: its presets (seeded with a starter set, owner-made after), and
making an image for a playlist from one, with the pictures some styles need: the playlist's
album covers, or a photo (an artist's on fanart.tv, an upload, an Unsplash photo).

The image itself is drawn by plekstender.playlists.artwork.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.artwork import text
from plekstender.artwork.fetch import USER_AGENT, FetchError, fetch
from plekstender.config import Settings
from plekstender.db.instance import get_fanart_api_key
from plekstender.db.models import PlaylistArtPreset
from plekstender.playlists.artwork import ArtStyle, Fit, render

log = logging.getLogger(__name__)

# The presets a server starts with: (name, style, default for one-click playlists, for gigs).
STARTERS: list[tuple[str, ArtStyle, bool, bool]] = [
    ("Amber night", ArtStyle(), True, False),
    (
        "Plate",
        ArtStyle(
            background="pattern", pattern="dots", colors=["#1f2025", "#3a3b42", "#f2ad45"],
            font="Bricolage Grotesque", text_color="#f2ad45", text_case="none",
            position="center", shadow=False, tag="Plekstender",
        ),
        False, False,
    ),
    (
        "Night drive",
        ArtStyle(
            background="radial", colors=["#0d0f2b", "#3987e5", "#05060f"], font="Orbitron",
            position="center",
        ),
        False, False,
    ),
    (
        "Paper",
        ArtStyle(
            background="pattern", pattern="stripes", colors=["#f1efe9", "#e4dccb", "#d95926"],
            font="Permanent Marker", text_color="#1c1d21", text_case="none", position="topleft",
            shadow=False,
        ),
        False, False,
    ),
    (
        "Record shop",
        ArtStyle(
            background="covers", colors=["#17181c", "#292a30", "#f2ad45"], font="Raleway",
            text_case="none", panel=True, tag="Mixtape",
        ),
        False, False,
    ),
    (
        "Artist photo",
        ArtStyle(background="artist", font="Anton", text_size="larger"),
        False, True,
    ),
]  # fmt: skip

FANART_FOR = 24 * 3600  # seconds an artist's fanart.tv list is kept (in memory)
_fanart: dict[str, tuple[float, list[str]]] = {}


async def presets(db: AsyncSession, server_id: int) -> list[PlaylistArtPreset]:
    """A server's presets, in order: the starter set the first time."""
    found = list(
        await db.scalars(
            select(PlaylistArtPreset)
            .where(PlaylistArtPreset.server_id == server_id)
            .order_by(PlaylistArtPreset.position, PlaylistArtPreset.id)
        )
    )
    if found:
        return found
    for i, (name, style, default, gigs) in enumerate(STARTERS):
        db.add(
            PlaylistArtPreset(
                server_id=server_id, name=name, style=style.model_dump(), position=i,
                is_default=default, for_gigs=gigs,
            )
        )  # fmt: skip
    await db.commit()
    return await presets(db, server_id)


async def default_preset(
    db: AsyncSession, server_id: int, *, gigs: bool = False
) -> PlaylistArtPreset:
    """The preset for one-click playlists (or gig playlists)."""
    found = await presets(db, server_id)
    chosen = next((p for p in found if (p.for_gigs if gigs else p.is_default)), None)
    return chosen or found[0]


def fonts_dir(settings: Settings) -> Path:
    return settings.data_dir / "fonts"


async def font_file(http: httpx.AsyncClient, settings: Settings, font: str) -> Path:
    """The style's font (downloaded from Google Fonts the first time); Anton if it can't be."""
    try:
        return await text.font_path(http, fonts_dir(settings), font)
    except text.FontError as exc:
        log.info("Playlist image font %s: %s; using Anton", font, exc)
        return await text.font_path(http, fonts_dir(settings), "Anton")


async def artist_photos(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, mbid: str
) -> list[str]:
    """An artist's photos on fanart.tv (square ones first), or none (no key, nothing there)."""
    hit = _fanart.get(mbid)
    if hit is not None and time.monotonic() - hit[0] < FANART_FOR:
        return hit[1]
    key, _ = await get_fanart_api_key(db, settings)
    if not key:
        return []
    try:
        resp = await http.get(
            f"{settings.fanart_api_url.rstrip('/')}/music/{mbid}",
            params={"api_key": key},
            headers={"User-Agent": USER_AGENT},
            timeout=20,
        )
    except httpx.HTTPError:
        return []
    urls: list[str] = []
    if resp.status_code == 200:
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        for kind in ("artistthumb", "artistbackground"):
            for image in data.get(kind) or []:
                url = str(image.get("url") or "") if isinstance(image, dict) else ""
                if url.startswith("https://"):
                    urls.append(url)
    _fanart[mbid] = (time.monotonic(), urls)
    return urls


def pick(urls: list[str], seed: int) -> str | None:
    """One of the photos, the same for a seed ("Random": a new seed each time)."""
    return random.Random(seed).choice(urls) if urls else None  # noqa: S311 - looks, not secrets


async def picture(http: httpx.AsyncClient, url: str) -> bytes | None:
    """A photo from the web (checked like other image downloads), or None."""
    try:
        body, _ = await fetch(http, url)
    except FetchError as exc:
        log.info("Playlist image photo %s: %s", url, exc)
        return None
    return body


@dataclass(frozen=True)
class Pictures:
    """What a style's background may need: album covers, and a photo."""

    covers: list[bytes]
    photo: bytes | None = None


async def make(
    http: httpx.AsyncClient,
    settings: Settings,
    style: ArtStyle,
    title: str,
    *,
    seed: int,
    pictures: Pictures,
    side: int = 1000,
    name: bool = True,
) -> tuple[bytes, Fit]:
    """The image (a JPEG) for a playlist, and how its name fits."""
    path = await font_file(http, settings, style.font)
    return await asyncio.to_thread(
        render,
        style,
        title,
        path,
        seed=seed,
        side=side,
        covers=pictures.covers,
        photo=pictures.photo,
        name=name,
    )


def preset_out(preset: PlaylistArtPreset) -> dict[str, Any]:
    return {
        "id": preset.id,
        "name": preset.name,
        "style": ArtStyle.model_validate(preset.style).model_dump(),
        "is_default": preset.is_default,
        "for_gigs": preset.for_gigs,
    }
