"""Album covers' main colours (Library → Stats), worked out by the worker from small
thumbnails of them, and grouped into colour families for the spectrum; and their accents, the
liveliest colour on them, for the apps' colours from what's playing."""

from __future__ import annotations

import asyncio
import colorsys
import datetime as dt
import io
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import cast

import httpx
import numpy as np
from PIL import Image
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import work_pool
from humpback.config import Settings
from humpback.db.models import Album, AlbumColour, LibraryConnection
from humpback.errors import LibraryError
from humpback.plex.server import AnyClient, client_for

log = logging.getLogger(__name__)

THUMB = 64  # px
BATCH = 2000  # covers per run (a few minutes on a local server)
AT_ONCE = 6
# How colours are worked out: covers worked out by an older method are looked at again.
# 2: clusters added up by family, colourfulness as chroma (white covers with dark text
# were black, cream ones red); and how light the whole cover is.
# 3: the accent too.
# 4: how much of it is one colour too.
METHOD = 4
CLUSTERS = 8
# Chroma (0-1) from which a cluster is clearly colourful, and how big a share of the
# biggest neutral family it needs to win over it.
COLOURFUL = 0.25
COLOURFUL_SHARE = 0.6


@dataclass(frozen=True)
class Colour:
    hex: str
    hue: float  # 0-360
    saturation: float  # 0-1 (HLS)
    lightness: float  # 0-1
    brightness: float = 0.5  # 0-1: how light the whole cover is (relative luminance)
    accent: str | None = None  # its liveliest colour (`accent_colour`)
    plain: float | None = None  # 0-1: how much of the cover is one colour (`plain_share`)


@dataclass(frozen=True)
class _Cluster:
    count: int
    rgb: tuple[int, int, int]
    hue: float
    saturation: float
    lightness: float

    @property
    def family(self) -> str:
        return family(self.hue, self.saturation, self.lightness)

    @property
    def chroma(self) -> float:
        return chroma(self.saturation, self.lightness)


def main_colour(image_bytes: bytes) -> Colour:
    """A cover's main colour: its pixels in a few clusters, added up by colour family (a
    white sleeve in three shades of white is white, even if its black text is the biggest
    single cluster). A clearly colourful family nearly as big as a black, grey or white one
    wins (a red logo on a black sleeve stays black; half orange, half grey reads as orange).
    The colour is the family's biggest cluster."""
    with Image.open(io.BytesIO(image_bytes)) as opened:
        whole = opened.convert("RGB")
    image = whole.resize((32, 32))
    accent = accent_colour(image)
    quantized = image.quantize(colors=CLUSTERS, method=Image.Quantize.MEDIANCUT)
    palette = quantized.getpalette() or []
    clusters = []
    found: list[tuple[int, int]] = [(int(n), int(i)) for n, i in quantized.getcolors() or []]  # type: ignore[arg-type]
    for count, index in sorted(found, reverse=True):
        r, g, b = palette[index * 3 : index * 3 + 3]
        h, light, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        clusters.append(_Cluster(count, (r, g, b), h * 360, sat, light))
    if not clusters:
        raise ValueError("an empty image")
    shares: dict[str, int] = {}
    for c in clusters:
        shares[c.family] = shares.get(c.family, 0) + c.count
    winner = max(shares, key=lambda f: shares[f])
    if winner in NEUTRAL:
        colourful: dict[str, int] = {}
        for c in clusters:
            if c.family not in NEUTRAL and c.chroma >= COLOURFUL:
                colourful[c.family] = colourful.get(c.family, 0) + c.count
        if colourful:
            best = max(colourful, key=lambda f: colourful[f])
            if colourful[best] >= shares[winner] * COLOURFUL_SHARE:
                winner = best
    main = next(c for c in clusters if c.family == winner)
    total = sum(c.count for c in clusters)
    brightness = sum(c.count * _luminance(c.rgb) for c in clusters) / total
    r, g, b = main.rgb
    return Colour(
        f"#{r:02x}{g:02x}{b:02x}",
        round(main.hue, 1),
        round(main.saturation, 3),
        round(main.lightness, 3),
        round(brightness, 3),
        accent,
        round(plain_share(whole), 3),
    )


