"""Broadcasts: a public link to what someone's playing right now."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from humpback.api.schemas.library import AboutTextOut
from humpback.api.schemas.player import Handover, SkipFade
from humpback.artist_flags import ArtistFlag
from humpback.player.transcode import Quality

Lasts = Literal["stop", "1", "7"]
Can = Literal["listen", "request", "add"]
MOST_LISTENERS = 50


def _no_nul(text: str) -> str:
    if "\x00" in text:
        raise ValueError("There's a character in it that can't be used")
    return text


def _fits(key: int) -> int:
    if not -(2**63) <= key < 2**63:
        raise ValueError("There's nothing with that number")
    return key


# What anyone may send a broadcast, without signing in: only what the database takes, so nonsense
# is refused (422) before it gets there.
PlainText = Annotated[str, AfterValidator(_no_nul)]
AnyKey = Annotated[int, AfterValidator(_fits)]


class BroadcastIn(BaseModel):
    """A broadcast to start: what listeners see, how many there's room for, and how long the
    link lasts."""

    show_queue: bool = Field(default=True, description="Listeners see what's coming up.")
    most: int = Field(default=20, ge=1, le=MOST_LISTENERS, description="Listeners at once.")
    lasts: Lasts = Field(default="stop", description='Until it\'s stopped ("stop"), or days.')
    player: str | None = Field(
        default=None,
        max_length=80,
        description="The player to broadcast, when it's another of yours (one this controls). "
        "None: this one.",
    )
    quality: Quality = Field(
        default="original",
        description="The most listeners are sent; tracks above it are converted. Never above the "
        "admin's for public links.",
    )
    can: Can = Field(
        default="listen",
        description="What listeners can do: only listen, ask for tracks and vote for them, or "
        "add them to the queue themselves.",
    )
    from_playlist: int | None = Field(
        default=None,
        description="Where they may ask from: a playlist of yours (its `playlist_key`). None: "
        "the library, as your search has it.",
    )
    auto_add: bool = Field(
        default=False,
        description="The request with the most votes goes in the queue by itself, when fewer "
        "than two tracks are lined up (besides a radio's own).",
    )


class BroadcastChange(BaseModel):
    """What to change on a broadcast (only what's sent)."""

    show_queue: bool | None = None
    most: int | None = Field(default=None, ge=1, le=MOST_LISTENERS)
    player: str | None = Field(
        default=None, max_length=80, description="Broadcast this player of yours instead."
    )
    quality: Quality | None = None
    can: Can | None = None
    from_playlist: int | None = Field(default=None, description="0: the library.")
    auto_add: bool | None = None
    requests_open: bool | None = Field(default=None, description="Taking requests just now.")


class BroadcastRequestOut(BaseModel):
    """A track a listener asked for, waiting for you."""

    id: int
    item_key: int
    title: str
    artist: str | None
    album: str | None
    thumb: str | None
    by: str | None = Field(description="Who asked, if they said.")
    votes: int


class BroadcastAddedOut(BaseModel):
    """A track a listener added, still to come."""

    item_id: int = Field(description="Its place in the queue.")
    item_key: int
    title: str
    artist: str | None
    album: str | None
    thumb: str | None
    by: str | None = Field(description="Who added it, if they said.")


class BroadcastOut(BaseModel):
    """Your broadcast, while it's on."""

    token: str = Field(description="The link is {address}/live/{token}.")
    address: str | None = Field(description="The address chosen for links.")
    player: str
    client: str | None = Field(description="What that player is, for people to read.")
    on_air: bool = Field(description="Something's playing (or paused); else listeners wait.")
    listeners: int
    show_queue: bool
    most: int
    quality: Quality = Field(description="As it's sent: the admin's, when that's lower.")
    can: Can
    from_playlist: int | None
    auto_add: bool
    requests_open: bool
    requests: list[BroadcastRequestOut] = Field(description="The most votes first.")
    added: list[BroadcastAddedOut] = Field(
        default_factory=list, description="What listeners added, in the order it plays."
    )
    started_at: dt.datetime
    expires_at: dt.datetime | None


class OnAirTrack(BaseModel):
    """A track on a broadcast: `id` is its place in the queue, not the track's own key."""

    id: int
    title: str
    artist: str | None
    album: str | None
    year: int | None = None
    duration_ms: int | None
    requested: bool = Field(default=False, description="A listener asked for it.")
    by: str | None = Field(default=None, description="The listener who added it, if they said.")
    playable: bool = Field(
        description="False: it plays from another server, which only sends it to its friends."
    )


class OnAirRequest(BaseModel):
    """A track listeners asked for, waiting."""

    id: int
    key: int = Field(description="The track, as a search gives it.")
    title: str
    artist: str | None
    by: str | None = Field(description="Who asked, if they said.")
    votes: int
    voted: bool = Field(description="By you.")


class OnAirFound(BaseModel):
    """A track that can be asked for."""

    key: int
    title: str
    artist: str | None
    album: str | None
    duration_ms: int | None
    on: Literal["playing", "coming"] | None = Field(
        description="It's playing, or in the queue already."
    )


class OnAirAsk(BaseModel):
    listener: PlainText = Field(max_length=64, description="Who you are (the line's hello).")
    key: AnyKey
    name: str | None = Field(default=None, max_length=60, description="Your name, if you like.")


class OnAirVote(BaseModel):
    listener: PlainText = Field(max_length=64)
    on: bool = Field(description="False: taken back.")


class OnAirOut(BaseModel):
    """What's on a broadcast now (the `now` events down its line)."""

    state: Literal["playing", "paused", "off"]
    by: str
    listeners: int
    track: OnAirTrack | None = None
    position_ms: int = Field(default=0, description="Where it is as this is sent.")
    next_id: int | None = Field(
        default=None, description="The track after it, to load ahead (None: none, or not playable)."
    )
    handover: Handover | None = Field(
        default=None,
        description="How the next track will start, to do the same here. None: not known.",
    )
    skipped: SkipFade | None = Field(
        default=None, description="This track was skipped to with a fade: how long it took."
    )
    coming: list[OnAirTrack] | None = Field(
        default=None, description="What's coming up; None when that isn't shown."
    )
    quality: Quality = Field(
        default="original", description="What tracks are sent as now: ask for them with it."
    )
    can: Can = Field(default="listen", description="What listeners can do.")
    requests_open: bool = Field(
        default=False, description="Requests and votes, or tracks, are taken."
    )
    look_in: str | None = Field(
        default=None, description="The playlist requests are from. None: the library."
    )
    requests: list[OnAirRequest] = Field(default_factory=list, description="The most votes first.")


class OnAirMember(BaseModel):
    name: str
    instruments: list[str]
    begin: str | None
    end: str | None
    current: bool


class OnAirAbout(BaseModel):
    """About the track playing, for listeners: the artist and the album as the library and its
    sources describe them. Nothing of whose library it is (no ratings, no scrobbles)."""

    artist: str | None = None
    artist_text: AboutTextOut | None = None
    country: str | None = Field(default=None, description="ISO 3166.")
    flag: ArtistFlag | None = Field(
        default=None,
        description="A flag of their own, shown in place of their country's; None: they have none.",
    )
    genres: list[str] = Field(default_factory=list)
    members: list[OnAirMember] = Field(default_factory=list)
    similar: list[str] = Field(default_factory=list)
    picture: bool = Field(default=False, description="There's a picture of the artist.")
    album: str | None = None
    year: int | None = None
    album_text: AboutTextOut | None = None
