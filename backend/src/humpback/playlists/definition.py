"""What a smart playlist contains (stored as JSON on the playlist)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator


class Instrument(BaseModel):
    """An instrument a track must have (by our own analysis: where it hears the instrument,
    stretch by stretch; see humpback.sonic_instruments)."""

    name: Annotated[str, StringConstraints(min_length=1, max_length=40)] = Field(
        description="One of the instruments the analysis listens for."
    )
    much: int = Field(
        default=1,
        ge=0,
        le=4,
        description="How much of the track it must be heard in: 0 a touch (a tenth of it) "
        "... 4 all through.",
    )


class Rules(BaseModel):
    """Which of the chosen artists' songs make it in."""

    op: Literal["AND", "OR"] = Field(default="AND", description="How the two rules combine.")
    min_rating: int | None = Field(
        default=None, ge=1, le=10, description="Your rating, 0-10 (half stars = 1)."
    )
    include_unrated: bool = Field(default=True, description="Unrated songs pass the rating rule.")
    top_percent: int | None = Field(
        default=None, ge=1, le=100, description="Only each artist's most popular N% of songs."
    )
    tags: list[int] = Field(
        default_factory=list,
        max_length=50,
        description="Only songs whose album or artist has one of these genres, styles or "
        "moods (always applies, whatever `op` says).",
    )
    covers: Literal["any", "only", "none"] = Field(
        default="any",
        description="Only covers, or no covers (Cover songs must be on; always applies).",
    )
    lyrics: Literal["any", "with", "synced", "word"] = Field(
        default="any",
        description="Only songs whose files have lyrics: any, synced (word-synced too), or "
        "word-synced (always applies).",
    )
    instrument: Instrument | None = Field(
        default=None,
        description="Only songs the analysis hears this instrument in (always applies; a "
        "song not analysed yet is left out).",
    )
    not_folders: list[int] = Field(
        default_factory=list,
        max_length=50,
        description="Leaves out the songs whose files are all in these music folders (by "
        "id; always applies).",
    )


class NewAlbums(BaseModel):
    """The best songs of albums added to the library lately ("Fresh picks")."""

    days: int = Field(default=30, ge=1, le=365, description="Albums added in the last N days.")
    per_album: int = Field(default=3, ge=1, le=20, description="Each album's N most popular songs.")


Dial = Annotated[int, Field(ge=-2, le=2)]


class Dials(BaseModel):
    """How a shuffled pick leans, like a DJ: each from -2 to 2 (0 = no lean). They change how
    likely each song is to be picked, so the far ends still mix in a few others, except the
    far ends of energy and of heavy, which leave out songs clearly the other way."""

    popularity: Dial = Field(default=0, description="-2 deep cuts ... 2 the hits.")
    crowd: Dial = Field(
        default=0,
        description="How big a crowd the artist would draw: -2 buskers ... 2 arena rockers (by "
        "their most popular song, against the library's other artists).",
    )
    rating: Dial = Field(default=0, description="-2 your lower-rated ... 2 your favourites.")
    energy: Dial = Field(
        default=0,
        description="-2 very calm ... 2 fast and loud (by the song's place among the library's, "
        "from our own analysis of its sound once that has been taught; until then, and for "
        "songs not analysed yet, from the moods, styles and genres of the song, its album and "
        "its artist).",
    )
    heavy: Dial = Field(
        default=0,
        description="-2 very soft ... 2 very heavy (by the song's place among the library's, "
        "from our own analysis of its sound; songs without one sit in the middle, so it does "
        "nothing until the analysis has been taught).",
    )

    def any(self) -> bool:
        return bool(self.popularity or self.crowd or self.rating or self.energy or self.heavy)


class Sound(BaseModel):
    """A sound of your own: also the tracks that sound like the chosen artists' (by our own
    analysis; nothing until the library has been analysed)."""

    astray: int = Field(
        default=1,
        ge=0,
        le=4,
        description="How far from the chosen artists' sound it may go: 0 right among their "
        "tracks ... 4 a long way out.",
    )
    not_artists: list[int] = Field(
        default_factory=list,
        max_length=50,
        description="Artists it mustn't sound like: tracks nearer to theirs than to the "
        "chosen artists' are left out.",
    )


TitleWord = Annotated[str, StringConstraints(min_length=2, max_length=40, pattern=r"^[^\s%_\\]+$")]


class Definition(BaseModel):
    artists: list[int] = Field(default_factory=list, max_length=500)
    tracks: list[int] = Field(
        default_factory=list, max_length=2000, description="Always included, rules or not."
    )
    forgotten: bool = Field(
        default=False,
        description="Also your forgotten favourites: songs rated 4½ stars or more that you "
        "haven't played for a year (picked again at each refresh; the rules still apply).",
    )
    long_unheard: bool = Field(
        default=False,
        description="Also the songs you last heard ten years ago or more (your history, "
        "scrobbles included; picked again at each refresh, and the rules still apply).",
    )
    new_albums: NewAlbums | None = Field(
        default=None,
        description="Also the best songs of albums added lately (picked again at each "
        "refresh; the rules still apply).",
    )
    title_words: list[TitleWord] = Field(
        default_factory=list,
        max_length=10,
        description="Also every song with one of these words in its title (whole words, any "
        "case, bracketed parts left out, as the word cloud counts them; found again at each "
        "refresh, and the rules still apply).",
    )
    all_covers: bool = Field(
        default=False,
        description="Also every cover song in the library (found by Cover songs, again at each "
        "refresh; the rules still apply).",
    )
    sound: Sound | None = Field(
        default=None,
        description="Also every track that sounds like the chosen artists' (`artists`; found "
        "again at each refresh, and the rules still apply).",
    )
    whole_library: bool = Field(
        default=False,
        description="Every track in the library, like a library radio (best with the dials "
        "and a size; the rules still apply).",
    )
    dials: Dials = Field(
        default_factory=Dials, description="How a shuffled pick leans (not the other orders)."
    )
    own_dials: dict[str, Dial] = Field(
        default_factory=dict,
        max_length=8,
        description="The same for the server's own dials (made on the Sonic page), by their "
        "slugs: -2 very much the first end ... 2 very much the second. Like heavy: by the "
        "song's place among the library's, songs without one in the middle, and at the far "
        "ends songs clearly the other way are left out. A dial that's gone does nothing.",
    )

    def leans(self) -> bool:
        """Whether any dial is turned (the four, or one of the server's own)."""
        return self.dials.any() or any(self.own_dials.values())

    rules: Rules = Field(default_factory=Rules)
    limit: int | None = Field(default=500, ge=1, le=5000)
    # random | most popular first | as listed in `tracks` (gig playlists: setlist order; the
    # builder calls it "Default").
    order: Literal["random", "popular", "listed"] = "random"

    @model_validator(mode="after")
    def _something(self) -> Definition:
        if not (
            self.artists
            or self.tracks
            or self.forgotten
            or self.long_unheard
            or self.new_albums
            or self.title_words
            or self.all_covers
            or self.whole_library
        ):
            raise ValueError(
                "choose at least one artist or track, a word, your forgotten favourites, new "
                "albums, every cover, or the whole library"
            )
        if self.sound and not self.artists:
            raise ValueError("choose the artists it should sound like")
        return self
