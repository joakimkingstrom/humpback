"""Text logos in Google Fonts (ported from plex-artist-logos)."""

from __future__ import annotations

import asyncio
import io
import logging
import re
from pathlib import Path
from typing import Literal

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pydantic import BaseModel, Field, field_validator

from humpback.artwork.images import hex_rgb

log = logging.getLogger(__name__)

# The default list (curated in plex-artist-logos), grouped as there. Admins can change the
# instance's list in Settings; see humpback.db.instance.get_fonts.
FONTS: dict[str, list[str]] = {
    "Sans serif": ["Anton", "Raleway"],
    "Serif": ["Cinzel", "Merriweather"],
    "Display": [
        "Allerta Stencil", "Audiowide", "Caesar Dressing", "Coiny", "Fascinate Inline",
        "Faster One", "Frijole", "Germania One", "Gravitas One", "Honk", "Lobster",
        "Metal Mania", "Monoton", "Nosifer", "Orbitron", "Pirata One", "Protest Guerrilla",
        "Rubik Burned", "Rubik Doodle Shadow", "Rubik Glitch", "Rubik Spray Paint",
        "Russo One", "Rye", "Tourney", "UnifrakturMaguntia", "Workbench",
    ],
    "Handwriting": [
        "Alex Brush", "Allura", "Dancing Script", "Gochi Hand", "Great Vibes",
        "Indie Flower", "Italianno", "Mr Dafoe", "Pacifico", "Permanent Marker", "Rock Salt",
    ],
    "Monospace": ["Press Start 2P", "Special Elite", "Bitcount Grid Double Ink"],
}  # fmt: skip
GROUPS = tuple(FONTS)
# Google Fonts family names: letters, digits and spaces.
FONT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ]{0,63}$")
GOOGLE_CSS = "https://fonts.googleapis.com/css2"
FONT_SIZE = 400
LINE_GAP = 50
# A shadow under the text (at FONT_SIZE): how far down and right, how soft, how dark.
SHADOW_OFFSET = 14
SHADOW_BLUR = 12
SHADOW_ALPHA = 0.8
# The outline, and the line under underlined text (at FONT_SIZE).
OUTLINE_WIDTH = 14
UNDERLINE_GAP = 40
UNDERLINE_WIDTH = 26

_locks: dict[str, asyncio.Lock] = {}


class FontError(RuntimeError):
    pass


class NoStyle(FontError):
    """The family has no such weight or style."""


class TextLogo(BaseModel):
    text: str = Field(min_length=1, max_length=120)
    font: str
    rows: int = Field(default=1, ge=1, le=4)
    color: str = "#ffffff"
    case: Literal["none", "upper", "lower"] = "none"
    shadow: bool = False
    align: Literal["left", "center", "right"] = "center"
    bold: bool = False
    italic: bool = False
    underline: bool = False
    outline: bool = False
    outline_color: str = "#000000"

    @field_validator("font")
    @classmethod
    def _font_name(cls, value: str) -> str:
        # Whether the instance offers it is checked by the API (it's a setting).
        if not FONT_NAME.match(value):
            raise ValueError(f"invalid font name {value!r}")
        return value

    @field_validator("color", "outline_color")
    @classmethod
    def _colour(cls, value: str) -> str:
        hex_rgb(value)
        return value


def _file_name(font: str, weight: int = 400, italic: bool = False) -> str:
    stem = re.sub(r"[^A-Za-z0-9]", "", font)
    if weight == 400 and not italic:
        return stem + ".ttf"
    return f"{stem}-{weight}{'i' if italic else ''}.ttf"


def _store(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)


