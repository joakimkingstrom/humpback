"""Live: upcoming shows near you by the artists you listen to, and the services' keys."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field


class LiveSettingsIn(BaseModel):
    place_name: str = Field(min_length=1, max_length=200)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_km: int = Field(default=100, ge=5, le=1000)
    top_percent: int = Field(default=10, ge=1, le=100)
    period_months: int | None = Field(
        default=None,
        ge=1,
        le=600,
        description="Rank by the past N months' listens (None: all time).",
    )


class LiveSettingsOut(BaseModel):
    place_name: str | None
    latitude: float | None
    longitude: float | None
    radius_km: int
    top_percent: int
    period_months: int | None
    listened_artists: int = Field(description="Artists the user has played (what % is of).")
    followed_artists: int = Field(description="Artists looked up with the current %.")
    refresh_status: Literal["queued", "running", "done", "failed"] | None
    refresh_error: str | None
    refreshed_at: dt.datetime | None
    refresh_available_at: dt.datetime | None = Field(
        description="When a refresh can be asked for again (None: now)."
    )
    source_ready: bool = Field(description="A source has a key, or the user has calendar links.")
    sources: list[Literal["jambase", "ticketmaster", "datathistle"]] = Field(
        description="Sources with a key."
    )
    datathistle_at: dt.datetime | None = Field(description="Data Thistle last looked up.")
    datathistle_error: str | None


class PlaceOut(BaseModel):
    name: str
    latitude: float
    longitude: float
    country: str | None


class LiveArtistOut(BaseModel):
    name: str
    headliner: bool
    library_id: int | None = None
    item_key: int | None = None


class LiveTicketOut(BaseModel):
    source: str
    url: str
    seller: str | None
    is_ticket: bool = Field(description="A ticket link (else the show's page).")


class LiveShowOut(BaseModel):
    id: int = Field(description="The first source's row.")
    ids: list[int] = Field(description="Every source's row for this show (to star them).")
    source: str
    sources: list[str]
    starred: bool
    got_ticket: bool = Field(description="The user has a ticket (starred shows).")
    first_seen_at: dt.datetime | None = Field(
        default=None, description="When Humpback first found it (any source)."
    )
    is_new: bool = Field(default=False, description="First found in the past week.")
    hidden: bool = Field(default=False, description="The user hid it (Hide this gig).")
    tickets: list[LiveTicketOut] = Field(description="Ticket links, the first source's first.")
    name: str
    festival: bool
    start_date: dt.date
    start_time: str | None
    end_date: dt.date | None
    status: str
    venue: str | None
    city: str | None
    region: str | None
    country: str | None
    distance_km: float | None
    ticket_url: str | None
    seller: str | None
    page_url: str | None
    price_min: float | None = Field(default=None, description="Cheapest ticket (0: free).")
    price_max: float | None = None
    currency: str | None = None
    artists: list[LiveArtistOut] = Field(description="The user's artists on the bill.")
    performers: list[LiveArtistOut] = Field(description="Everyone on the bill.")
    playlist_id: int | None = Field(
        default=None, description="Its before-the-gig playlist, when there is one."
    )
    own: bool = Field(default=False, description="Added by the user: theirs to change.")
    can_share: bool = Field(
        default=False,
        description="It can be shared with other servers (all but another server's gigs).",
    )
    shared: bool = Field(default=False, description="It goes out to other servers.")
    shared_choice: bool | None = Field(
        default=None, description="The user's choice for this gig (None: as its source)."
    )
    latitude: float | None = None
    longitude: float | None = None


class OwnGigActIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    mbid: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )


class OwnGigIn(BaseModel):
    """A gig the user adds themselves. The first act is the headliner."""

    acts: list[OwnGigActIn] = Field(min_length=1, max_length=30)
    start_date: dt.date
    start_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end_date: dt.date | None = None
    name: str | None = Field(default=None, max_length=300)
    festival: bool = False
    venue: str | None = Field(default=None, max_length=200)
    city: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    url: str | None = Field(default=None, max_length=500, pattern=r"^https?://\S+$")
    shared: bool | None = Field(
        default=None, description="Share this gig, don't, or (None) as the user's own gigs go."
    )


class LiveSharedIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20)
    shared: bool | None = Field(description="Share it, don't, or (None) as its source goes.")


class GigSourceOut(BaseModel):
    source: str
    may_share: bool = Field(description="Its gigs can be shared with other servers.")
    why: str = Field(description="What the source is, and what its terms say of sharing.")
    caution: bool = Field(description="Sharing it goes against the source's terms.")
    shared: bool = Field(description="The user shares this source's gigs.")
    gigs: int = Field(description="The user's upcoming gigs from it.")


class GigSharingOut(BaseModel):
    """What the user shares of their gigs with other servers, source by source."""

    server_on: bool = Field(description="This server gives shared gigs out (the admin's).")
    network_on: bool = Field(description="This server takes part in the open network.")
    friends_on: bool = Field(
        default=False,
        description="Gigs go to a paired server, or come from one (humpback.federation."
        "friends_gigs).",
    )
    from_network: bool = Field(description="The user is shown gigs other servers shared.")
    sources: list[GigSourceOut]


class GigSharingIn(BaseModel):
    sources: list[str] = Field(max_length=10)
    from_network: bool = True


class LiveArtistCount(BaseModel):
    name: str
    shows: int


class LiveVenueCount(BaseModel):
    name: str
    city: str | None
    shows: int


class LiveShowsOut(BaseModel):
    shows: list[LiveShowOut]
    artists: list[LiveArtistCount] = Field(description="Artists with shows, for the filter.")
    venues: list[LiveVenueCount] = Field(description="Venues with shows, for the filter.")
    hidden: list[LiveShowOut] = Field(
        default_factory=list, description="The ones the user hid (in the dates asked for)."
    )


class JamBaseKeyIn(BaseModel):
    api_key: str | None = Field(default=None, pattern=r"^jbd_[A-Za-z0-9_\-]{8,200}$")


class JamBaseKeyOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None
    month: str
    calls: int = Field(description="Requests Humpback sent this month.")
    cap: int = Field(description="Humpback stops at this many requests a month.")
    quota: dict[str, Any] | None = Field(description="JamBase's own count, when last checked.")
    quota_checked_at: dt.datetime | None


class LiveStarIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20)
    starred: bool


class LiveHiddenIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20)
    hidden: bool


class LiveTicketIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20)
    got_ticket: bool


class LiveCalendarOut(BaseModel):
    exists: bool = Field(description="The user has a calendar address.")
    created_at: dt.datetime | None = Field(description="When it was made (unknown for older ones).")
    url: str | None = Field(
        default=None,
        description="The private address (iCal): only in the answer that makes it (not stored).",
    )


class TicketmasterKeyIn(BaseModel):
    api_key: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{16,64}$")


class TicketmasterKeyOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None
    day: str
    calls: int = Field(description="Requests Humpback sent today (UTC).")
    cap: int = Field(description="Humpback stops at this many requests a day.")


class LiveListenedOut(BaseModel):
    listened_artists: int = Field(description="Artists played in the period (all time: None).")


class LiveFeedIn(BaseModel):
    url: str = Field(min_length=10, max_length=2000)


class LiveFeedOut(BaseModel):
    id: int
    host: str = Field(description="The site (the address itself may be private).")
    name: str | None
    fetched_at: dt.datetime | None
    error: str | None
    show_count: int | None


class DataThistleTokensIn(BaseModel):
    access_token: str = Field(pattern=r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
    refresh_token: str = Field(pattern=r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")


class DataThistleOut(BaseModel):
    configured: bool
    access_expires: dt.datetime | None
    refresh_expires: dt.datetime | None
    renewed_at: dt.datetime | None = Field(description="When Humpback last renewed them.")
    error: str | None = Field(description="Why renewing failed, the last time.")
    day: str
    calls: int = Field(description="Requests Humpback sent today (UTC).")
    cap: int
    limit: int | None = Field(description="Data Thistle's monthly limit, as it last said.")
    remaining: int | None
    resets_at: dt.datetime | None


class GigShowPlaylistOut(BaseModel):
    playlist_id: int | None = Field(description="None: none of the setlists' songs were found.")
    songs: int
    missing: int = Field(description="Setlist songs not in the library.")
