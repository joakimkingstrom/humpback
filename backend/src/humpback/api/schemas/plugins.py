"""Plugins (humpback.plugins): what an admin sees of each, and what's sent to add one."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field


class PluginKeyOut(BaseModel):
    label: str
    where: str | None


class PluginOut(BaseModel):
    id: str
    name: str
    version: str
    author: str
    about: str
    homepage: str | None
    kind: Literal["gigs", "album_rating", "lyrics", "text", "news", "picture"]
    pictures: Literal["cover", "header", "logo"] | None = Field(
        default=None, description="A picture plugin's: what its pictures are."
    )
    by: Literal["artist", "place", "album", "track", "all"]
    hosts: list[str]
    attribution: str
    key: PluginKeyOut | None = Field(description="The key it needs, if any.")
    has_key: bool
    on: bool
    origin: Literal["index", "address", "file"]
    origin_url: str | None
    sha256: str
    may_pass_on: bool = Field(description="Its source's terms let its data go to others.")
    terms: str | None
    added_at: dt.datetime
    asked_at: dt.datetime | None
    error: str | None
    used_today: int
    most_per_day: int


class PluginAddressIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000, description="Where the plugin's file is.")


class PluginFileIn(BaseModel):
    text: str = Field(min_length=2, max_length=64 * 1024, description="The plugin's file.")


class PluginChangeIn(BaseModel):
    on: bool | None = None
    key: str | None = Field(
        default=None, max_length=500, description='Its key; "" takes it away; null: unchanged.'
    )


class PluginCheckOut(BaseModel):
    """One request, as a test: what it found, or what went wrong."""

    ok: bool
    asked_for: str = Field(description='What it asked about: "Radiohead", "near you".')
    found: int
    sample: list[dict[str, Any]] = Field(description="The first few results, as mapped.")
    error: str | None


class PluginInUseOut(BaseModel):
    """A plugin that's on, as everyone sees it: to name what it found."""

    id: str
    source: str = Field(description='Where what it found is kept: "plugin:<id>".')
    name: str
    kind: Literal["gigs", "album_rating", "lyrics", "text", "news", "picture"]
    pictures: Literal["cover", "header", "logo"] | None = Field(
        default=None, description="A picture plugin's: what its pictures are."
    )
    attribution: str
    homepage: str | None


class PluginIndexEntryOut(BaseModel):
    """A plugin the index lists, and how it stands here."""

    id: str
    name: str
    version: str
    author: str
    about: str
    kind: Literal["gigs", "album_rating", "lyrics", "text", "news", "picture"]
    pictures: Literal["cover", "header", "logo"] | None
    by: Literal["artist", "place", "album", "track", "all"]
    hosts: list[str]
    key: bool = Field(description="It needs a key of the admin's own.")
    sha256: str
    added: bool = Field(description="A plugin with its id is added here.")
    update: bool = Field(description="Added, and the index has another version of it.")


class PluginIndexOut(BaseModel):
    url: str | None = Field(description="Where the index is; null: this server has none.")
    plugins: list[PluginIndexEntryOut]
    error: str | None = Field(description="Why it couldn't be read, if it couldn't.")


class PluginFromIndexIn(BaseModel):
    id: str = Field(min_length=3, max_length=40, description="The plugin's id in the index.")