async def _font_url(
    http: httpx.AsyncClient, font: str, weight: int = 400, italic: bool = False
) -> str:
    """The URL of the font's TTF (regular, or `weight` / italic), from the Google Fonts CSS
    API."""
    family = (
        f"{font}:ital,wght@1,{weight}"
        if italic
        else font
        if weight == 400
        else f"{font}:wght@{weight}"
    )
    try:
        # Without a browser User-Agent, Google serves TrueType (which FreeType reads).
        css = await http.get(GOOGLE_CSS, params={"family": family}, timeout=20)
    except httpx.HTTPError as exc:
        raise FontError("Google Fonts couldn't be reached; try again.") from exc
    if css.status_code == 400:
        if weight != 400 or italic:
            raise NoStyle(f"{font!r} has no such weight or style.")
        raise FontError(f"Google Fonts has no font called {font!r}.")
    if css.is_error:
        raise FontError(f"Google Fonts is unavailable (HTTP {css.status_code}).")
    urls = re.findall(r"url\((https://[^)]+)\)", css.text)
    if not urls:
        raise FontError(f"Google Fonts returned no file for {font!r}")
    return str(urls[-1])


async def check_font(http: httpx.AsyncClient, font: str) -> None:
    """Raise FontError unless Google Fonts has this family."""
    if not FONT_NAME.match(font):
        raise FontError("Font names are letters, digits, and spaces, as on fonts.google.com.")
    await _font_url(http, font)


async def font_path(
    http: httpx.AsyncClient, fonts_dir: Path, font: str, weight: int = 400, italic: bool = False
) -> Path:
    """The font's TTF, downloaded from Google Fonts the first time it's used. NoStyle when the
    family hasn't this weight or style (remembered, so it isn't asked again)."""
    if not FONT_NAME.match(font):
        raise FontError(f"invalid font name {font!r}")
    path = fonts_dir / _file_name(font, weight, italic)
    lacking = path.with_suffix(".none")
    if await asyncio.to_thread(path.exists):
        return path
    if await asyncio.to_thread(lacking.exists):
        raise NoStyle(f"{font!r} has no such weight or style.")
    async with _locks.setdefault(path.name, asyncio.Lock()):
        if await asyncio.to_thread(path.exists):
            return path
        try:
            url = await _font_url(http, font, weight, italic)
        except NoStyle:
            await asyncio.to_thread(_store, lacking, b"")
            raise
        except FontError:
            # A few families have no regular weight: the catalogue says which they have.
            from humpback.artwork.catalogue import find

            known = await find(http, fonts_dir, font)
            if known is None or known.weight == weight:
                raise
            url = await _font_url(http, font, known.weight)
        try:
            data = await http.get(url, timeout=30)
            data.raise_for_status()
        except httpx.HTTPError as exc:
            raise FontError(f"Could not download the font {font!r}.") from exc
        await asyncio.to_thread(_store, path, data.content)
        log.info("downloaded font %s", font)
        return path


async def styled_font(http: httpx.AsyncClient, fonts_dir: Path, spec: TextLogo) -> Path:
    """The font for the logo: the family's own bold or italic when asked for. NoStyle when it
    hasn't them (the editor offers only what a font has)."""
    regular = await font_path(http, fonts_dir, spec.font)
    if not (spec.bold or spec.italic):
        return regular
    try:
        return await font_path(http, fonts_dir, spec.font, 700 if spec.bold else 400, spec.italic)
    except NoStyle:
        style = " ".join(w for w, on in (("bold", spec.bold), ("italic", spec.italic)) if on)
        raise NoStyle(f"The font {spec.font} has no {style}.") from None


async def draw(http: httpx.AsyncClient, fonts_dir: Path, spec: TextLogo) -> Image.Image:
    """The logo, its font downloaded first if need be. FontError when it can't be had."""
    path = await styled_font(http, fonts_dir, spec)
    return await asyncio.to_thread(render_text, spec, path)


