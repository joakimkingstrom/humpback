"""Playlist images: a 1000 px square with the playlist's name on it, in a preset's style.

A style (a server owner's preset, or a playlist's own colours on top of one) says what's behind
the name (a colour, a gradient, a glow, a pattern, the playlist's album covers, or a photo: an
artist's from fanart.tv, an upload, an Unsplash photo) and how the name looks (font, colour,
size, case, where it goes, a shadow or a panel behind it, a small line above it). A seed varies
the angle, the offsets and the order of the colours, so "make another" gives a new take on the
same style.

The name is fitted into at most three rows, as large as it goes, never smaller than 7.2% of the
side (72 px at 1000: still readable at Plexamp's list size). A name that won't fit at that size
is cut at a word, with "…", and the result says so (`Fit`), for the warning before saving.
"""

from __future__ import annotations

import io
import logging
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
from pydantic import BaseModel, Field, field_validator

from plekstender.artwork.images import ImageError, hex_rgb, open_image
from plekstender.artwork.text import FONT_NAME, FontError

log = logging.getLogger(__name__)

SIZE = 1000
MIN_TEXT = 0.072  # of the side: the smallest the name is drawn
MAX_TEXT = {"smaller": 0.14, "normal": 0.2, "larger": 0.27}  # the largest, by text size
MAX_ROWS = 3
PAD = 0.08  # margin, of the side

Background = Literal["solid", "gradient", "radial", "pattern", "covers", "artist"]
# Backgrounds that need a picture: the album covers, or a photo.
NEEDS_PICTURES = ("covers", "artist")


class ArtStyle(BaseModel):
    """How a playlist image looks (a preset's settings)."""

    background: Background = "gradient"
    pattern: Literal["stripes", "dots", "grid", "rings"] = "stripes"
    colors: list[str] = Field(
        default_factory=lambda: ["#f2ad45", "#d95926", "#3a1c4a"], min_length=3, max_length=3
    )
    font: str = "Anton"
    text_color: str = "#ffffff"
    text_size: Literal["smaller", "normal", "larger"] = "normal"
    text_case: Literal["none", "upper", "lower"] = "upper"
    position: Literal["center", "bottomleft", "topleft"] = "bottomleft"
    shadow: bool = True
    panel: bool = False
    tag: str = Field(default="", max_length=40, description="A small line above the name.")

    @field_validator("colors")
    @classmethod
    def _colours(cls, value: list[str]) -> list[str]:
        for colour in value:
            hex_rgb(colour)
        return value

    @field_validator("text_color")
    @classmethod
    def _colour(cls, value: str) -> str:
        hex_rgb(value)
        return value

    @field_validator("font")
    @classmethod
    def _font_name(cls, value: str) -> str:
        if not FONT_NAME.match(value):
            raise ValueError(f"invalid font name {value!r}")
        return value


@dataclass(frozen=True)
class Fit:
    """How the name fits: its rows, the font size (at 1000 px), and whether it was cut."""

    lines: list[str]
    font_px: int
    fits: bool

    @property
    def shown(self) -> str:
        return " ".join(self.lines)


def cased(style: ArtStyle, title: str) -> str:
    text = " ".join(title.split())
    if style.text_case == "upper":
        return text.upper()
    if style.text_case == "lower":
        return text.lower()
    return text


