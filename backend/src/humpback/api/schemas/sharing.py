"""Public links."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

from humpback.player.transcode import Quality


class SharingAddress(BaseModel):
    url: str
    source: str = Field(description="APP_URL, Tailscale or EXTRA_ORIGINS.")
    https: bool = Field(description="Links work here (https only).")


class SharingOut(BaseModel):
    """Public links: whether they're on, where they work, and the admin's settings."""

    enabled: bool
    broadcasts: bool = Field(
        description="Broadcasts are on: a public link to what someone's playing."
    )
    can_enable: bool = Field(description="One of the app's addresses is https.")
    addresses: list[SharingAddress]
    address: str | None = Field(description="The address offered first.")
    expiry: Literal["never", "1", "7", "30"]
    bandwidth_mb: int | None
    quality: Quality = Field(description="The most a link sends; above it, converted.")


class MixLook(BaseModel):
    """How a mix tape or a CD looks: what's written on it, the note beside it (in one of the
    handwritings), its colours, and (a tape) what it sounds like."""

    title: str = Field(min_length=1, max_length=28, description="On the card, the tape, the disc.")
    note: str = Field(default="", max_length=100, description="Written underneath.")
    message: str = Field(
        default="", max_length=240, description="A note beside it when it's opened; empty: none."
    )
    hand: str = Field(
        default="caveat",
        pattern=r"^(caveat|marker|apple|indie|shadows|reenie|font:[A-Za-z0-9][A-Za-z0-9 ]{0,63})$",
        description="One of the six handwritings that come with the app, or font:<family>: one "
        "of the fonts offered in Settings (its Handwriting group).",
    )
    shell: Literal["clear", "cream", "black", "smoke", "red", "blue"] = Field(
        default="cream", description="A tape: the cassette's and its case's colour (clear: none)."
    )
    disc: Literal["silver", "gold", "white"] = "silver"
    paper: str = Field(
        default="cream",
        pattern=r"^(white|cream|kraft|blue|rose|#[0-9a-fA-F]{6})$",
        description="The card's and the note's paper: one of the papers, or a colour (#rrggbb).",
    )
    ink: str = Field(
        default="blue",
        pattern=r"^(black|blue|red|green|purple|#[0-9a-fA-F]{6})$",
        description="The pen: one of the pens, or a colour (#rrggbb).",
    )
    cover: Literal["half", "full"] = Field(
        default="half", description="The picture: above the writing, or over the whole front."
    )
    sound: Literal["chrome", "played", "loved"] = Field(
        default="played",
        description="A tape: how worn it sounds (whoever listens can turn it off).",
    )
    side_a: int | None = Field(
        default=None,
        ge=0,
        le=500,
        description="A tape: how many of its tracks are on side A (the rest on side B). None: "
        "as many as fit in side A's 45 minutes (mixes made before the sides were chosen).",
    )


MIX_PICTURE_MAX = 3_000_000  # a mix's picture, as a data: URL (kept, or on its link)


class MixIn(BaseModel):
    """A mix tape or a CD as it's left, to come back to."""

    kind: Literal["tape", "cd"]
    look: MixLook
    songs: list[int] = Field(
        max_length=500, description="In order (as many as fit: only the time counts)."
    )
    playlist_id: int | None = Field(default=None, description="Made from it (None: from scratch).")
    picture: str | None = Field(
        default=None,
        max_length=MIX_PICTURE_MAX,
        description='Its picture (a data: URL); None keeps the one it has, "" takes it off.',
    )


class MixSongOut(BaseModel):
    item_key: int
    title: str
    artist: str | None
    thumb: str | None
    duration_ms: int | None


class MixOut(BaseModel):
    id: int
    kind: Literal["tape", "cd"]
    title: str
    look: MixLook
    count: int = Field(description="Songs on it.")
    playlist_id: int | None
    picture: bool
    updated_at: dt.datetime


class MixDetail(MixOut):
    songs: list[MixSongOut] = Field(description="In order; ones that are gone are left out.")


class SoniverseShareOptions(BaseModel):
    """What a soniverse's link shows besides where the artists are and their genres."""

    names: bool = Field(default=True, description="The artists' names (off: just the dots).")
    tracks: bool = Field(default=False, description="How many tracks each artist has.")


class ShareLinkIn(BaseModel):
    """An album or a song (by its key); a mix tape or a CD: made from a playlist (its id),
    with its songs (in order) and its look; or the library's soniverse."""

    kind: Literal["album", "song", "tape", "cd", "soniverse"]
    item_key: int = Field(
        description="The album or song; a mix's playlist (its id), or 0 for one made from "
        "scratch; 0 for the soniverse."
    )
    expiry: Literal["never", "1", "7", "30"] = "never"
    songs: list[int] | None = Field(default=None, min_length=1, max_length=500)
    look: MixLook | None = None
    picture: str | None = Field(
        default=None,
        max_length=MIX_PICTURE_MAX,
        description="A mix's picture (a playlist image, as a data: URL, from its preview).",
    )
    soniverse: SoniverseShareOptions | None = Field(
        default=None, description="The soniverse's: what it shows (None: names, no tracks)."
    )


class ShareCountry(BaseModel):
    code: str | None = Field(description="ISO 3166-1 alpha-2; None: not known.")
    visitors: int


class ListenedIn(BaseModel):
    seconds: int = Field(ge=1, le=60, description="Listened since the page last said.")


class ShareLinkOut(BaseModel):
    id: int
    token: str = Field(
        description="What its address ends in. Empty when it can't be read any more (the "
        "app's secret key has changed since it was made); the link can still be revoked."
    )
    kind: str
    item_key: int = Field(
        default=0, description="The album, song or playlist; the library, for a soniverse."
    )
    title: str
    subtitle: str | None
    created_at: dt.datetime
    expires_at: dt.datetime | None
    revoked_at: dt.datetime | None
    plays: int
    by: str = Field(description="Who made it.")
    opens: int = Field(
        default=0, description="Times its page was opened (once per person per half hour)."
    )
    last_opened_at: dt.datetime | None = None
    listened_s: int = Field(default=0, description="Time listened to it, as its page reported.")
    bytes_sent: int = Field(default=0, description="What it has sent, in bytes.")
    visitors: int = Field(default=0, description="Different addresses it was opened from.")
    countries: list[ShareCountry] = Field(
        default_factory=list, description="Where it was opened, by country (most first)."
    )
    soniverse: SoniverseShareOptions | None = Field(
        default=None, description="A soniverse's: what it shows."
    )


class PublicTrack(BaseModel):
    n: int = Field(description="Its place on the link (what plays it).")
    title: str
    artist: str | None
    duration_ms: int | None


class ShareHereOut(BaseModel):
    """What a public link shares, in the library of the person who opens it."""

    library_id: int
    kind: Literal["album", "song", "soniverse"]
    item_key: int = Field(description="The album or track; the library, for a soniverse.")
    album_item_key: int | None = Field(description="A track's album (or the album itself).")


class PublicShareOut(BaseModel):
    """What a public link shares (for its page, without logging in)."""

    kind: str
    title: str
    artist: str | None
    year: int | None
    by: str
    expires_at: dt.datetime | None
    tracks: list[PublicTrack]
    look: MixLook | None = Field(default=None, description="A mix tape's or a CD's.")
    picture: bool = Field(default=False, description="A mix with a picture (at /cover).")
    soniverse: SoniverseShareOptions | None = Field(
        default=None, description="A soniverse's: what it shows (the map itself at /soniverse)."
    )
