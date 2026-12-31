"""Browsing the library: artists (their neighbours and band members), albums, tracks, tags,
search, versions and tracklists, recently added."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field

from humpback.artist_flags import ArtistFlag


class TagOut(BaseModel):
    id: int
    kind: str
    name: str
    count: int | None = None


class ArtistSummary(BaseModel):
    item_key: int
    title: str
    thumb: str | None
    popularity: int | None
    popularity_score: float | None = Field(
        default=None,
        description="How popular it is among the library's, 0 to 100 (a rank, by every source that "
        "counts who listens). None: nobody's counted.",
    )
    user_rating: float | None
    plays: int
    album_count: int
    country_code: str | None = Field(
        default=None, description="Where they're from (ISO code), when sorted by country."
    )
    genre: str | None = Field(
        default=None,
        description="Their main genre, in Library → Artists: of their own genres, the one most "
        "of their albums have too; with none of their own, the one most of their albums have.",
    )


class CoverStatArtist(BaseModel):
    name: str
    item_key: int | None = Field(description="Their page, when they're in the library.")
    thumb: str | None
    songs: int = Field(
        description="Covers: how many songs of theirs are covers / of theirs covered."
    )
    artists: int = Field(
        description="For the most covered: how many different artists covered them (else 0)."
    )


class CoverStatSong(BaseModel):
    title: str
    artist: str | None = Field(description="Whose song it is.")
    artist_item_key: int | None
    versions: int = Field(description="Covers of it in the library.")
    artists: int = Field(description="By how many different artists.")


class CoverStatsOut(BaseModel):
    songs: int = Field(description="Different songs in the library.")
    checked: int = Field(description="Of those, looked up (Cover songs).")
    covers: int = Field(description="Of those, covers.")
    most_covers: list[CoverStatArtist] = Field(description="Artists with the most covers.")
    most_covered: list[CoverStatArtist] = Field(description="Artists covered most by others.")
    most_versions: list[CoverStatSong] = Field(description="Songs with the most covers.")


class SeenLiveArtist(BaseModel):
    item_key: int
    title: str
    thumb: str | None
    tracks: int = Field(description="Songs by them in the library.")
    seen: int = Field(description="Of those, songs played at gigs the person went to.")


class SeenLiveOut(BaseModel):
    tracks: int = Field(description="Songs in the library.")
    seen: int = Field(description="Songs in the library played at gigs the person went to.")
    setlists: int = Field(description="Gigs with a setlist (what this is worked out from).")
    gigs: int = Field(description="Gigs the person went to.")
    artists_total: int = Field(description="Artists in the library.")
    artists_seen: int = Field(description="Of those, artists on the bill of a gig they went to.")
    artists: list[SeenLiveArtist] = Field(
        description="The highest share of their songs seen live (artists with at least "
        "a few songs in the library)."
    )


class ArtistPage(BaseModel):
    items: list[ArtistSummary]
    total: int
    offset: int
    limit: int


class AlbumLyricsOut(BaseModel):
    songs: int = Field(description="Songs on the album.")
    with_lyrics: int = Field(
        description="Of those, songs whose files have lyrics (or are marked instrumental)."
    )


LyricsKind = Literal["word", "synced", "plain", "instrumental", "none"]


class AlbumArtistOut(BaseModel):
    item_key: int
    title: str


class AlbumSummary(BaseModel):
    item_key: int
    title: str
    year: int | None
    thumb: str | None
    popularity: int | None
    critic_rating: float | None
    track_count: int | None
    user_rating: float | None
    plays: int
    play_rank: float | None = Field(
        default=None,
        description="Where it stands among the albums played: 0 the least, 1 the most. None"
        " when it has no plays.",
    )
    release_type: str = Field(
        default="Album",
        description="Album, EP, Single, Compilation, Live, Soundtrack… (from the library's tags).",
    )
    video: str | None = Field(
        default=None,
        description="Its video cover (cover.mp4 in its folder), to play: an API path.",
    )
    artists: list[AlbumArtistOut] = Field(
        default_factory=list,
        description="A split release: everyone it's by, its first artist first. Empty for any "
        "other album (which has its artist).",
    )
    lyrics: AlbumLyricsOut | None = Field(
        default=None,
        description="How many of its songs have lyrics in their files; None: the lyrics icons "
        "preference is off, or none of its files have been read.",
    )


class TagAlbum(AlbumSummary):
    artist_item_key: int | None
    artist_title: str | None


class AppearsOnSong(BaseModel):
    item_key: int
    title: str
    guest: bool = Field(
        default=False,
        description="They're a guest on somebody else's song, so it's in `featured` too.",
    )


class AppearsOnAlbum(TagAlbum):
    """An album by someone else that the artist is on."""

    songs: list[AppearsOnSong] = Field(description="The artist's songs on it, in album order.")


class AppearsOnOut(BaseModel):
    albums: list[AppearsOnAlbum] = Field(description="Newest first.")
    featured: list[TrackOut] = Field(
        default_factory=list,
        description="Others' songs they're a guest on, each song once, the most popular first.",
    )


class AlbumIndexEntry(BaseModel):
    label: str = Field(description='A letter ("A"…"Z", "#"), or a decade ("1990s", "?").')
    position: int = Field(description="Where the first album under it is in the list.")
    count: int = Field(description="Albums under it.")
    parts: list[AlbumIndexEntry] = Field(
        default_factory=list,
        description="A letter with many albums: at most ten narrower jumps under it that exist "
        '("LA", "LE"…, or "LAB", "LAC"… where one holds most of it), in order.',
    )


class AlbumListPage(BaseModel):
    items: list[TagAlbum] = Field(description="Albums with their artist.")
    total: int
    offset: int
    limit: int
    types: dict[str, int] = Field(
        description="Albums of each release type (Album, EP, Compilation, Live…) among those "
        "the other filters leave, for the type filter."
    )


class TagDetail(BaseModel):
    """A genre's, style's or mood's page."""

    id: int
    kind: str
    name: str
    artist_count: int
    album_count: int
    artists: list[ArtistSummary] = Field(description="Tagged themselves or on an album.")
    albums: list[TagAlbum]
    related: list[TagOut] = Field(description="Tags often on the same artists and albums.")