def _font(font_file: Path, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(str(font_file), max(1, size))
    except OSError as exc:
        raise FontError("The font couldn't be read.") from exc


def fit(style: ArtStyle, title: str, font_file: Path, side: int = SIZE) -> Fit:
    """The name in 1 to 3 rows, as large as it fits (see the module's docstring)."""
    text = cased(style, title)
    words = text.split() or [" "]
    # Widths scale with the font size: measure once at 100 px.
    probe = _font(font_file, 100)
    measured: dict[str, float] = {}

    def per_px(word: str) -> float:
        if word not in measured:
            measured[word] = probe.getlength(word) / 100
        return measured[word]

    space = probe.getlength(" ") / 100
    ascent, descent = probe.getmetrics()
    line_h = (ascent + descent) / 100  # the font's own line height

    def width(row: list[str]) -> float:
        return sum(per_px(w) for w in row) + space * (len(row) - 1)

    room_w = side * (0.7 if style.panel else 1 - 2 * PAD)
    room_h = side * 0.6
    biggest = side * MAX_TEXT[style.text_size]
    smallest = side * MIN_TEXT
    best: tuple[float, list[list[str]]] | None = None
    for rows in range(1, min(MAX_ROWS, len(words)) + 1):
        for split in _splits(words, rows):
            widest = max(width(r) for r in split) or 1
            size = min(room_w / widest, room_h / (rows * line_h), biggest)
            if best is None or size > best[0] + 0.01:
                best = (size, split)
    assert best is not None
    if best[0] >= smallest:
        return Fit([" ".join(r) for r in best[1]], round(best[0] * SIZE / side), True)
    # Too long: fill three rows at the smallest size, cut at a word, add "…".
    limit = room_w / smallest
    lines: list[list[str]] = [[]]
    used = 0
    for word in words:
        if per_px(word) > limit:  # one word wider than a row: cut it
            while word and probe.getlength(word + "…") / 100 > limit:
                word = word[:-1]
            word += "…"
        if width([*lines[-1], word]) <= limit:
            lines[-1].append(word)
            used += 1
            continue
        if len(lines) == MAX_ROWS:
            break
        lines.append([word])
        used += 1
    if used < len(words):
        last = lines[-1]
        while last and width([*last[:-1], last[-1] + "…"]) > limit:
            last.pop()
        if last:
            last[-1] += "…"
        else:
            lines[-1] = ["…"]
    return Fit([" ".join(r) for r in lines if r], round(smallest * SIZE / side), False)


def _splits(words: list[str], rows: int) -> list[list[list[str]]]:
    n = len(words)
    if rows == 1:
        return [[words]]
    if rows == 2:
        return [[words[:i], words[i:]] for i in range(1, n)]
    return [[words[:i], words[i:j], words[j:]] for i in range(1, n - 1) for j in range(i + 1, n)]


# --- backgrounds ----------------------------------------------------------------------------


def _palette(stops: list[tuple[int, int, int]]) -> list[int]:
    """256 colours from evenly spaced stops, as a flat palette."""
    out: list[int] = []
    for i in range(256):
        t = i / 255 * (len(stops) - 1)
        k = min(int(t), len(stops) - 2)
        f = t - k
        a, b = stops[k], stops[k + 1]
        out += [round(a[c] + (b[c] - a[c]) * f) for c in range(3)]
    return out


def _mapped(mask: Image.Image, stops: list[tuple[int, int, int]]) -> Image.Image:
    img = mask.convert("P")
    img.putpalette(_palette(stops))
    return img.convert("RGB")


def _gradient(side: int, colours: list[tuple[int, int, int]], angle: float) -> Image.Image:
    diagonal = math.ceil(side * math.sqrt(2)) + 2
    mask = Image.linear_gradient("L").resize((diagonal, diagonal), Image.Resampling.BILINEAR)
    mask = mask.rotate(angle, resample=Image.Resampling.BILINEAR)
    left = (diagonal - side) // 2
    return _mapped(mask.crop((left, left, left + side, left + side)), colours)


def _glow(side: int, colours: list[tuple[int, int, int]], cx: float, cy: float) -> Image.Image:
    # Pillow's radial gradient: 0 in the middle, 255 at half the side from it.
    reach = round(side * 2.4)
    mask = Image.radial_gradient("L").resize((reach, reach), Image.Resampling.BILINEAR)
    left, top = round(reach / 2 - cx * side), round(reach / 2 - cy * side)
    inner, middle, outer = colours[1], colours[0], colours[2]
    return _mapped(mask.crop((left, top, left + side, top + side)), [inner, middle, outer])


def _pattern(
    side: int, style: ArtStyle, colours: list[tuple[int, int, int]], rng: random.Random
) -> Image.Image:
    base, ink = colours[0], colours[1]
    if style.pattern == "stripes":
        diagonal = math.ceil(side * math.sqrt(2)) + 2
        img = Image.new("RGB", (diagonal, diagonal), base)
        draw = ImageDraw.Draw(img)
        band = side * 0.035
        x = -rng.random() * band * 3
        while x < diagonal:
            draw.rectangle((x, 0, x + band, diagonal), fill=ink)
            x += band * 3
        img = img.rotate(rng.randrange(360), resample=Image.Resampling.BICUBIC, fillcolor=base)
        left = (diagonal - side) // 2
        return img.crop((left, left, left + side, left + side))
    img = Image.new("RGB", (side, side), base)
    draw = ImageDraw.Draw(img)
    gap = side * 0.075
    if style.pattern == "dots":
        r = gap * 0.17
        ox, oy = rng.random() * gap, rng.random() * gap
        for i in range(-1, int(side / gap) + 2):
            for j in range(-1, int(side / gap) + 2):
                x, y = ox + i * gap, oy + j * gap
                draw.ellipse((x - r, y - r, x + r, y + r), fill=ink)
    elif style.pattern == "grid":
        cell = gap * 1.3
        line = max(1, round(side * 0.003))
        ox, oy = rng.random() * cell, rng.random() * cell
        for i in range(-1, int(side / cell) + 2):
            draw.rectangle((ox + i * cell, 0, ox + i * cell + line, side), fill=ink)
            draw.rectangle((0, oy + i * cell, side, oy + i * cell + line), fill=ink)
    else:  # rings
        cx, cy = (0.15 + rng.random() * 0.7) * side, (0.15 + rng.random() * 0.7) * side
        step = side * 0.056
        r = side * 1.5
        while r > 0:
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=ink)
            inner = r - step * 0.3
            if inner > 0:
                draw.ellipse((cx - inner, cy - inner, cx + inner, cy + inner), fill=base)
            r -= step
    return img


def _square(data: bytes, side: int) -> Image.Image:
    return ImageOps.fit(open_image(data).convert("RGB"), (side, side), Image.Resampling.LANCZOS)


def _darken(img: Image.Image, amount: float) -> Image.Image:
    return Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), amount)


