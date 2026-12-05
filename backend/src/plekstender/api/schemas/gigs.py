"""Gigs: the ones the user went to, their setlists (setlist.fm) and stats."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field


class GigArtistOut(BaseModel):
    name: str
    server_id: int | None = None
    rating_key: int | None = None


class GigSong(BaseModel):
    name: str = Field(max_length=300)
    cover: str | None = Field(default=None, max_length=300, description="Whose song it is.")
    tape: bool = Field(default=False, description="Played from a recording, not live.")


class GigSetlist(BaseModel):
    artist: str = Field(max_length=300)
    url: str | None = Field(default=None, max_length=2000)
    songs: list[GigSong] = Field(max_length=150)


class GigPlacePick(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class GigPlaceFound(BaseModel):
    name: str
    address: str
    kind: str = Field(description="OpenStreetMap's type for it, e.g. theatre, nightclub.")
    latitude: float
    longitude: float


class GigSameVenueOut(BaseModel):
    gigs: int = Field(description="The person's other gigs at this venue.")


class GigIn(BaseModel):
    date: dt.date
    artists: list[str] = Field(min_length=1, max_length=50)
    name: str | None = Field(default=None, max_length=300)
    venue: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    notes: str | None = Field(default=None, max_length=4000)
    url: str | None = Field(default=None, max_length=2000, pattern=r"^https?://")
    setlists: list[GigSetlist] = Field(default_factory=list, max_length=50)
    place: GigPlacePick | None = Field(
        default=None,
        description="A place picked by hand. Kept until the venue, town or country change.",
    )
    place_others: bool = Field(
        default=False,
        description="Put the person's other gigs at the same venue at the picked place too.",
    )
    rename_others: bool = Field(
        default=False,
        description="Editing: when the venue, town or country changed, change them on the "
        "person's other gigs at the old venue too.",
    )
    find_place: bool = Field(
        default=False, description="Forget a place picked by hand and look it up again."
    )


class GigOut(BaseModel):
    id: int
    date: dt.date
    name: str | None
    venue: str | None
    city: str | None
    country: str | None
    latitude: float | None
    longitude: float | None
    place_precision: Literal["venue", "city", "manual"] | None = Field(
        description="venue: found; city: only the town was found; manual: picked by hand."
    )
    notes: str | None
    artists: list[GigArtistOut]
    setlists: list[GigSetlist] = []
    source: str
    url: str | None


class SetlistLookupIn(BaseModel):
    url: str = Field(max_length=2000, pattern=r"^https?://")


class SetlistLookupOut(BaseModel):
    """A gig as setlist.fm has it, to fill in the form."""

    date: dt.date
    name: str | None
    venue: str | None
    city: str | None
    country: str | None
    artists: list[str]
    url: str
    setlists: list[GigSetlist]


class SetlistSearchItem(BaseModel):
    url: str
    date: dt.date
    artist: str
    venue: str | None
    city: str | None
    country: str | None
    tour: str | None
    songs: int = Field(description="Songs in the setlist (0 when nobody's added them).")


class SetlistSearchOut(BaseModel):
    items: list[SetlistSearchItem]
    total: int
    page: int


class GigYear(BaseModel):
    year: int
    gigs: int


class GigPlace(BaseModel):
    """A place gigs were at (for the country, city and venue filters)."""

    country: str | None
    city: str | None
    venue: str | None
    gigs: int


class GigsOut(BaseModel):
    gigs: list[GigOut]
    years: list[GigYear] = Field(description="Gigs per year (all of them, for the filter).")
    total: int
    places: list[GigPlace] = Field(
        default=[], description="Every country / city / venue combination (all gigs)."
    )
    unplaced: int = Field(
        default=0, description="Gigs not pinned at their venue on the map (all gigs)."
    )


class GigFromLiveIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20, description="The Live gig's rows.")


class GigImportOut(BaseModel):
    added: int
    updated: int = Field(description="Imported before: brought up to date.")
    skipped: int = Field(description="Already there (added another way).")
    problems: list[str] = Field(description="Rows that couldn't be read (the first few).")


class SetlistFmImportIn(BaseModel):
    username: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.\-]+$")


class CoverSongsIn(BaseModel):
    enabled: bool = Field(description="Look library songs up for covers.")
    secondhandsongs: bool = Field(default=True, description="Ask SecondHandSongs.")
    musicbrainz: bool = Field(
        default=True, description="Ask MusicBrainz (songs with a recording MBID)."
    )
    song_versions: bool = Field(
        default=True,
        description="Settle the library's other versions of a cover's song from its page on "
        "SecondHandSongs (one request, only when the library has two or more of them).",
    )
    api_key: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9\-]{20,64}$",
        description="A new SecondHandSongs API key (checked first); None keeps the one saved.",
    )
    remove_key: bool = Field(default=False, description="Forget the saved API key.")


class CoverSongsOut(BaseModel):
    enabled: bool
    secondhandsongs: bool
    musicbrainz: bool
    song_versions: bool
    api_key: bool = Field(description="A SecondHandSongs API key is saved (higher limits).")
    per_hour: int = Field(description="SecondHandSongs requests an hour Plekstender allows.")
    per_day: int = Field(description="And a day.")
    songs: int = Field(description="Different songs in the libraries.")
    checked: int = Field(description="Of those, looked up.")
    covers: int = Field(description="Of those, covers.")
    by_versions: int = Field(
        default=0, description="Of those looked up, settled from a song's other versions."
    )
    requests_left: int = Field(
        description="About how many SecondHandSongs requests looking up the rest takes."
    )
    requests_left_played: int = Field(
        default=0,
        description="Of those, for the songs people have played or rated (those come first).",
    )
    requests_per_artist: float | None = Field(
        default=None,
        description="What an artist has cost so far (their covers' originals included), once"
        " enough are done to tell: what requests_left is based on.",
    )


class SetlistFmKeyIn(BaseModel):
    api_key: str | None = Field(default=None, pattern=r"^[A-Za-z0-9\-]{20,64}$")


class SetlistFmKeyOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None


class GigTopArtist(BaseModel):
    name: str
    gigs: int
    server_id: int | None
    rating_key: int | None


class GigTopVenue(BaseModel):
    name: str
    city: str | None
    gigs: int


class GigStatsOut(BaseModel):
    total: int
    artists: int = Field(description="Different artists seen.")
    venues: int = Field(description="Different venues.")
    first: dt.date | None
    last: dt.date | None
    top_artists: list[GigTopArtist]
    top_venues: list[GigTopVenue]
    years: list[GigYear] = Field(description="Every year from the first gig's to the last's.")
    months: list[int] = Field(description="Gigs in each month, January first.")