class CoverOf(BaseModel):
    artist: str | None
    title: str | None
    url: str | None = Field(description="The original on the source.")
    cover_url: str | None = Field(description="This recording on the source.")
    source: str = Field(description="secondhandsongs | musicbrainz")
    artist_item_key: int | None = Field(
        default=None, description="The original artist, when they're in the library."
    )
    original_item_key: int | None = Field(
        default=None,
        description="The original song in the library (its oldest release), when it's there.",
    )
    original_album_item_key: int | None = Field(default=None, description="Its album.")
    original_versions: int = Field(
        default=0, description="Releases of the original song in the library."
    )


class CreditPart(BaseModel):
    """A piece of the text that says who a track is by."""

    text: str
    item_key: int | None = Field(
        description="The artist whose name it is, in the library; None: plain text."
    )


class TrackOut(BaseModel):
    item_key: int
    title: str
    original_title: str | None
    disc: int | None
    number: int | None
    duration_ms: int | None
    popularity: int | None
    popularity_place: float | None = Field(
        default=None,
        description="How popular it is among its artist's tracks, 0 to 100 (their biggest), "
        "however well known they are. None: nobody's counted, or it's under 90 seconds.",
    )
    listenbrainz_listeners: int | None = Field(
        default=None, description="How many listen to it on ListenBrainz."
    )
    user_rating: float | None
    plays: int
    album_item_key: int | None
    album_title: str | None
    album_thumb: str | None
    artist_item_key: int | None = Field(
        default=None, description="The album's artist, for the track's menu."
    )
    artist_parts: list[CreditPart] = Field(
        default_factory=list,
        description="Its own artist (original_title) in pieces, each artist in the library "
        "with their key. Empty: it has none of its own.",
    )
    listens: int = Field(default=0, description="Your listens of this song (all sources).")
    seen_live: int = Field(default=0, description="Gigs you've been to where it was played.")
    cover_of: CoverOf | None = Field(
        default=None, description="Whose song it is, when it's a cover (SecondHandSongs)."
    )
    lyrics: LyricsKind | None = Field(
        default=None,
        description="The best lyrics its files have (word-synced, synced, plain, instrumental "
        "or none); None: the lyrics icons preference is off, or its files haven't been read.",
    )


class TrackCover(BaseModel):
    artist: str | None
    title: str | None


class TrackRow(BaseModel):
    """A row on Play's Tracks page: everything its columns can show."""

    item_key: int
    title: str
    artist: str | None = Field(description="The track's own artist, else its album's.")
    artist_parts: list[CreditPart] = Field(
        default_factory=list,
        description="`artist` in pieces, each artist in the library with their key.",
    )
    album_artist: str | None = Field(default=None, description="The album's artist.")
    artist_item_key: int | None = Field(description="The album's artist.")
    album_title: str | None
    album_item_key: int | None
    album_thumb: str | None
    year: int | None = Field(description="Its album's year.")
    disc: int | None
    number: int | None
    duration_ms: int | None
    plays: int
    recent_plays: int = Field(
        default=0, description="Listens in the last 30 days (your history, Plex plays and imports)."
    )
    last_played: dt.datetime | None = Field(description="By the play count, or in your listens.")
    user_rating: float | None = Field(description="0-10.")
    added_at: dt.datetime | None
    popularity: int | None = Field(
        description="Popularity: a count of listeners (Last.fm's, where it came over from Plex)."
    )
    popularity_score: float | None = Field(
        default=None,
        description="How popular it is among the library's, 0 to 100 (a rank, by every source that "
        "counts who listens). None: nobody's counted.",
    )
    listenbrainz_listeners: int | None = Field(
        default=None, description="How many listen to it on ListenBrainz."
    )
    genres: list[str] = Field(description="Its album's genres, else its artist's (at most 3).")
    format: str | None = Field(description="Its file's type (flac, mp3...), from its name.")
    size: int | None = Field(description="Its file's size in bytes.")
    lyrics: LyricsKind | None = Field(
        description="The best lyrics its files have; None: its files haven't been read."
    )
    versions: int = Field(
        default=1,
        description="Listed once per song: how many versions it has (live, demo, remastered "
        "...), this one among them; 1 when there's only it, or every version is listed.",
    )
    cover_of: TrackCover | None = Field(
        default=None,
        description="A cover: whose song it is, as SecondHandSongs or MusicBrainz say (looked "
        "up when an admin turned cover songs on); None: not known as one.",
    )
    key: str | None = Field(
        default=None, description='Its key ("C major"), when the analysis is sure of it.'
    )
    tempo: int | None = Field(
        default=None, description="Its tempo in beats a minute, when the analysis is sure of it."
    )
    sounds_like: list[str] = Field(
        default_factory=list,
        description="The styles it sounds like, likeliest first (at most 3; their own names: "
        '"Doom Metal"), from the analysis.',
    )
    country: str | None = Field(
        default=None,
        description='Where its artist is from (an ISO code: "SE"): the library\'s country tag, '
        "else MusicBrainz's.",
    )
    flag: ArtistFlag | None = Field(
        default=None,
        description="Its artist's own flag, shown in place of their country's; None: they have "
        "none.",
    )


class TrackValue(BaseModel):
    """One of the values in a column of the Tracks page, for its filter."""

    value: str = Field(description="As `cf` takes it; empty: a row without one.")
    label: str


class TrackGroup(BaseModel):
    """A group of the Tracks list: an artist or a year, and how many of the tracks are in it."""

    key: int | None = Field(
        description="The artist's key, or the year; None: the tracks without one."
    )
    name: str = Field(description="The artist's name, or the year (empty for none).")
    thumb: str | None = Field(default=None, description="The artist's picture.")
    count: int


class TrackGroups(BaseModel):
    groups: list[TrackGroup]
    total: int = Field(description="How many tracks they are, all of them.")


class TrackValues(BaseModel):
    values: list[TrackValue]
    more: bool = Field(description="There are more than these: search for the rest.")


class TrackListPage(BaseModel):
    items: list[TrackRow]
    total: int
    every: int = Field(
        default=0,
        description="How many tracks those listed are, every version of each song counted (the "
        "same as `total` when each version is listed).",
    )
    offset: int
    limit: int
    formats: list[str] = Field(
        default_factory=list,
        description="The file types in the library, for the filter (on the first page only).",
    )