def plain_share(image: Image.Image, shown: np.ndarray | None = None) -> float:
    """How much of a cover is about one colour (0-1): its pixels near its middle one. An
    all but plain cover (`PLAIN`) isn't one to recognise an album by, so the quiz leaves it out.
    `shown` (THUMB by THUMB): only these pixels count."""
    small = image.resize((THUMB, THUMB), Image.Resampling.BOX).convert("LAB")
    pixels = np.asarray(small, np.float32).reshape(-1, 3)
    if shown is not None:
        pixels = pixels[shown.reshape(-1)]
    away = np.linalg.norm(pixels - np.median(pixels, axis=0), axis=1)
    return float((away < SAME_COLOUR).mean())


# The accent: hues in twelve buckets of 30 degrees; a pixel counts by how saturated it is
# (HSV), and only one this saturated, neither near black nor near white (lightness, HLS);
# the winning bucket needs this much in all (about two fully saturated pixels of 32 x 32).
ACCENT_SATURATION = 0.25
ACCENT_DARKEST = 0.12
ACCENT_LIGHTEST = 0.92
ACCENT_LEAST = 2.0

# How far from a cover's usual colour a pixel can be and still count as that colour (in LAB, 0-255
# a channel), and the share of them from which a cover is all but plain: nothing much to
# recognise it by (Back in Black is 0.92, The Velvet Underground & Nico's banana 0.75).
SAME_COLOUR = 12.0
PLAIN = 0.9


def accent_colour(image: Image.Image) -> str | None:
    """A cover's liveliest colour, for the apps' colours from what's playing: the most
    colourful hue, by how much of the cover has it (each pixel weighed by its saturation), as
    the average of its pixels. A red face on a cream sleeve is red, where its main colour is
    white. None for a cover without colour (black, grey, white). The web and iPhone apps
    work it out the same way when the server hasn't yet (coverColour.ts, CoverColours.swift)."""
    weights = [0.0] * 12
    sums = [[0.0, 0.0, 0.0] for _ in range(12)]
    for pixel in image.convert("RGB").get_flattened_data():
        r, g, b = cast(tuple[int, int, int], pixel)
        high, low = max(r, g, b), min(r, g, b)
        saturation = (high - low) / high if high else 0.0
        light = (high + low) / 510
        if saturation < ACCENT_SATURATION or light < ACCENT_DARKEST or light > ACCENT_LIGHTEST:
            continue
        spread = high - low
        if high == r:
            hue = ((g - b) / spread + 6) % 6
        elif high == g:
            hue = (b - r) / spread + 2
        else:
            hue = (r - g) / spread + 4
        bucket = int(hue * 2) % 12
        weights[bucket] += saturation
        for i, v in enumerate((r, g, b)):
            sums[bucket][i] += v * saturation
    best = max(range(12), key=lambda i: weights[i])
    if weights[best] < ACCENT_LEAST:
        return None
    r, g, b = (min(255, max(0, round(v / weights[best]))) for v in sums[best])
    return f"#{r:02x}{g:02x}{b:02x}"


def _luminance(rgb: tuple[int, int, int]) -> float:
    """Relative luminance (WCAG), 0-1."""

    def linear(v: int) -> float:
        x = v / 255
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def chroma(saturation: float, lightness: float) -> float:
    """How colourful (0-1), from HLS: saturation alone overstates it near white and black
    (a cream at 88% lightness can be "40% saturated" and barely coloured)."""
    return (1 - abs(2 * lightness - 1)) * saturation


