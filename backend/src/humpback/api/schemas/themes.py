"""Themes: the app's look, as data.

A theme is a small JSON file of settings (corners, line widths, shadows, outlines, colours). The
app turns it into CSS itself (frontend/src/themes/compile.ts): nothing in the file is ever used
as CSS, HTML or script, so a theme can only choose from what's described here. Every field is
checked, and anything else is turned down (an unknown field, a value out of range, a colour that
isn't #rrggbb, text too hard to read). docs/themes.md describes the format for theme makers.

The frontend checks an uploaded file against the same rules before it shows it
(frontend/src/themes/definition.ts); the examples in frontend/src/themes/examples/ are checked
by both, so the two can't drift apart.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

THEME_FORMAT = 1
BUILT_IN_STYLES = ("soft", "pop")
# The app's own styles that came after people could upload theirs: a theme kept from before with
# one of these ids makes way for the app's.
LATER_STYLES = ("chart", "receiver")

ThemeColour = Literal["text", "muted", "border", "accent"]

HEX = r"^#[0-9a-fA-F]{6}$"
# (Words a person reads: no control characters. They're only ever shown as text.)
PLAIN = r"^[^\x00-\x1f\x7f]*$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ThemeLines(_Strict):
    """The frames: under the header, beside the sidebars, above the player bar; round cards,
    menus and dialogs."""

    width: StrictInt = Field(ge=1, le=4, description="In pixels.")
    colour: ThemeColour = Field(default="text", description="One of the app's colours.")


class ThemeOutlines(_Strict):
    """The smaller things: fields, dropdowns, pills, toggles, checkboxes, small pictures."""

    width: StrictInt = Field(ge=1, le=3, description="In pixels.")
    colour: ThemeColour = "text"


class ThemeShadows(_Strict):
    """Solid shadows (no blur) on cards and what floats, down and to the right."""

    offset: StrictInt = Field(ge=1, le=12, description="How far, in pixels, for a card.")
    colour: ThemeColour = "text"


class ThemeHeadings(_Strict):
    weight: StrictInt = Field(ge=400, le=900, description="400 regular to 900 black, in 100s.")
    tracking: float = Field(default=0, ge=-0.08, le=0.08, description="Letter spacing, in em.")

    @model_validator(mode="after")
    def _hundreds(self) -> ThemeHeadings:
        if self.weight % 100:
            raise ValueError("headings.weight goes in hundreds (400, 500, … 900)")
        return self


class ThemePalette(_Strict):
    """The app's own colours, in one of light or dark (the accent stays the person's)."""

    bg: StrictStr = Field(pattern=HEX, description="The page.")
    surface: StrictStr = Field(pattern=HEX, description="Cards and panels.")
    surface_2: StrictStr = Field(pattern=HEX, description="Fields, and things on cards.")
    border: StrictStr = Field(pattern=HEX, description="Hairlines.")
    text: StrictStr = Field(pattern=HEX)
    muted: StrictStr = Field(pattern=HEX, description="Quieter text.")

    @model_validator(mode="after")
    def _readable(self) -> ThemePalette:
        for over in ("bg", "surface", "surface_2"):
            if contrast(self.text, getattr(self, over)) < 4.5:
                raise ValueError(f"text on {over} is too hard to read (it needs a contrast of 4.5)")
        if contrast(self.muted, self.bg) < 3:
            raise ValueError("muted on bg is too hard to read (it needs a contrast of 3)")
        return self


class ThemePalettes(_Strict):
    dark: ThemePalette | None = None
    light: ThemePalette | None = None


class ThemeDefinition(_Strict):
    """A theme: a style beside light and dark. Everything but the names is optional; what's left
    out stays as the app's own look (Soft)."""

    format: Literal[1] = Field(description="The theme format's version.")
    id: StrictStr = Field(
        pattern=r"^[a-z][a-z0-9-]{1,29}$",
        description="Short, lower case: what the app knows it by (`neon-nights`).",
    )
    name: StrictStr = Field(min_length=1, max_length=30, pattern=PLAIN)
    description: StrictStr = Field(default="", max_length=140, pattern=PLAIN)
    author: StrictStr = Field(default="", max_length=60, pattern=PLAIN)
    corners: StrictInt | None = Field(
        default=None, ge=0, le=24, description="Cards' corners, in pixels (the rest follow)."
    )
    pills: Literal["square", "round"] | None = Field(
        default=None, description="Pills (tags, filters): squared off, or round."
    )
    lines: ThemeLines | None = None
    outlines: ThemeOutlines | None = None
    shadows: ThemeShadows | None = None
    lift: StrictInt | None = Field(
        default=None, ge=0, le=8, description="Hovered tiles move up and to the left, in pixels."
    )
    buttons: Literal["solid", "outlined"] | None = Field(
        default=None,
        description="The main buttons (play, MOAR!): framed with a solid shadow they sink into "
        "when pressed, or just framed.",
    )
    toggles: Literal["filled"] | None = Field(
        default=None, description="Segment toggles: one frame, the chosen one filled."
    )
    pictures: StrictInt | None = Field(
        default=None, ge=0, le=4, description="Outlines round covers and artist pictures, in px."
    )
    headings: ThemeHeadings | None = None
    colours: ThemePalettes | None = None


def contrast(a: str, b: str) -> float:
    """WCAG's contrast ratio between two #rrggbb colours (1 to 21)."""

    def luminance(colour: str) -> float:
        channels = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)