TrackSort = Literal[
    "title",
    "artist",
    "album_artist",
    "album",
    "year",
    "length",
    "plays",
    "last_played",
    "rating",
    "added",
    "popularity",
    "format",
    "size",
    "recent",
    "key",
    "tempo",
    "sounds",
]


class TracksIn(BaseModel):
    """The Tracks page's list, as GET /library/tracks takes it: its search, filters and sort."""

    q: str | None = Field(default=None, max_length=200)
    tag: list[int] = Field(default_factory=list, max_length=10)
    year_from: int | None = Field(default=None, ge=0, le=3000)
    year_to: int | None = Field(default=None, ge=0, le=3000)
    rating: int | None = Field(default=None, ge=0, le=5)
    played: Literal["yes", "no"] | None = None
    added_days: int | None = Field(default=None, ge=1, le=36500)
    format: str | None = Field(default=None, pattern=r"^[a-z0-9]{1,10}$")
    lyrics: Literal["yes", "synced", "word", "no"] | None = None
    covers: Literal["only", "none", "originals"] | None = None
    cf: list[str] = Field(default_factory=list, max_length=200)
    stars: list[int] = Field(default_factory=list, max_length=6)
    not_played_days: int | None = Field(default=None, ge=1, le=36500)
    artist_key: int | None = None
    versions: Literal["one", "all"] = "one"
    sort: TrackSort = "artist"
    desc: bool = False
    then: list[str] = Field(default_factory=list, max_length=2)


class SongVersion(BaseModel):
    item_key: int
    title: str
    album_item_key: int | None
    album_title: str | None
    album_thumb: str | None
    year: int | None
    release_type: str | None = Field(description="Album, Live, Compilation… (its album's).")
    duration_ms: int | None
    user_rating: float | None
    plays: int
    current: bool = Field(description="The song the dialog was opened from.")


class SameTitleSong(BaseModel):
    """A song in the library with the title a cover is of, by another artist (its oldest
    release)."""

    item_key: int
    title: str
    artist: str | None
    artist_item_key: int | None
    album_item_key: int | None
    album_title: str | None
    album_thumb: str | None
    year: int | None
    original: bool = Field(description="Chosen as the cover's original.")


class CoverOriginalsOut(BaseModel):
    title: str = Field(description="The song the cover is of (or, not one yet, the track's).")
    songs: list[SameTitleSong] = Field(description="Oldest first.")
    can_choose: bool = Field(description="The user may choose the original (admins).")
    status: Literal["cover", "original", "unknown"] = Field(
        default="cover",
        description="A cover, not one (the artist's own song), or not known (not looked up, or "
        "the sources don't know it).",
    )
    by_hand: bool = Field(default=False, description="An admin said so (Cover songs leave it).")


class CoverOriginalIn(BaseModel):
    item_key: int | None = Field(
        description="The library song that's the original; None: none of them (no artist)."
    )
    cover: bool = Field(
        default=True,
        description="False: it isn't a cover (the artist's own song), whatever the sources say.",
    )


class SongVersionsOut(BaseModel):
    title: str
    artist: str | None
    versions: list[SongVersion] = Field(description="Oldest release first.")


class SearchHit(BaseModel):
    item_key: int
    title: str
    thumb: str | None
    subtitle: str | None = Field(description="Albums and songs: the artist (songs: · album).")
    album_item_key: int | None = Field(default=None, description="Songs: their album.")
    artist_item_key: int | None = Field(
        default=None, description="Whose it is: what My library adds or leaves out."
    )
    in_my_library: bool | None = Field(
        default=None,
        description="While My library is what you see: whether it's in it. None: it isn't.",
    )


class LibrarySearchOut(BaseModel):
    artists: list[SearchHit]
    albums: list[SearchHit]
    songs: list[SearchHit]


class SimilarArtistOut(BaseModel):
    name: str
    item_key: int | None  # set when the artist is in your library


class SonicOwnDialNameOut(BaseModel):
    """One of the server's own dials that's in use: what a rule knows it by, and its ends."""

    slug: str
    low: str
    high: str
    preset: bool = Field(False, description="One every library has, not one the owner made.")


class DialWordsOut(BaseModel):
    """The words at a dial's two ends, as the owner gave them (none: the dial's own)."""

    low: str | None = None
    high: str | None = None


class DialWordsIn(BaseModel):
    """Words for a dial's two ends: empty or none puts back the dial's own."""

    low: str | None = Field(None, max_length=40)
    high: str | None = Field(None, max_length=40)


class SonicStatusOut(BaseModel):
    """How much of the library Humpback's own sonic analysis (humpback-sonic) covers."""

    # The worker has found a results file and read it for this server.
    available: bool
    # ...and some of the library's tracks are in it: what the DJs and the sound dials go by.
    # Without it they're left out (humpback.player.no_sound).
    analysed: bool = False
    imported_at: dt.datetime | None = None
    tracks: int = 0  # the library's tracks
    matched: int = 0  # ...of which analysed
    in_file: int = 0  # tracks in the results file, whoever's they are
    unreadable: int = 0  # files the analyser couldn't read
    # Why nothing could be read: no-folder (the music folder isn't set up), unreadable,
    # newer-format (the file is from a newer humpback-sonic).
    problem: str | None = None
    # The dials the tracks have their places on (taught well enough to be in use).
    dials: list[Literal["heavy", "energy"]] = []
    # ...and the server's own dials the tracks have their places on (for the playlist
    # builder's dials: `own_dials` in a playlist's definition).
    own_dials: list[SonicOwnDialNameOut] = []
    # The dials the owner left out of the DJ button's: "energy", "heavy", "popularity",
    # "crowd", "rating", or one of the server's own by its slug.
    tuner_hidden: list[str] = []
    # The words the owner gave dials' ends, by dial as above (only those changed).
    dial_words: dict[str, DialWordsOut] = {}


class SonicTunerIn(BaseModel):
    """Whether a dial shows on the DJ button, with a playing station's other dials."""

    shown: bool


class TrackStyleOut(BaseModel):
    style: str  # as Discogs names it: "Rock---Doom Metal"
    score: float


class TrackInstrumentOut(BaseModel):
    """An instrument the analysis hears in a track."""

    name: str
    share: float  # of the track it's heard in, 0-1
    along: str  # how clearly, a digit (0-9) for every ten seconds


