"""My library: a person's own part of the server's library (humpback.my_library)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from humpback.genres import Genre
from humpback.my_library import MOST_DEGREES, Rule


class MyLibraryOut(BaseModel):
    made: bool = Field(description="There is one.")
    on: bool = Field(description="It's what you see.")
    rule: Rule = Field(description="What's in it. The starting rule while there's none.")
    radio_degrees: int | None = Field(
        description="How many degrees outside it radios and DJs go. None: they keep to it."
    )
    artists: int = Field(description="How many artists are in it.")
    tracks: int = Field(description="How many tracks they have.")


class MyLibraryIn(BaseModel):
    rule: Rule
    radio_degrees: int | None = Field(default=None, ge=0, le=MOST_DEGREES)
    on: bool | None = Field(
        default=None,
        description="Whether it's what you see from now on. None: yes when it's new, else as "
        "it was.",
    )


class MyLibraryOnIn(BaseModel):
    on: bool = Field(description="False: this server's library, with nobody else's.")


class MyLibraryRadiosIn(BaseModel):
    radio_degrees: int | None = Field(ge=0, le=MOST_DEGREES)


class MyLibraryChoiceIn(BaseModel):
    choice: Literal["added", "left_out", "left_out_alike", "none"] = Field(
        description='"added": always in; "left_out": only them; "left_out_alike": with those '
        'who sound a lot like them; "none": as the rest of the rule says.'
    )


class MyLibraryArtistOut(BaseModel):
    """One of the server's own artists, to choose from."""

    key: int
    name: str
    thumb: str | None
    tracks: int
    genres: list[Genre] = Field(
        description="The broad genres they're in, the main one first. None: not analysed yet."
    )
    style: str | None = Field(description="Their likeliest style.")
    popularity: int | None
    alike: int = Field(
        description='How many sound a lot like them: left out with them by "left_out_alike".'
    )


class MyLibraryPlaceOut(BaseModel):
    """Where a rule puts an artist."""

    key: int
    degree: int | None = Field(
        description="How many degrees away they are: in the library when that's no more than "
        "the rule's. None: out, however far it goes."
    )
    why: Literal["everything", "chosen", "genre", "added", "near", "left_out", "alike", "far"] = (
        Field(
            description='In: "everything" but those left out, "chosen", all of a "genre", '
            '"added" by hand, "near" those chosen. Out: "left_out" by hand, "alike" (they '
            'sound a lot like `like`, who is), "far" from those chosen.'
        )
    )
    like: int | None = Field(default=None, description='With "alike": the artist left out.')


class MyLibraryDegreeOut(BaseModel):
    """What the library would be at a degree."""

    degree: int
    artists: int
    tracks: int


class MyLibraryPreviewOut(BaseModel):
    artists: list[MyLibraryPlaceOut] = Field(description="All the server's own artists.")
    degrees: list[MyLibraryDegreeOut] = Field(description="How much each degree gives, 0 to 6.")


class MyLibraryExamplesIn(BaseModel):
    rule: Rule
    avoid: list[int] = Field(
        default_factory=list, max_length=500, description="Tracks already shown."
    )
    count: int = Field(default=8, ge=1, le=20)


class MyLibraryExampleOut(BaseModel):
    """A track to listen to a little of: from its stream, starting at `start_ms`."""

    item_key: int
    title: str
    artist_key: int
    artist: str
    album: str | None
    thumb: str | None
    style: str | None
    duration_ms: int | None
    start_ms: int = Field(description="Its most energetic stretch (about 20 seconds).")