def render_text(spec: TextLogo, font_file: Path) -> Image.Image:
    """The text on a transparent background, in up to `rows` lines, aligned as asked (bold and
    italic are the font file's own: see styled_font)."""
    text = spec.text.upper() if spec.case == "upper" else spec.text
    text = text.lower() if spec.case == "lower" else text
    words = text.split() or [text]
    per_line = -(-len(words) // spec.rows)
    lines = [" ".join(words[i : i + per_line]) for i in range(0, len(words), per_line)]
    try:
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.truetype(
            str(font_file), FONT_SIZE
        )
    except OSError as exc:
        raise FontError(f"The font {spec.font!r} couldn't be read.") from exc

    colour = (*hex_rgb(spec.color), 255)
    edge = (*hex_rgb(spec.outline_color), 255)
    outline = OUTLINE_WIDTH if spec.outline else 0
    ascent = font.getmetrics()[0] if isinstance(font, ImageFont.FreeTypeFont) else FONT_SIZE
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    rendered = []
    for line in lines:
        left, top, right, bottom = probe.textbbox((0, 0), line, font=font, stroke_width=outline)
        width, height = max(1, int(right - left)), max(1, int(bottom - top))
        # (The line under it: a little below the baseline, through any descenders.)
        under = -top + ascent + UNDERLINE_GAP
        if spec.underline:
            height = max(height, int(under + UNDERLINE_WIDTH + outline))
        img = Image.new("RGBA", (width, height))
        pen = ImageDraw.Draw(img)
        at = (-left, -top)
        if outline:
            pen.text(at, line, font=font, fill=edge, stroke_width=outline, stroke_fill=edge)
            if spec.underline:
                box = (0, under - outline, width - 1, under + UNDERLINE_WIDTH + outline)
                pen.rectangle(box, fill=edge)
        pen.text(at, line, font=font, fill=colour)
        if spec.underline:
            pen.rectangle(
                (outline, under, width - 1 - outline, under + UNDERLINE_WIDTH), fill=colour
            )
        rendered.append(img)
    width = max(i.width for i in rendered)
    height = sum(i.height for i in rendered) + LINE_GAP * (len(rendered) - 1)
    combined = Image.new("RGBA", (width, height))
    y = 0
    for img in rendered:
        room = width - img.width
        x = 0 if spec.align == "left" else room if spec.align == "right" else room // 2
        combined.alpha_composite(img, (x, y))
        y += img.height + LINE_GAP
    return _shadowed(combined) if spec.shadow else combined


def _shadowed(img: Image.Image) -> Image.Image:
    """The text over a soft dark shadow, a little down and to the right, with room for it."""
    pad = SHADOW_BLUR * 3 + SHADOW_OFFSET
    size = (img.width + 2 * pad, img.height + 2 * pad)
    mask = Image.new("L", size, 0)
    mask.paste(img.getchannel("A"), (pad + SHADOW_OFFSET, pad + SHADOW_OFFSET))
    mask = mask.filter(ImageFilter.GaussianBlur(SHADOW_BLUR))
    mask = mask.point(lambda v: int(v * SHADOW_ALPHA))
    out = Image.new("RGBA", size, (0, 0, 0, 255))
    out.putalpha(mask)
    out.alpha_composite(img, (pad, pad))
    return out


PREVIEW_SIZE = 72
PREVIEW_MAX_WIDTH = 1400


def render_preview(font_file: Path, text: str, colour: str) -> bytes:
    """A line of text in the font (a transparent PNG, cropped to the text), for previews."""
    try:
        font = ImageFont.truetype(str(font_file), PREVIEW_SIZE)
    except OSError as exc:
        raise FontError("The font couldn't be read.") from exc
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    left, top, right, bottom = probe.textbbox((0, 0), text, font=font)
    width, height = max(1, int(right - left)), max(1, int(bottom - top))
    pad = 6
    img = Image.new("RGBA", (width + 2 * pad, height + 2 * pad))
    ImageDraw.Draw(img).text((pad - left, pad - top), text, font=font, fill=(*hex_rgb(colour), 255))
    if img.width > PREVIEW_MAX_WIDTH:
        img = img.crop((0, 0, PREVIEW_MAX_WIDTH, img.height))
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