class TrackSoundOut(BaseModel):
    """What the analysis worked out about one track."""

    audio_id: str
    # Measurements by name (analyser/FORMAT.md): numbers, or text for the key.
    measures: dict[str, float | str]
    styles: list[TrackStyleOut]
    # Its place on the dials, -1 (the softest, the calmest) to 1; none until the dial is
    # taught well enough.
    heavy: float | None
    energy: float | None
    # Each dial along the track: a digit, 0 (the softest, the calmest) to 9, for every ten
    # seconds of it. Only the dials that can be read that finely.
    curves: dict[Literal["heavy", "energy"], str] = {}
    # The instruments it's heard in a fifth of the track or more, the most first (the
    # analysis's own guess, from words).
    instruments: list[TrackInstrumentOut] = []


class SoundsLikeOut(BaseModel):
    item_key: int
    title: str
    artist: str | None
    album: str | None
    thumb: str | None
    score: float  # 1: the same sound, 0: nothing alike


class SonicGenreOut(BaseModel):
    genre: str
    tracks: int
    overlap: float


class SonicPairOut(BaseModel):
    """How much two of them agree: "plex", or one of our sets of numbers."""

    one: str
    other: str
    overlap: float


class SonicCompareOut(BaseModel):
    """Our analysis against Plex's, for tracks whose nearest were taken from Plex."""

    by: str
    depth: int
    tracks: int  # tracks compared (a sample, on a big library)
    # Of Plex's nearest tracks, the share that's among ours too (0-1), on average.
    overlap: float
    # How much of each one's nearest is by the track's own artist.
    plex_same_artist: float
    ours_same_artist: float
    genres: list[SonicGenreOut]
    # Every two of Plex's and our sets of numbers: the share of their nearest in common.
    pairs: list[SonicPairOut]


class SonicRoundTrackOut(BaseModel):
    item_key: int
    title: str
    artist: str | None
    album: str | None
    duration_ms: int | None


class SonicInstrumentOut(BaseModel):
    name: str  # as the analyser names it: "Hammond organ"
    tracks: int  # the library's tracks it's heard in (a fifth of the track or more)


class SonicInstrumentTrackOut(BaseModel):
    track: SonicRoundTrackOut
    share: float  # of the track's ten-second stretches, 0-1
    # Where: a digit for every ten seconds, 0 (not there) to 9 (as clear as it gets).
    along: str


class SonicFollowRoundOut(BaseModel):
    """A "which follows better?" round: a track and two that could come next, one picked by
    Plex's analysis and one by ours. Which is which is only told with the answer."""

    id: int
    by: str
    track: SonicRoundTrackOut
    first: SonicRoundTrackOut
    second: SonicRoundTrackOut


class SonicFollowPickIn(BaseModel):
    # "both": equally good; "neither": neither follows well, or can't say.
    pick: Literal["first", "second", "both", "neither"]
    # The picks flagged as odd ones, whatever the answer.
    odd: list[Literal["first", "second"]] = []


class SonicFollowAnswerOut(BaseModel):
    ours: Literal["first", "second"]


class SonicFollowGenreOut(BaseModel):
    genre: str
    ours: int
    plex: int
    both: int
    neither: int


class SonicOddPickOut(BaseModel):
    """A pick flagged as an odd one: whose it was, and after which track."""

    whose: Literal["ours", "plex"]
    track: SonicRoundTrackOut
    pick: SonicRoundTrackOut


class SonicFollowResultOut(BaseModel):
    """Your "which follows better?" answers for one of our sets of numbers."""

    by: str
    ours: int
    plex: int
    both: int
    neither: int
    genres: list[SonicFollowGenreOut]
    # Picks flagged as odd: how many of each side's, and the latest of them.
    ours_odd: int
    plex_odd: int
    odd: list[SonicOddPickOut]


class SonicHeavierRoundOut(BaseModel):
    id: int
    a: SonicRoundTrackOut
    b: SonicRoundTrackOut


class SonicHearRoundOut(BaseModel):
    """Is it there? Ten seconds of a track, to say whether an instrument is heard in."""

    id: int
    track: SonicRoundTrackOut
    start_ms: int
    seconds: int


class SonicHearAnswerIn(BaseModel):
    heard: bool


class SonicHearAnswerOut(BaseModel):
    said: bool  # whether the analysis said the instrument plays in that stretch


class SonicHearResultOut(BaseModel):
    """Your answers for an instrument, against what the analysis said of each stretch."""

    said_yes: int  # stretches it said the instrument plays in
    right_yes: int  # ...where you heard it too
    said_no: int  # stretches it said it doesn't
    missed: int  # ...where you heard it
    answers: int = Field(default=0, description="Answers about it from everyone here.")
    needed: int = Field(default=0, description="Answers before they teach the analysis.")
    taught: Literal["stricter", "looser", "same"] | None = Field(
        default=None,
        description=(
            "What the answers taught it, against where it started: to need the instrument "
            "clearer before it says yes, less clear, or that it was right. None: not yet."
        ),
    )


class SonicHeavierPickIn(BaseModel):
    pick: Literal["a", "b", "same"]


class SonicDialSetOut(BaseModel):
    # measures (loudness, bass, tempo, moods…), clap, effnet, or all of them together.
    name: str
    # How often a dial made from these agrees with answers it wasn't taught with (0-1).
    agreement: float


SonicDialName = Literal["heavy", "energy"]


class OwnSettingsIn(BaseModel):
    """The library's own settings, changed without pointing it anywhere."""

    cover_px: Literal[0, 600, 1000, 1500, 2000, 3000] | None = Field(
        default=None,
        description="The size covers are kept at for showing large, in pixels on the longest "
        "side; 0: as large as the pictures are. None: as it is.",
    )
    artist_pictures: Literal["folder", "plex"] | None = Field(
        default=None,
        description="Which comes first, an artist.jpg in the folder or a picture brought "
        "over from Plex. None: as it is.",
    )


class OwnLibraryIn(BaseModel):
    folder: str = Field(
        min_length=2, max_length=1024, description="The music folder, as the worker sees it."
    )
    name: str | None = Field(default=None, min_length=1, max_length=255)
    cover_px: Literal[0, 600, 1000, 1500, 2000, 3000] | None = Field(
        default=None,
        description="The size covers are kept at for showing large, in pixels on the longest "
        "side; 0: as large as the pictures are. Another size than before: they're all made "
        "again by the scan this starts. None: as it is.",
    )
    artist_pictures: Literal["folder", "plex"] | None = Field(
        default=None,
        description="Which picture of an artist is shown when there's both an artist.jpg in the "
        "music folder and one brought over from Plex. None: as it is.",
    )


