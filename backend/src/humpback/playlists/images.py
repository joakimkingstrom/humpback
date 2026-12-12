"""Playlist images on a server: its presets (seeded with a starter set, owner-made after), and
making an image for a playlist from one, with the pictures some styles need: the playlist's
album covers, or a photo (an artist's on fanart.tv, an upload, an Unsplash photo).

The image itself is drawn by humpback.playlists.artwork.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import re
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import httpx
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import musicbrainz
from humpback.artwork import text
from humpback.artwork.fetch import USER_AGENT, FetchError, fetch
from humpback.artwork.images import ImageError, hex_rgb, open_image, to_jpeg
from humpback.config import Settings
from humpback.db.instance import get_fanart_api_key
from humpback.db.models import Artist, LibraryConnection, Playlist, PlaylistArtPreset
from humpback.playlists.artwork import ArtStyle, Fit, render

if TYPE_CHECKING:
    from humpback.playlists.builder import Song
    from humpback.plex.server import AnyClient

log = logging.getLogger(__name__)

# The presets a server starts with: (name, style, default for one-click playlists, for gigs).
STARTERS: list[tuple[str, ArtStyle, bool, bool]] = [
    ("Amber night", ArtStyle(), True, False),
    (
        "Plate",
        ArtStyle(
            background="pattern", pattern="dots", colors=["#1f2025", "#3a3b42", "#f2ad45"],
            font="Bricolage Grotesque", text_color="#f2ad45", text_case="none",
            position="center", shadow=False, tag="Humpback",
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


async def presets(db: AsyncSession, library_id: int) -> list[PlaylistArtPreset]:
    """A server's presets, in order: the starter set the first time."""
    found = list(
        await db.scalars(
            select(PlaylistArtPreset)
            .where(PlaylistArtPreset.library_id == library_id)
            .order_by(PlaylistArtPreset.position, PlaylistArtPreset.id)
        )
    )
    if found:
        return found
    for i, (name, style, default, gigs) in enumerate(STARTERS):
        db.add(
            PlaylistArtPreset(
                library_id=library_id, name=name, style=style.model_dump(), position=i,
                is_default=default, for_gigs=gigs,
            )
        )  # fmt: skip
    await db.commit()
    return await presets(db, library_id)


async def default_preset(
    db: AsyncSession, library_id: int, *, gigs: bool = False
) -> PlaylistArtPreset:
    """The preset for one-click playlists (or gig playlists)."""
    found = await presets(db, library_id)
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


# --- a playlist's own image ------------------------------------------------------------------

UPLOAD_ID = re.compile(r"^[0-9a-f]{32}$")
MAX_UPLOAD = 15 * 1024 * 1024
FANART_ASSETS = "https://assets.fanart.tv/"


class UnsplashChoice(BaseModel):
    """A photo chosen on Unsplash, with its credit (shown in Humpback, as Unsplash asks)."""

    id: str = Field(max_length=40)
    url: str = Field(max_length=1000, description="The photo (images.unsplash.com).")
    photographer: str = Field(max_length=200)
    photographer_url: str = Field(max_length=1000)
    page_url: str = Field(max_length=1000)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        if not value.startswith("https://images.unsplash.com/"):
            raise ValueError("Unsplash photos are on images.unsplash.com")
        return value

    @field_validator("photographer_url", "page_url")
    @classmethod
    def _link(cls, value: str) -> str:
        if not value.startswith("https://unsplash.com/"):
            raise ValueError("credit links are Unsplash's")
        return value