# Colour families, by hue (degrees), for colours that aren't near black, grey or white.
FAMILIES: Sequence[tuple[str, float, float]] = (
    ("red", 345, 15),
    ("orange", 15, 40),
    ("yellow", 40, 70),
    ("green", 70, 165),
    ("teal", 165, 195),
    ("blue", 195, 255),
    ("purple", 255, 290),
    ("pink", 290, 345),
)
ORDER = [name for name, _, _ in FAMILIES] + ["white", "grey", "black"]
NEUTRAL = ("white", "grey", "black")
GREY = 0.13  # chroma below this: no colour to speak of
PALE = 0.16  # very light and below this: white (cream, off-white)


def family(hue: float, saturation: float, lightness: float) -> str:
    """Which family a colour is in: black, grey or white when there's little colour to it
    (by chroma: see `chroma`)."""
    c = chroma(saturation, lightness)
    if lightness < 0.12 or (c < GREY and lightness < 0.3):
        return "black"
    if lightness > 0.92 or (c < GREY and lightness > 0.75) or (c < PALE and lightness > 0.82):
        return "white"
    if c < GREY:
        return "grey"
    for name, start, end in FAMILIES:
        if (start <= hue < end) if start < end else (hue >= start or hue < end):
            return name
    return "red"


async def _colour_of(client: AnyClient, thumb: str) -> Colour | None:
    try:
        content, _type = await client.photo(thumb, THUMB)
    except LibraryError, httpx.HTTPError:
        return None
    try:
        return await work_pool.quick(main_colour, content)
    except Exception:  # Pillow raises many kinds for broken images
        return None


async def colour_covers(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, limit: int = BATCH
) -> int:
    """Work out the colours of covers not looked at yet (or changed), server by server with
    the owner's connection. Returns how many were looked at."""
    owners = list(await db.scalars(select(LibraryConnection).where(LibraryConnection.is_owner)))
    done = 0
    for conn in owners:
        if done >= limit:
            break
        rows = await db.execute(
            select(Album.item_key, Album.thumb)
            .outerjoin(
                AlbumColour,
                (AlbumColour.library_id == Album.library_id)
                & (AlbumColour.item_key == Album.item_key),
            )
            .where(
                Album.library_id == conn.library_id,
                Album.section_key.in_(conn.music_section_keys),
                Album.thumb.is_not(None),
                (AlbumColour.thumb.is_(None))
                | (AlbumColour.thumb != Album.thumb)
                | (AlbumColour.method < METHOD),
            )
            .order_by(Album.added_at.desc().nulls_last())
            .limit(limit - done)
        )
        todo = [(key, thumb) for key, thumb in rows.all() if thumb]
        if not todo:
            continue
        try:
            client = client_for(settings, http, conn)
        except Exception as exc:  # the token can't be read: reconnecting fixes it
            log.info("Cover colours skipped for server %s: %s", conn.library_id, exc)
            continue
        gate = asyncio.Semaphore(AT_ONCE)

        async def one(
            thumb: str, client: AnyClient = client, gate: asyncio.Semaphore = gate
        ) -> Colour | None:
            async with gate:
                return await _colour_of(client, thumb)

        colours = await asyncio.gather(*(one(thumb) for _, thumb in todo))
        now = dt.datetime.now(dt.UTC)
        values = [
            {
                "library_id": conn.library_id,
                "item_key": key,
                "thumb": thumb,
                "hex": c.hex if c else None,
                "hue": c.hue if c else None,
                "saturation": c.saturation if c else None,
                "lightness": c.lightness if c else None,
                "brightness": c.brightness if c else None,
                "accent": c.accent if c else None,
                "plain": c.plain if c else None,
                "method": METHOD,
                "checked_at": now,
            }
            for (key, thumb), c in zip(todo, colours, strict=True)
        ]
        for start in range(0, len(values), 1000):
            stmt = insert(AlbumColour).values(values[start : start + 1000])
            await db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["library_id", "item_key"],
                    set_={
                        c: stmt.excluded[c]
                        for c in (
                            "thumb",
                            "hex",
                            "hue",
                            "saturation",
                            "lightness",
                            "brightness",
                            "accent",
                            "plain",
                            "method",
                            "checked_at",
                        )
                    },
                )
            )
        await db.commit()
        done += len(todo)
    return done