class MusicFolderIn(BaseModel):
    path: str = Field(
        min_length=2, max_length=1024, description="The folder, as the worker sees it."
    )
    name: str | None = Field(default=None, min_length=1, max_length=255)


class MusicFolderOut(BaseModel):
    """One of the library's music folders."""

    id: int
    name: str
    path: str
    files: int = Field(description="Music files read from it.")
    tag_editing: bool = Field(default=False, description="Its files may be changed.")
    tag_arrivals: bool = Field(
        default=False,
        description="Files that arrive in it get their MusicBrainz release's tags, when it's "
        "a clear match (its files have to be allowed to change).",
    )
    scan_auto: bool = Field(
        default=False, description="Re-scans: every file is read again on the library's schedule."
    )
    quick_auto: bool = Field(
        default=False, description="Quick scans: changed folders in it are scanned within a minute."
    )
    new_music: bool = Field(
        default=True, description="The actions on import run for what's new in it."
    )
    scanned_at: dt.datetime | None = Field(
        default=None, description="When it was last scanned through."
    )
    waiting: bool = Field(default=False, description="A scan that will read it hasn't started yet.")


class MusicFolderSettingsIn(BaseModel):
    """A folder's settings: only what's given changes."""

    tag_editing: bool | None = None
    tag_arrivals: bool | None = None
    scan_auto: bool | None = None
    quick_auto: bool | None = None
    new_music: bool | None = None
    name: str | None = Field(default=None, min_length=1, max_length=255)
    first: Literal[True] | None = Field(
        default=None,
        description="Put it before the others (its file is the one kept when two folders "
        "have the same track); the library is read again.",
    )


class OwnScheduleIn(BaseModel):
    scan_every: Literal[24, 168, 720] = Field(
        description="Hours between the scheduled re-scans of the folders scanned by "
        "themselves: daily, weekly or monthly."
    )


ImportPart = Literal["ratings", "plays", "playlists", "stations", "similar", "about", "pictures"]
IMPORT_PARTS: tuple[ImportPart, ...] = (
    "ratings", "plays", "playlists", "stations", "similar", "about", "pictures",
)  # fmt: skip


class OwnImportIn(BaseModel):
    """Which things to bring over from Plex (all of them, when not said)."""

    parts: list[ImportPart] = Field(default_factory=lambda: list(IMPORT_PARTS), min_length=1)


class OwnImportMineIn(BaseModel):
    """Which of your own things to bring over from Plex (both, when not said)."""

    parts: list[Literal["ratings", "plays"]] = Field(default=["ratings", "plays"], min_length=1)


class OwnImportMineOut(BaseModel):
    """What of one person's came over from a Plex library."""

    tracks: int = Field(description="Tracks in the Plex library.")
    matched: int = Field(description="...that are a track here too.")
    ratings: int = Field(description="Your ratings that came over (tracks, albums, artists).")
    played: int = Field(description="Items that got your play count.")


class OwnImportOut(BaseModel):
    """What came over from a Plex library to the library of Humpback's own."""

    parts: list[ImportPart] = Field(
        default_factory=lambda: list(IMPORT_PARTS), description="What was asked for."
    )

    tracks: int = Field(description="Tracks in the Plex library.")
    matched: int = Field(description="...that are a track here too.")
    ratings: int = Field(
        description="Ratings that came over (everyone's; tracks, albums, artists)."
    )
    played: int = Field(description="Items that got their play count.")
    playlists: int = Field(description="Playlists made here from people's Plex playlists.")
    stations: int = Field(default=0, description="Radio stations people made, made here too.")
    similar: int = Field(default=0, description="Artists that got Plex's similar artists.")
    about: int = Field(
        default=0,
        description="Albums and artists that got Plex's styles, moods or kind of release.",
    )
    popular: int = Field(default=0, description="Tracks that got Plex's popularity number.")
    pictures: int = Field(
        default=0,
        description="Artists whose pictures Plex has and aren't here yet: being fetched now.",
    )


class OwnImportUnpairedTrack(BaseModel):
    artist: str | None
    album: str | None
    title: str
    path: str | None = Field(description="The file, as Plex names it.")


class OwnImportUnpairedOut(BaseModel):
    """The Plex library's tracks that are no track here, so nothing of theirs came over."""

    total: int
    items: list[OwnImportUnpairedTrack]


class OwnImportLastOut(OwnImportOut):
    """The last time things were brought over from Plex, for the import's window to pick up
    where it was left."""

    library_id: int
    server_name: str
    at: dt.datetime
    pictures_fetched: int = Field(default=0, description="Artists whose pictures came.")
    pictures_done: bool = Field(
        default=True, description="False while the worker is still fetching the pictures."
    )


class OwnLibraryOut(BaseModel):
    """A library of Humpback's own (from the music folder's files, by their tags)."""

    folder: str | None = Field(default=None, description="The first folder. None: not set up.")
    scan_every: int = Field(
        default=168, description="Hours between the scheduled re-scans (24, 168 or 720)."
    )
    folders: list[MusicFolderOut] = Field(
        default_factory=list,
        description="Every music folder, the first first: they make one library, and the "
        "same track in two is the earlier folder's file.",
    )
    name: str | None = None
    artists: int = 0
    albums: int = 0
    tracks: int = 0
    cover_px: int = Field(default=1000, description="The size covers are kept at; 0: as they are.")
    artist_pictures: Literal["folder", "plex"] = Field(
        default="folder", description="Whose picture of an artist comes first."
    )
    picture_pick: Literal["popular", "random", "shuffle"] = Field(
        default="popular",
        description="How an artist's pictures are picked where nobody here chose them: the "
        "most popular; one of the five most popular, kept until it's picked again; or any of "
        "them, picked again as often as shuffle_every says.",
    )
    shuffle_every: Literal["visit", "hour", "day", "week", "month"] = Field(
        default="day", description="How often shuffle picks again (visit: every time)."
    )
    artist_jpg: dict[str, Any] = Field(
        default_factory=dict,
        description="The last writing of artists' current pictures as artist.jpg: at, "
        "written, same, skipped; requested_at alone while one waits or runs.",
    )
    cover_jpg: dict[str, Any] = Field(
        default_factory=dict,
        description="The last writing of the covers chosen here as cover.jpg: at, written, "
        "same, skipped; requested_at alone while one waits or runs.",
    )
    scan_status: str | None = Field(default=None, description="queued|running|succeeded|failed")
    scan_error: str | None = None
    scanned_at: dt.datetime | None = None
    scan_progress: dict[str, Any] = Field(
        default_factory=dict,
        description="While the folder is being read: how far it has got (done, total, step).",
    )
    tags_only: bool = Field(
        default=False,
        description="The files were read quickly, their tags alone (a first read): their "
        "covers, lyrics and the folders' pictures are read by the next scan.",
    )