class PlaylistArt(BaseModel):
    """A playlist's image: a preset (the server's default, or the gigs' one, unless one is
    chosen), an uploaded image, a photo from Unsplash (always with the name on it, so it's a
    new image), or none (Plex's own mosaic of album covers)."""

    kind: Literal["preset", "upload", "photo", "none"] = "none"
    preset_id: int | None = Field(default=None, description="None: the server's default.")
    gigs: bool = Field(default=False, description="Without a preset: the gig playlists' one.")
    seed: int = Field(default=0, description="Another take on the same preset.")
    colors: list[str] | None = Field(
        default=None, min_length=3, max_length=3, description="This playlist's own colours."
    )
    artist_key: int | None = Field(
        default=None, description="Whose photo (an artist photo); None: who's in it most."
    )
    photo: str | None = Field(
        default=None, description="A chosen fanart.tv photo; None: one at random (the seed)."
    )
    upload: str | None = Field(default=None, description="An uploaded image's id.")
    name_on_upload: bool = Field(default=True, description="The name on the uploaded image.")
    unsplash: UnsplashChoice | None = Field(default=None, description="A photo from Unsplash.")
    applied: str | None = Field(default=None, description="What's in Plex (a digest).")

    @field_validator("colors")
    @classmethod
    def _colours(cls, value: list[str] | None) -> list[str] | None:
        for colour in value or []:
            hex_rgb(colour)
        return value

    @field_validator("photo")
    @classmethod
    def _photo(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(FANART_ASSETS):
            raise ValueError("photos are fanart.tv's")
        return value

    @field_validator("upload")
    @classmethod
    def _upload(cls, value: str | None) -> str | None:
        if value is not None and not UPLOAD_ID.match(value):
            raise ValueError("not an upload")
        return value


def uploads_dir(settings: Settings) -> Path:
    return settings.data_dir / "playlist-images"


def save_upload(settings: Settings, data: bytes) -> str:
    """Keep an uploaded image: decoded, cropped to a square, re-encoded. Returns its id."""
    from PIL import Image, ImageOps

    img = ImageOps.fit(open_image(data).convert("RGB"), (1000, 1000), Image.Resampling.LANCZOS)
    upload_id = uuid.uuid4().hex
    folder = uploads_dir(settings)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{upload_id}.jpg").write_bytes(to_jpeg(img, quality=90))
    return upload_id


def built_path(settings: Settings, playlist_id: int) -> Path:
    """The image last uploaded to Plex for a playlist (shown on the playlists page)."""
    return uploads_dir(settings) / "built" / f"{playlist_id}.jpg"


def read_upload(settings: Settings, upload_id: str) -> bytes | None:
    if not UPLOAD_ID.match(upload_id):
        return None
    try:
        return (uploads_dir(settings) / f"{upload_id}.jpg").read_bytes()
    except OSError:
        return None


async def style_for(db: AsyncSession, library_id: int, art: PlaylistArt) -> ArtStyle:
    """The style a playlist's image is drawn in: its preset (or the default), its colours."""
    preset = await db.get(PlaylistArtPreset, art.preset_id) if art.preset_id else None
    if preset is None or preset.library_id != library_id:
        preset = await default_preset(db, library_id, gigs=art.gigs)
    style = ArtStyle.model_validate(preset.style)
    if art.colors:
        style = style.model_copy(update={"colors": art.colors})
    return style


async def artist_mbid(db: AsyncSession, library_id: int, artist_key: int | None) -> str | None:
    if artist_key is None:
        return None
    mbid = await db.scalar(
        select(Artist.mbid).where(Artist.library_id == library_id, Artist.rating_key == artist_key)
    )
    return mbid if mbid and musicbrainz.MBID.fullmatch(mbid) else None


async def artist_photo(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    mbid: str | None,
    art: PlaylistArt,
) -> tuple[str | None, bytes | None]:
    """The artist photo to use: the chosen one if fanart.tv still has it, else one by the seed."""
    urls = await artist_photos(db, http, settings, mbid) if mbid else []
    url = art.photo if art.photo in urls else pick(urls, art.seed)
    return url, (await picture(http, url) if url else None)


COVER_PX = 340  # each album cover in a 3 x 3 mosaic of a 1000 px image


async def album_covers(client: AnyClient, thumbs: list[str]) -> list[bytes]:
    """Albums' covers from Plex (small: a ninth of the image each); those that fail are skipped."""
    from humpback.errors import LibraryError

    async def one(thumb: str) -> bytes | None:
        try:
            body, _ = await client.photo(thumb, COVER_PX)
        except LibraryError:
            return None
        return body

    found = await asyncio.gather(*(one(t) for t in thumbs[:9]))
    return [b for b in found if b]


def main_artist(songs: list[Song]) -> int | None:
    """The artist with the most songs in the playlist."""
    counts = Counter(s.artist_key for s in songs if s.artist_key is not None)
    return counts.most_common(1)[0][0] if counts else None


def album_thumbs(songs: list[Song]) -> list[str]:
    """The covers of the playlist's nine most played-in albums (by songs in it)."""
    counts = Counter(s.thumb for s in songs if s.thumb)
    return [thumb for thumb, _ in counts.most_common(9)]


async def apply(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    client: AnyClient,
    us: LibraryConnection,
    playlist: Playlist,
    songs: list[Song],
) -> None:
    """Draw the playlist's image and upload it to Plex, unless what's there is the same."""
    art = PlaylistArt.model_validate(playlist.art or {})
    if art.kind == "none" or playlist.playlist_key is None:
        return
    style = await style_for(db, us.library_id, art)
    upload = read_upload(settings, art.upload) if art.kind == "upload" and art.upload else None
    if art.kind == "photo" and art.unsplash is not None:
        upload = await picture(http, art.unsplash.url)
    thumbs = album_thumbs(songs) if style.background == "covers" and upload is None else []
    artist = art.artist_key or main_artist(songs)
    mbid = None
    if style.background == "artist" and upload is None:
        mbid = await artist_mbid(db, us.library_id, artist)
    inputs = json.dumps(
        [playlist.playlist_key, playlist.name, style.model_dump(), art.seed, art.kind,
         art.upload, art.name_on_upload, art.photo, thumbs, mbid,
         art.unsplash.id if art.unsplash else None],
        sort_keys=True,
    )  # fmt: skip
    digest = hashlib.sha256(inputs.encode()).hexdigest()[:24]
    if digest == art.applied:
        return
    if upload is not None:
        pictures = Pictures(covers=[], photo=upload)
        style = style.model_copy(update={"background": "artist"})
    else:
        _, photo = await artist_photo(db, http, settings, mbid, art)
        pictures = Pictures(covers=await album_covers(client, thumbs), photo=photo)
    jpeg, _ = await make(
        http, settings, style, playlist.name, seed=art.seed, pictures=pictures,
        name=art.kind != "upload" or art.name_on_upload,
    )  # fmt: skip
    from humpback.plex.server import writable

    await writable(client).upload_poster(playlist.playlist_key, jpeg)
    target = built_path(settings, playlist.id)
    await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(target.write_bytes, jpeg)
    playlist.art = {**(playlist.art or {}), "applied": digest}


IMAGE_ERRORS = (ImageError, text.FontError, OSError)
