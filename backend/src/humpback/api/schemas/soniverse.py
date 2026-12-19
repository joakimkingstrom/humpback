"""The soniverse: a library's artists placed by what they sound like (humpback.soniverse)."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field


class SoniverseArtistOut(BaseModel):
    key: int
    name: str
    tracks: int = Field(description="How many of their tracks you can see.")
    genre: str = Field(description="One of the eight broad genres, or other.")
    style: str | None = Field(default=None, description="Their likeliest style in that genre.")
    p3: list[float] = Field(description="Where they are in 3D: x, y and z, mostly within 1.")
    p2: list[float] = Field(description="Where they are in 2D (a layout of its own): x and y.")
    crowd3: float = Field(description="How crowded it is around them in 3D, 0 to 1.")
    crowd2: float = Field(description="How crowded it is around them in 2D, 0 to 1.")
    near: list[int] = Field(
        default_factory=list, description="The artists on the map they sound most like."
    )


class SoniverseOut(BaseModel):
    """`ready`: here it is. `waiting`: the library's analysis hasn't been worked into a map
    yet. `unavailable`: the library isn't one of Humpback's own, so there's no analysis."""

    state: Literal["ready", "waiting", "unavailable"]
    artists: list[SoniverseArtistOut] = Field(default_factory=list)
    missing: int = Field(default=0, description="Artists not on the map yet: nothing analysed.")
    made_at: dt.datetime | None = None


class SoniverseTracksIn(BaseModel):
    artists: list[int] = Field(min_length=1, max_length=500)


class SoniverseTracksOut(BaseModel):
    item_keys: list[int]