class SonicModelOut(BaseModel):
    model: str
    tracks: int = Field(description="How many tracks have numbers by this model.")


class SonicKindModelsOut(BaseModel):
    """The models a kind of numbers is held by. Numbers of different models can't be
    compared, so the app goes by one; the others' numbers are kept."""

    kind: str
    going_by: str | None = Field(description="The model the app goes by now.")
    chosen: str | None = Field(description="The model an admin chose; None: the commonest.")
    models: list[SonicModelOut]


class SonicModelIn(BaseModel):
    kind: Literal["effnet_track", "effnet", "clap"]
    model: str | None = Field(default=None, max_length=200)


class SonicAnalyserIn(BaseModel):
    """What's asked of the analyser. None: not chosen here (it goes by how it was started)."""

    level: Literal["quick", "good", "thorough"] | None = None
    quick_first: bool | None = None
    jobs: int | None = Field(default=None, ge=1, le=64)
    on: bool | None = Field(
        default=None,
        description="Switched on (analysing) or off. None: not chosen yet, and the analyser "
        "as compose.yaml starts it waits to be switched on.",
    )


class SonicBenchmarkOut(BaseModel):
    """How long the analyser takes here: it timed a few of the library's own tracks."""

    at: dt.datetime
    tracks: int = Field(description="How many tracks it timed.")
    files: int = Field(description="The music files in the folder.")
    jobs: int = Field(description="Tracks it does at once, as it was set up then.")
    seconds: dict[str, float] = Field(
        description="Seconds for one track on one core, at each level (quick, good, thorough)."
    )


class SonicAnalyserOut(SonicAnalyserIn):
    """...and what the worker last found beside the analyser's results (every hour, and when
    the choices change)."""

    looked_at: dt.datetime | None = None
    levels: dict[str, int] = Field(
        default_factory=dict, description="Tracks analysed at each level (quick, good, thorough)."
    )
    first: int = Field(default=0, description="Files on the list of what to analyse first.")
    tracks: int = Field(
        default=0, description="The tracks to analyse: those of Humpback's own library."
    )
    benchmark: SonicBenchmarkOut | None = None
    problem: str | None = Field(
        default=None,
        description="read-only: the worker can't write to the analyser's folder, so the "
        "choices don't reach it.",
    )


class SonicOwnDialIn(BaseModel):
    """A dial of your own: what its two ends are called, and (optionally) a few artists that
    stand for each end, to start it off from."""

    low: str = Field(min_length=1, max_length=40, description='The low end: "Dark".')
    high: str = Field(min_length=1, max_length=40, description='The high end: "Bright".')
    low_artists: list[int] = Field(default_factory=list, max_length=10)
    high_artists: list[int] = Field(default_factory=list, max_length=10)


class SonicDialArtistOut(BaseModel):
    item_key: int
    title: str


class SonicOwnDialOut(BaseModel):
    slug: str = Field(description="What the rounds and the rules know it by.")
    low: str
    high: str
    preset: bool = Field(False, description="One every library has: it can't be taken away.")
    low_artists: list[SonicDialArtistOut]
    high_artists: list[SonicDialArtistOut]
    examples: int = Field(description="Tracks it started from, both ends together.")
    answers: int = Field(description="Everyone's answers when its places were last worked out.")
    placed: int = Field(description="Tracks with a place on it; 0 when it isn't in use.")
    agreement: float | None = Field(
        description="How often it agrees with answers it wasn't taught with (0-1); none while "
        "it's a first guess."
    )
    guess: bool = Field(
        description="From its examples or the words at its ends alone so far: not yet checked "
        "by answers."
    )


class SonicHeavierResultOut(BaseModel):
    """A dial (soft to heavy, calm to energetic, or one of the server's own), as your answers
    have taught it so far."""

    dial: str
    # Taught from its examples alone so far (one of the server's own dials): the lists below
    # are a first guess, with nothing yet to say how good it is.
    guess: bool = False
    # What a first guess is from: the artists given for its ends, or the words at its ends.
    guess_from: Literal["artists", "words", "network"] | None = None
    # The library's tracks that have their place on the dial (worked out hourly from
    # everyone's answers, once the dial is good enough); 0 when it isn't in use.
    placed: int
    answers: int
    decided: int  # ...that named one track ("about the same" teaches too, but can't be scored)
    needed: int  # answers naming a track before the dial says anything
    sets: list[SonicDialSetOut]
    best: str | None
    # From a few thousand tracks drawn at random, the ones the dial puts at each end.
    heaviest: list[SonicRoundTrackOut]
    softest: list[SonicRoundTrackOut]


class HeardSoFarOut(BaseModel):
    """How much of the library's songs you've heard (each song once, whatever its versions)."""

    heard: int
    songs: int
    share: int = Field(description="Whole per cent, rounded down (100: every song).")
    artists_heard: int = Field(default=0, description="Artists with any track played.")
    artists: int = 0
    albums_heard: int = Field(default=0, description="Albums with any track played.")
    albums: int = 0


class ArtistLinksOut(BaseModel):
    """An artist in the library, and how many of the library's other artists are similar to
    it (by the similar-artist lists, either way: they list it, or it lists them)."""

    item_key: int
    title: str
    thumb: str | None
    links: int
    plays: int


class ScrobbledArtistOut(BaseModel):
    """An artist in the listening history (scrobbles included) who isn't in the library."""

    key: str = Field(description="Their name as listens are matched (to hide or link them).")
    name: str
    listens: int
    last_listened_at: dt.datetime


