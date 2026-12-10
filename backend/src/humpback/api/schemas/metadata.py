from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field

__all__ = [
    "MetadataDecideIn",
    "MetadataOut",
    "MetadataRulesIn",
    "MetadataServerIn",
    "MetadataServerOut",
    "MetadataSuggestionOut",
    "MetadataSuggestionsOut",
]

Rule = Literal["never", "fill", "suggest", "replace"]


class MetadataServerOut(BaseModel):
    """Taking metadata from one paired server."""

    peer_id: int
    name: str
    take: bool = Field(description="Its metadata is taken (off until an admin turns it on).")
    taken: int = Field(description="Answers of its held here.")
    taken_at: dt.datetime | None
    checked: int = Field(description="Answers of its checked against the source.")
    mismatches: int = Field(description="Those that weren't what the source says.")
    stopped_at: dt.datetime | None = Field(
        description="When too many didn't match: what it gave was taken out."
    )
    problem: str | None
    evidence: list[dict[str, Any]] = Field(
        description="The answers that didn't match: key, said, found, pack (its hash), at."
    )


class MetadataOut(BaseModel):
    """What this server does with metadata it looks up or is given, field by field."""

    has_library: bool
    start: str = Field(description="add, leave or keep (the starting points), or custom.")
    own: dict[str, Rule] = Field(description="Each field's rule for this server's own lookups.")
    friends: dict[str, Rule] = Field(description="Each field's rule for paired servers.")
    choices: dict[str, dict[str, list[Rule]]] = Field(
        description="The rules each field can have, by source (own, friends)."
    )
    applied: dict[str, int] = Field(description="Albums (artists) with something taken in.")
    applied_at: dt.datetime | None
    open: dict[str, int] = Field(description="Suggestions waiting, by field.")
    held: int = Field(description="Releases this server asked MusicBrainz about itself.")
    given: int = Field(description="Answers held from paired servers.")
    waiting: int = Field(description="Releases still to ask about.")
    servers: list[MetadataServerOut]


class MetadataRulesIn(BaseModel):
    start: Literal["add", "leave", "keep"] | None = None
    own: dict[str, Rule] | None = None
    friends: dict[str, Rule] | None = None


class MetadataServerIn(BaseModel):
    take: bool


class MetadataSuggestionOut(BaseModel):
    id: int
    kind: Literal["album", "artist"]
    field: str
    server_id: int
    rating_key: int
    title: str
    artist: str | None = Field(description="An album's artist.")
    thumb: str | None
    value: dict[str, Any] = Field(description="What's offered.")
    was: dict[str, Any] = Field(description="What it is now.")
    by: str | None = Field(description="The paired server it came from (None: MusicBrainz).")


class MetadataSuggestionsOut(BaseModel):
    total: int
    items: list[MetadataSuggestionOut]


class MetadataDecideIn(BaseModel):
    """Accept or refuse suggestions: the ones named, or every open one of a field."""

    accept: bool
    ids: list[int] | None = Field(default=None, max_length=500)
    field: str | None = Field(default=None, max_length=20)
