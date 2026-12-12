from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field

__all__ = [
    "MetadataDecideIn",
    "MetadataMismatchOut",
    "MetadataMismatchesOut",
    "MetadataOut",
    "MetadataPassedIn",
    "MetadataRulesIn",
    "MetadataServerDecideIn",
    "MetadataServerIn",
    "MetadataServerOut",
    "MetadataSuggestionGroupOut",
    "MetadataSuggestionOut",
    "MetadataSuggestionsOut",
]

Rule = Literal["never", "fill", "suggest", "replace"]
Change = Literal["adds", "more", "changes"]


class MetadataServerOut(BaseModel):
    """Taking metadata from one paired server."""

    peer_id: int
    name: str
    take: bool = Field(description="Its metadata is taken (off until an admin turns it on).")
    taken: int = Field(description="Answers of its held here.")
    passed: int = Field(
        default=0,
        description="Of those, the ones another server made and this one passed on.",
    )
    taken_at: dt.datetime | None
    checked: int = Field(description="Answers of its checked against the source.")
    mismatches: int = Field(description="Those that weren't what the source says.")
    stopped_at: dt.datetime | None = Field(
        description="When too many didn't match: nothing more is taken. What it gave stays "
        "until an admin decides."
    )
    kept_at: dt.datetime | None = Field(
        description="When an admin decided that what a stopped server gave is to stay."
    )
    problem: str | None
    answers: dict[str, dict[str, int]] = Field(
        description="Its answers by kind (release, country, members, cover) and how each checked "
        "out: ok, near (off by a spelling or an accent), mismatch, due (waiting to be checked), "
        "unchecked."
    )


class MetadataOut(BaseModel):
    """What this server does with metadata it looks up or is given, field by field."""

    has_library: bool
    start: str = Field(description="add, leave or keep (the starting points), or custom.")
    own: dict[str, Rule] = Field(description="Each field's rule for this server's own lookups.")
    friends: dict[str, Rule] = Field(description="Each field's rule for paired servers.")
    network: dict[str, Rule] = Field(
        description="Each field's rule for what servers of the open network agree on."
    )
    choices: dict[str, dict[str, list[Rule]]] = Field(
        description="The rules each field can have, by source (own, friends, network)."
    )
    applied: dict[str, int] = Field(description="Albums (artists, tracks) with something taken in.")
    applied_at: dt.datetime | None
    open: dict[str, int] = Field(description="Suggestions waiting, by field.")
    held: int = Field(description="Releases this server asked MusicBrainz about itself.")
    given: int = Field(description="Answers held from paired servers.")
    waiting: int = Field(description="Releases still to ask about.")
    passed_days: int = Field(
        description="What a paired server passes on from other servers is taken once it has "
        "had it this many days, and then counts as its own (0: never taken)."
    )
    servers: list[MetadataServerOut]


class MetadataMismatchOut(BaseModel):
    """An answer of a paired server's that wasn't what the source says."""

    key: str
    kind: Literal["release", "country", "members", "cover"]
    title: str | None = Field(description="The album, artist or track in the library it's about.")
    artist: str | None = Field(description="An album's artist.")
    said: dict[str, Any] = Field(description="What the server said.")
    found: dict[str, Any] = Field(description="What the source said when asked.")
    pack: str | None = Field(description="The hash of the signed pack it came in.")
    at: dt.datetime | None


class MetadataMismatchesOut(BaseModel):
    total: int
    items: list[MetadataMismatchOut]


class MetadataServerDecideIn(BaseModel):
    """What becomes of what a server gave: it stays, or it's all taken out."""

    keep: bool


class MetadataRulesIn(BaseModel):
    start: Literal["add", "leave", "keep"] | None = None
    own: dict[str, Rule] | None = None
    friends: dict[str, Rule] | None = None
    network: dict[str, Rule] | None = None


class MetadataServerIn(BaseModel):
    take: bool


class MetadataPassedIn(BaseModel):
    days: int = Field(ge=0, le=365)


class MetadataSuggestionOut(BaseModel):
    id: int
    kind: Literal["album", "artist", "track"]
    field: str
    change: Change = Field(
        description="adds (there's nothing there), more (detail beside what's there) or "
        "changes (what's there)."
    )
    library_id: int
    rating_key: int
    title: str
    artist: str | None = Field(description="An album's or a track's artist.")
    thumb: str | None
    value: dict[str, Any] = Field(description="What's offered.")
    was: dict[str, Any] = Field(description="What it is now.")
    by: str | None = Field(description="The paired server it came from (None: MusicBrainz).")


class MetadataSuggestionGroupOut(BaseModel):
    """Suggestions that can be decided as one: a field, a kind of change, a source."""

    field: str
    change: Change
    peer: int = Field(
        description="The paired server they come from (0: this server's lookups; -1: what "
        "the open network agrees on)."
    )
    by: str | None = Field(description="That server's name (None: this server's lookups).")
    count: int
    examples: list[MetadataSuggestionOut] = Field(description="The first few of them.")


class MetadataSuggestionsOut(BaseModel):
    total: int
    items: list[MetadataSuggestionOut]


class MetadataDecideIn(BaseModel):
    """Accept or refuse suggestions: the ones named, or every open one of a group (a field,
    a kind of change, a source, or any of them together)."""

    accept: bool
    ids: list[int] | None = Field(default=None, max_length=500)
    field: str | None = Field(default=None, max_length=20)
    change: Change | None = None
    peer: int | None = Field(
        default=None,
        ge=-1,
        description="A paired server's (0: this server's own lookups; -1: the open network's).",
    )