class ScrobbledChoiceOut(BaseModel):
    """An artist in the history hidden from "Scrobbled, not in your library", or linked to one
    of the library's artists."""

    key: str
    name: str
    hidden: bool
    library_id: int | None = None
    item_key: int | None = None
    linked_to: str | None = Field(default=None, description="The library artist's name.")


class ScrobbledChoiceIn(BaseModel):
    key: str = Field(min_length=1, max_length=500)
    name: str = Field(min_length=1, max_length=500)
    choice: Literal["hide", "link", "clear"]
    library_id: int | None = Field(default=None, description="Linking: the server (yours).")
    item_key: int | None = Field(default=None, description="Linking: the library artist.")


class NewsArtistOut(BaseModel):
    item_key: int
    name: str


class NewsStoryOut(BaseModel):
    """A news story: its headline, where it's from and when, and the library's artists it's
    about (by their names in the headline)."""

    id: int
    title: str
    link: str
    summary: str | None
    site: str
    published_at: dt.datetime
    picture: bool = Field(
        description="It has a picture (served at /api/news/stories/{id}/picture)."
    )
    artists: list[NewsArtistOut]


class NewsOut(BaseModel):
    enabled: bool = Field(description="News is on (an admin switches it on).")
    stories: list[NewsStoryOut]


class NewsSourceOut(BaseModel):
    """A feed your news comes from (the server's and your own, those switched on), and whether
    you've left it out."""

    id: int
    name: str = Field(description="Its title, else its site.")
    yours: bool = Field(description="One of your own feeds.")
    left_out: bool = Field(description="Left out of your news (Preferences.news_left_out).")


class NewsFeedOut(BaseModel):
    id: int | None = Field(description="None: a suggested feed never switched on.")
    url: str
    title: str | None
    suggested: str | None
    enabled: bool
    fetched_at: dt.datetime | None
    error: str | None
    stories: int


class NewsAdminOut(BaseModel):
    enabled: bool
    feeds: list[NewsFeedOut]


class NewsMineOut(BaseModel):
    enabled: bool
    feeds: list[NewsFeedOut]


class NewsFeedIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000, pattern=r"^https?://")
    everyone: bool = Field(default=False, description="Admins: the instance's, for everyone.")


class NewsOnIn(BaseModel):
    enabled: bool


class YearListens(BaseModel):
    year: int
    listens: int


class SongListens(BaseModel):
    name: str
    listens: int


class ItemListensOut(BaseModel):
    """The user's own listening history for an artist or album (from Humpback's
    history, incl. imported Last.fm scrobbles; not the item's play count)."""

    listens: int
    first_at: dt.datetime | None
    last_at: dt.datetime | None
    years: list[YearListens]
    songs: list[SongListens]
    artist_keys: list[str] = Field(description="Filters for /api/listens: these artists…")
    album_key: str | None = Field(description="…and, for an album, this album.")


class ArtistCover(BaseModel):
    """A song by the artist that's a cover (its oldest release in the library)."""

    item_key: int
    title: str
    artist: str | None = Field(
        default=None,
        description="Who the song credits, when that isn't the artist whose page it is (Various"
        ' Artists, "Radiohead & Friends").',
    )
    artist_item_key: int | None = None
    album_item_key: int | None
    album_title: str | None
    year: int | None
    cover_of: CoverOf


class CoveredSong(BaseModel):
    """The artist's song, covered by someone else in the library (the cover's oldest
    release)."""

    item_key: int
    title: str
    artist: str | None = Field(description="Who covered it.")
    artist_item_key: int | None
    album_item_key: int | None
    album_title: str | None
    year: int | None
    original_title: str | None = Field(description="The song as the artist recorded it.")
    original_item_key: int | None = Field(
        default=None, description="The artist's own recording in the library (oldest release)."
    )
    original_album_item_key: int | None = None
    original_versions: int = Field(default=0, description="Releases of it in the library.")
    cover_url: str | None = Field(description="The cover on its source.")
    source: str


class ArtistCoversOut(BaseModel):
    covers: list[ArtistCover] = Field(description="Their covers, oldest first.")
    covered: list[CoveredSong] = Field(
        description="Their songs covered by others in the library, oldest cover first."
    )


class ArtistFanartOut(BaseModel):
    background: bool
    logo: bool
    background_chosen: bool = Field(
        default=False,
        description="The owner chose the header picture: it comes before the library's own.",
    )
    logo_chosen: bool = Field(
        default=False, description="The owner chose the logo: it stays until unlocked."
    )
    version: int = Field(
        default=0,
        description="Changes when the header picture or the logo does: for their addresses.",
    )
    spot: float | None = Field(
        default=None,
        description="Which part of the header picture shows: how far down it the middle of "
        "the header's usual size is (0 to 1). Null: as the page shows it by itself.",
    )


class AboutTextOut(BaseModel):
    """A text about an artist or album, and where it's from."""

    text: str
    source: str = Field(description='The source\'s name, as shown: "Wikipedia".')
    url: str | None
    licence: str | None


class ActivePeriodOut(BaseModel):
    """Some years an artist was active: `end` none while they still are."""

    start: int
    end: int | None


class YearsActiveOut(BaseModel):
    """The years an artist has been active, and where that's from."""

    periods: list[ActivePeriodOut] = Field(description="In order, with any breaks between.")
    source: str = Field(description='The source\'s name, as shown: "Wikipedia".')
    url: str | None


class AlbumRatingOut(BaseModel):
    """How a source's listeners and reviewers rate an album."""

    source: str = Field(description='The source\'s name, as shown: "Discogs".')
    rating: float = Field(description="0 to 10.")
    votes: int
    url: str | None
    network: bool = Field(
        default=False,
        description="From what servers of humpback.network agree on, not looked up here.",
    )
    friend: str | None = Field(
        default=None, description="The paired server that gave it, not looked up here."
    )