def _covers(
    side: int, covers: list[bytes], colours: list[tuple[int, int, int]], rng: random.Random
) -> Image.Image:
    """Up to nine album covers, three by three (in an order the seed picks), darkened."""
    img = Image.new("RGB", (side, side), colours[0])
    cell = math.ceil(side / 3)
    order = list(covers)
    rng.shuffle(order)
    for i in range(9):
        x, y = (i % 3) * cell, (i // 3) * cell
        if order:
            try:
                img.paste(_square(order[i % len(order)], cell), (x, y))
                continue
            except ImageError:
                log.info("An album cover for a playlist image couldn't be read")
        img.paste(colours[1 + i % 2], (x, y, x + cell, y + cell))
    return _darken(img, 0.38)


def background(
    style: ArtStyle,
    side: int,
    seed: int,
    *,
    covers: list[bytes] | None = None,
    photo: bytes | None = None,
) -> Image.Image:
    rng = random.Random(seed)  # noqa: S311 - looks, not secrets
    colours = [hex_rgb(c) for c in style.colors]
    if rng.random() > 0.5:
        colours[1], colours[2] = colours[2], colours[1]
    if style.background == "solid":
        return Image.new("RGB", (side, side), colours[0])
    if style.background == "gradient":
        return _gradient(side, colours, rng.randrange(360))
    if style.background == "radial":
        return _glow(side, colours, 0.15 + rng.random() * 0.7, 0.15 + rng.random() * 0.7)
    if style.background == "pattern":
        return _pattern(side, style, colours, rng)
    if style.background == "covers":
        return _covers(side, covers or [], colours, rng)
    if photo is not None:
        return _darken(_square(photo, side), 0.22)
    return _gradient(side, colours, rng.randrange(360))  # no photo to use


# --- the name -------------------------------------------------------------------------------


def _light(colour: tuple[int, int, int]) -> bool:
    r, g, b = colour
    return 0.299 * r + 0.587 * g + 0.114 * b > 150


def render(
    style: ArtStyle,
    title: str,
    font_file: Path,
    *,
    seed: int = 0,
    side: int = SIZE,
    covers: list[bytes] | None = None,
    photo: bytes | None = None,
    name: bool = True,
) -> tuple[bytes, Fit]:
    """The image (a JPEG) and how the name fits. `name=False`: the background alone (an upload
    the person wants without the name)."""
    img = background(style, side, seed, covers=covers, photo=photo).convert("RGBA")
    result = fit(style, title, font_file, side)
    if name and title.strip():
        img = _with_name(img, style, result, font_file, side)
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=90, optimize=True)
    return out.getvalue(), result


def _with_name(
    img: Image.Image, style: ArtStyle, result: Fit, font_file: Path, side: int
) -> Image.Image:
    size = round(result.font_px * side / SIZE)
    font = _font(font_file, size)
    ascent, descent = font.getmetrics()
    line_h = ascent + descent
    colour = hex_rgb(style.text_color)
    light = _light(colour)
    tag_font = ImageFont.load_default(size=max(8, round(side * 0.032)))
    tag = style.tag.strip().upper()
    tag_h = round(side * 0.032 * 1.6) if tag else 0
    widths = [font.getlength(line) for line in result.lines]
    block_w = max([*widths, tag_font.getlength(tag) if tag else 0])
    block_h = tag_h + line_h * len(result.lines)
    pad = round(side * PAD)
    inset = round(side * 0.04) if style.panel else 0
    if style.position == "center":
        x0 = (side - block_w) / 2
        y0 = (side - block_h) / 2
    else:
        x0 = pad + inset
        y0 = pad + inset if style.position == "topleft" else side - pad - inset - block_h

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    if style.panel:
        fill = (0, 0, 0, 148) if light else (255, 255, 255, 209)
        draw.rounded_rectangle(
            (x0 - inset, y0 - inset, x0 + block_w + inset, y0 + block_h + inset),
            radius=round(side * 0.02),
            fill=fill,
        )
    placed: list[tuple[float, float, str, ImageFont.FreeTypeFont | ImageFont.ImageFont]] = []
    y = y0
    if tag:
        tx = x0 + (block_w - tag_font.getlength(tag)) / 2 if style.position == "center" else x0
        placed.append((tx, y, tag, tag_font))
        y += tag_h
    for line, w in zip(result.lines, widths, strict=True):
        lx = x0 + (block_w - w) / 2 if style.position == "center" else x0
        placed.append((lx, y, line, font))
        y += line_h
    if style.shadow:
        shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
        shadow_draw = ImageDraw.Draw(shade)
        ink = (0, 0, 0, 150) if light else (255, 255, 255, 150)
        offset = side * 0.006
        for x, ty, text, f in placed:
            shadow_draw.text((x, ty + offset), text, font=f, fill=ink)
        img = Image.alpha_composite(img, shade.filter(ImageFilter.GaussianBlur(side * 0.012)))
    for x, ty, text, f in placed:
        alpha = 217 if f is tag_font else 255
        draw.text((x, ty), text, font=f, fill=(*colour, alpha))
    return Image.alpha_composite(img, layer)
