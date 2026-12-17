"""The library's numbers: growth, decades, file types, release years, words, countries,
colours."""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, Field


class GrowthPoint(BaseModel):
    month: str = Field(description='"2019-03"')
    artists: int
    albums: int
    tracks: int


class DecadeCount(BaseModel):
    decade: int = Field(description="The decade's first year (or the year, or the month 0-12).")
    albums: int


class FileTypeCount(BaseModel):
    format: str = Field(description='The file extension, lower case ("flac"); "" when unknown.')
    tracks: int
    bytes: int = Field(description="The files' size, of those whose size is known.")
    sized: int = Field(description="Tracks whose file size is known.")


class LyricsStatsOut(BaseModel):
    """How many of the library's tracks have which kind of lyrics in their files: the best any
    of a track's files has, as the lyrics icons show."""

    word: int = Field(description="Synced word by word.")
    synced: int = Field(description="Synced line by line.")
    plain: int
    instrumental: int
    none: int
    unknown: int = Field(
        description="Not known: their files not read for lyrics yet, or none here (a friend's)."
    )
    found: int = Field(
        description="Of those with none in their files: found on LRCLIB, not written to them yet."
    )


class LibraryStatsOut(BaseModel):
    artists: int
    albums: int
    tracks: int
    growth: list[GrowthPoint] = Field(
        description="Running totals at the end of each month, by when items were added."
    )
    decades: list[DecadeCount]
    undated_albums: int


class ReleasedAlbum(BaseModel):
    item_key: int
    title: str
    thumb: str | None
    released: dt.date | None
    artist_title: str | None
    plays: int


class ReleasedOut(BaseModel):
    buckets: list[DecadeCount] = Field(
        description="A decade's years, or a year's months (0: only the year is known)."
    )
    albums: list[ReleasedAlbum] = Field(description="The year's albums (when a year is asked).")


class WordCount(BaseModel):
    word: str
    count: int


class CountryArtists(BaseModel):
    country_code: str
    artists: int


class ArtistCountriesOut(BaseModel):
    countries: list[CountryArtists]
    unknown: int = Field(description="Artists without a known country.")
    pending: int = Field(description="Of those, waiting for a MusicBrainz lookup.")


class ColourFamily(BaseModel):
    name: str = Field(description="red, orange, … pink, white, grey or black")
    albums: int
    hex: str = Field(description="A typical cover colour in the family (the middle one).")


class ColoursOut(BaseModel):
    families: list[ColourFamily]
    strip: list[str] = Field(description="Up to 360 cover colours, in spectrum order.")
    albums: int = Field(description="Albums whose cover colour is known.")
    waiting: int = Field(description="Covers not looked at yet (the worker does them).")


class AlbumColourOut(BaseModel):
    item_key: int
    title: str
    thumb: str | None
    artist_title: str | None
    hex: str