class ArtistDetail(ArtistSummary):
    summary: str | None
    in_my_library: bool | None = Field(
        default=None,
        description="While My library is what you see: whether they're in it. None: it isn't.",
    )
    about: AboutTextOut | None = Field(
        default=None,
        description="What a source has written, for one with no text of its own (`summary`).",
    )
    about_looking: bool = Field(
        default=False, description="The source is being asked now: ask again in a moment."
    )
    art: str | None
    country: str | None = Field(
        default=None,
        description="Where they're from: an ISO 3166 code (the library's, else MusicBrainz's).",
    )
    flag: ArtistFlag | None = Field(
        default=None,
        description="A flag of their own, shown in place of their country's; None: they have none.",
    )
    years_active: YearsActiveOut | None = Field(
        default=None, description="The years they've been active, where a source says."
    )
    years_looking: bool = Field(
        default=False, description="Their years are being looked up now: ask again in a moment."
    )
    tags: list[TagOut]
    fanart: ArtistFanartOut | None = Field(
        default=None,
        description="What fanart.tv has for it (Play's header), as far as is known already "
        "(None: not asked yet; nothing at all without a fanart.tv key).",
    )
    similar: list[SimilarArtistOut]
    albums: list[AlbumSummary]
    top_tracks: list[TrackOut]
    your_listens: ItemListensOut


class SourceSong(BaseModel):
    """A song on the album, as the album has it."""

    item_key: int
    title: str
    disc: int | None
    number: int | None


class SongSource(BaseModel):
    """A release a live album's or a compilation's songs first came out on."""

    item_key: int
    title: str
    artist: str | None = Field(description="Its album artist.")
    year: int | None
    thumb: str | None
    release_type: str
    songs: int = Field(description="Songs on the album first released on it.")
    tracks: list[SourceSong] = Field(description="Those songs, in the album's order.")


class AlbumDetail(AlbumSummary):
    summary: str | None
    about: AboutTextOut | None = Field(
        default=None,
        description="What a source has written, for one with no text of its own (`summary`).",
    )
    ratings: list[AlbumRatingOut] = Field(
        default_factory=list,
        description="How sources' listeners and reviewers rate it, the most rated first.",
    )
    about_looking: bool = Field(
        default=False, description="The source is being asked now: ask again in a moment."
    )
    released: dt.date | None
    studio: str | None
    artist_item_key: int | None
    artist_title: str | None
    tags: list[TagOut]
    tracks: list[TrackOut]
    your_listens: ItemListensOut
    song_sources: list[SongSource] | None = Field(
        default=None,
        description="Live albums and compilations: the releases (albums, EPs, singles) their "
        "songs first came out on, oldest first; by the album artist for live albums, by each "
        "song's own artist for compilations. None for other albums.",
    )
    sources_unmatched: int = Field(
        default=0,
        description="Live albums and compilations: songs not found on any of those releases.",
    )


class RecentItem(BaseModel):
    """An album or artist recently added."""

    item_key: int
    title: str
    subtitle: str | None = Field(description="Albums: the artist.")
    thumb: str | None
    added_at: dt.datetime | None


class ArtistNeighbourOut(BaseModel):
    item_key: int
    title: str


class ArtistNeighboursOut(BaseModel):
    """The artists before and after one, in the library's order by name."""

    previous: ArtistNeighbourOut | None
    next: ArtistNeighbourOut | None


class BandMemberOut(BaseModel):
    mbid: str
    name: str
    instruments: list[str] = Field(description="What they play, as MusicBrainz says.")
    begin: str | None = Field(description="When they joined: a year, or a date.")
    end: str | None = Field(description="When they left; None while they're in the band.")
    current: bool
    founder: bool
    item_key: int | None = Field(description="Their own artist page in the library, if any.")
    bio: str | None = Field(description="The start of their English Wikipedia article.")
    page_url: str | None = Field(description="That article.")
    photo: str | None = Field(description="Their photo (from Wikimedia Commons): an API path.")
    photo_page: str | None = Field(description="The photo's page on Wikimedia Commons (credit).")


class BandMembersOut(BaseModel):
    status: Literal["none", "looking", "done"] = Field(
        description="none: not a band, or not on MusicBrainz; looking: the worker is on it."
    )
    members: list[BandMemberOut] = Field(description="Current members first.")


class TracklistTrack(BaseModel):
    item_key: int
    title: str
    duration_ms: int | None
    disc: int | None
    number: int | None


class AlbumTracklist(BaseModel):
    item_key: int
    studio: str | None = Field(default=None, description="The record label, as the library has it.")
    tracks: list[TracklistTrack]


class TracklistsOut(BaseModel):
    """Albums' track lists, for the backs of the sleeves in the crate."""

    albums: list[AlbumTracklist]


class MergeSide(BaseModel):
    """One of two artists or albums that may be the same."""

    item_key: int
    title: str
    artist: str | None = Field(None, description="An album's artist.")
    year: int | None = None
    thumb: str | None = None
    mbid: str | None = None
    albums: int | None = Field(None, description="An artist's albums.")
    tracks: int | None = Field(None, description="An album's tracks.")
    folder: str | None = Field(None, description="Where an album's files are.")


class MergeCandidatesOut(BaseModel):
    item: MergeSide
    candidates: list[MergeSide]


class MergeIn(BaseModel):
    kind: Literal["artist", "album"]
    away: int = Field(description="The one that becomes part of the other.")
    keep: int = Field(description="The one that stays: its name, ids and picture are used.")


class MergeOut(BaseModel):
    id: int
    kind: str
    title: str
    into_title: str
    created_at: dt.datetime


class MergesOut(BaseModel):
    merges: list[MergeOut]


class CollectionOut(BaseModel):
    """A collection: albums, artists or tracks of the library picked by hand, in an order."""

    id: int
    title: str
    summary: str | None
    kind: Literal["album", "artist", "track"]
    count: int = Field(description="What's in it that you can see.")
    thumb: str | None = Field(description="The first item's picture.")
    mine: bool = Field(description="You can change it: you made it, or the library is yours.")


class CollectionItemOut(BaseModel):
    item_key: int
    title: str
    thumb: str | None
    subtitle: str | None = Field(default=None, description="An album's or a track's artist.")
    artist_item_key: int | None = None
    album_item_key: int | None = None
    year: int | None = None


class CollectionDetailOut(BaseModel):
    collection: CollectionOut
    items: list[CollectionItemOut]


class CollectionIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: Literal["album", "artist", "track"]
    summary: str | None = Field(default=None, max_length=2000)
    item_keys: list[int] = Field(default_factory=list, max_length=5000)


class CollectionChangeIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=2000)
    item_keys: list[int] | None = Field(
        default=None, max_length=5000, description="All of it, in its new order."
    )


class CollectionAddIn(BaseModel):
    item_keys: list[int] = Field(min_length=1, max_length=5000)


class CollectionAddedOut(BaseModel):
    collection: CollectionOut
    added: int
