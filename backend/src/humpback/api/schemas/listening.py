"""Listening: history and its imports, scrobbling, stats, the listens map, looking back (on
this day, taste over time, rediscover), Rewind, Today in music, achievements."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field

ListenSource = Literal[
    "lastfm", "plex", "listenbrainz", "own", "librefm", "maloja", "spotify", "applemusic"
]
ImportSource = Literal["lastfm", "listenbrainz", "librefm", "maloja", "spotify", "applemusic"]


class ListenOut(BaseModel):
    id: int
    listened_at: dt.datetime
    source: ListenSource
    artist_name: str
    album_name: str | None
    track_name: str
    duplicate: bool = Field(description="Also recorded by another source; not counted twice.")
    client: str | None = Field(default=None, description="Player, for plays seen live.")
    address: str | None = None
    network: Literal["lan", "wan"] | None = None
    location: str | None = Field(default=None, description="City, country (IP database).")


class ListenPage(BaseModel):
    items: list[ListenOut]
    total: int


class ListenSummary(BaseModel):
    total: int
    first_at: dt.datetime | None
    last_at: dt.datetime | None
    by_source: dict[str, int]


class ListenImportOut(BaseModel):
    id: int
    source: Literal[
        "lastfm", "listenbrainz", "librefm", "maloja", "spotify", "applemusic", "lb_send"
    ] = Field(description="lb_send: sending the history to ListenBrainz.")
    username: str
    status: Literal["queued", "running", "succeeded", "failed"]
    window_from: dt.datetime | None
    window_to: dt.datetime
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None
    progress: dict[str, Any]
    stats: dict[str, Any]
    error: str | None
    stop_requested: Literal["stop", "cancel"] | None = Field(
        default=None, description="Asked to stop (or cancel): it does so at its next item."
    )


class ImportStatusOut(BaseModel):
    available: bool = Field(description="Whether this kind of import can run on this instance.")
    username: str | None = Field(description="Username used by the latest import.")
    active: ListenImportOut | None
    last: ListenImportOut | None


class LastFmImportIn(BaseModel):
    username: str = Field(min_length=2, max_length=15, pattern=r"^[A-Za-z][A-Za-z0-9_-]+$")


class ListenBrainzImportIn(BaseModel):
    username: str = Field(min_length=1, max_length=64, pattern=r"^[^/?#\s][^/?#]*$")


class LibreFmImportIn(BaseModel):
    username: str = Field(min_length=1, max_length=64, pattern=r"^[^/?#\s][^/?#]*$")


class MalojaImportIn(BaseModel):
    address: str = Field(
        min_length=3,
        max_length=255,
        description="The Maloja server, like http://maloja.local:42010.",
    )
    key: str | None = Field(
        default=None, max_length=200, description="Its API key, when it keeps scrobbles private."
    )


class DeletingOut(BaseModel):
    deleting: int = Field(description="How many scrobbles are being deleted, in the background.")


class DeletionOut(BaseModel):
    deleting: bool = Field(description="Whether a deletion of your scrobbles is under way.")


class LastFmKeyOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None
    scrobbling: bool = Field(description="The shared secret is set too, so people can scrobble.")
    note: str | None = Field(
        default=None, description="On saving: something to know (it can't be used to import)."
    )
    popularity: bool = Field(
        description="Last.fm is asked how many listen to the library's tracks."
    )
    popularity_refused: bool = Field(
        description="It didn't take the key when it was last asked for that (no Last.fm Pro)."
    )


class LastFmPopularityIn(BaseModel):
    enabled: bool


class LastFmKeyIn(BaseModel):
    """A key (with or without its shared secret), a secret for the key already there, or
    neither to clear both."""

    api_key: str | None = Field(default=None, pattern=r"^[0-9A-Fa-f]{32}$")
    shared_secret: str | None = Field(default=None, pattern=r"^[0-9A-Fa-f]{32}$")


class LastFmScrobblingOut(BaseModel):
    available: bool = Field(description="An admin has set the Last.fm API key and its secret.")


class PlexCaptureOut(BaseModel):
    library_id: int = Field(description="The user's server, as in /api/libraries.")
    server_name: str
    via_owner: bool = Field(description="Read through the server owner's connection.")
    checked_at: dt.datetime | None
    backfilled: bool = Field(description="All plays from before connecting have been read.")
    error: str | None
    listens: int


class ListenBrainzStatusOut(BaseModel):
    connected: bool
    username: str | None
    enabled_at: dt.datetime | None = Field(description="Plays from this time on are sent.")
    sent: int
    pending: int
    last_submitted_at: dt.datetime | None
    paused: bool = Field(description="ListenBrainz rejected the token; nothing is sent.")
    error: str | None


class ListenBrainzTokenIn(BaseModel):
    token: str = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9-]+$")


class StatsPeriodOut(BaseModel):
    key: str
    start: dt.datetime | None = Field(description="None for all time.")
    end: dt.datetime
    previous_start: dt.datetime | None = Field(description="Start of the comparison period.")


class StatsTotals(BaseModel):
    listens: int
    listening_ms: int = Field(description="Listens without a known length count as 3:35.")
    artists: int
    tracks: int


class TopItemOut(BaseModel):
    name: str
    artist: str | None = Field(description="For albums and tracks.")
    listens: int
    listening_ms: int = Field(description="Listens without a known length count as 3:35.")
    previous_rank: int | None = Field(description="Rank in the previous period, if played.")
    item_key: int | None = Field(description="Library artist / album (for tracks: album).")
    thumb: str | None
    track_item_key: int | None = Field(
        default=None, description="Tracks: the song itself in the library (one release of it)."
    )
    artist_item_key: int | None = Field(
        default=None, description="Tracks: the album's artist in the library."
    )


class StatsOverviewOut(BaseModel):
    period: StatsPeriodOut
    totals: StatsTotals
    previous: StatsTotals | None
    new_artists: int
    top_artists: list[TopItemOut]
    top_albums: list[TopItemOut]
    top_tracks: list[TopItemOut]
    current_streak: int = Field(description="Consecutive days with listens, up to today.")
    longest_streak: int
    first_listen_at: dt.datetime | None


class ActivityPoint(BaseModel):
    start: dt.date
    listens: int


class StatsActivityOut(BaseModel):
    bucket: Literal["day", "week", "month"]
    points: list[ActivityPoint]
    heatmap: list[list[int]] = Field(description="7 rows (Monday first) x 24 hours.")


class DayArtistOut(BaseModel):
    name: str
    listens: int
    item_key: int | None = Field(description="The library artist, when one matches.")
    thumb: str | None


class DayTrackOut(BaseModel):
    name: str
    artist: str
    listens: int


class DayGigOut(BaseModel):
    id: int
    artists: list[str] = Field(description="On the bill, headliners first.")
    venue: str | None
    city: str | None
    setlist_url: str | None = Field(description="Its setlist on setlist.fm, if it has one.")


class DayYearOut(BaseModel):
    year: int
    listens: int
    artists: list[DayArtistOut] = Field(description="The day's top 3.")
    tracks: list[DayTrackOut] = Field(description="The day's top 5.")
    album: str | None = Field(description="The day's most played album.")
    album_item_key: int | None
    album_thumb: str | None
    gigs: list[DayGigOut] = Field(
        default_factory=list, description="Gigs you went to on this date that year."
    )


class OnThisDayOut(BaseModel):
    date: dt.date = Field(description="Today, in the time zone asked for.")
    years: list[DayYearOut] = Field(
        description="Earlier years with listens or a gig on this date, the latest first."
    )


class ShareOut(BaseModel):
    name: str
    shares: list[float] = Field(description="Per year in `years`: the share of matched listens.")


class TasteOut(BaseModel):
    years: list[int]
    listens: list[int] = Field(description="All listens per year.")
    genres: list[ShareOut] = Field(
        description="The most played genres (or styles, or moods: see `kind`) overall."
    )
    genre_matched: list[int] = Field(
        description="Listens per year whose artist has a genre (or style, or mood)."
    )
    decades: list[ShareOut] = Field(description="When the music played was released.")
    decade_matched: list[int] = Field(description="Listens per year with a known release year.")
    median_release: list[int | None] = Field(description="Median release year per year.")


class RediscoverSongOut(BaseModel):
    item_key: int
    title: str
    artist: str | None
    album: str | None
    album_item_key: int | None
    thumb: str | None
    rating: float | None
    plays: int
    last_played_at: dt.datetime | None
    hidden: bool = Field(description="Hidden from Rediscover (only listed when asked for).")
    artist_item_key: int | None = Field(default=None, description="The album's artist.")


class RediscoverListOut(BaseModel):
    total: int
    items: list[RediscoverSongOut]


class RediscoverOut(BaseModel):
    forgotten: RediscoverListOut = Field(description="Loved, but not played for a year.")
    unplayed: RediscoverListOut = Field(description="Loved, but hardly ever played.")
    disliked: RediscoverListOut = Field(description="Played a lot, but rated low.")
    loved: int = Field(description="Ratings from this (0-10) count as loved.")
    disliked_below: int = Field(description="Ratings up to this (0-10) count as low.")
    forgotten_days: int
    hardly_played: int = Field(description="At most this many plays is hardly played.")
    played_a_lot: int = Field(description="At least this many plays is a lot.")


class CountryListensOut(BaseModel):
    country_code: str = Field(description="ISO 3166-1 alpha-2")
    continent_code: str | None = Field(description="AF AN AS EU NA OC SA")
    listens: int
    listening_ms: int


class PlacesOut(BaseModel):
    countries: list[CountryListensOut]
    located: int = Field(description="Listens in the period with a known place.")
    total: int = Field(description="All listens in the period.")
    attribution: str


class CityListensOut(BaseModel):
    name: str
    listens: int


class PlaceDetailOut(BaseModel):
    listens: int
    listening_ms: int
    top_artists: list[TopItemOut]
    top_tracks: list[TopItemOut]
    cities: list[CityListensOut] = Field(description="For a country: its towns and cities.")


ScrobbleService = Literal[
    "maloja", "koito", "multi-scrobbler", "listenbrainz-other", "librefm", "lastfm"
]


class ScrobbleTargetIn(BaseModel):
    service: ScrobbleService
    url: str | None = Field(default=None, max_length=500, description="The server's address.")
    token: str | None = Field(default=None, max_length=500, description="ListenBrainz-compatible.")
    username: str | None = Field(default=None, max_length=100, description="Libre.fm.")
    password: str | None = Field(
        default=None, max_length=200, description="Libre.fm: used once to sign in, not kept."
    )


class ScrobbleTargetOut(BaseModel):
    id: int
    service: ScrobbleService
    label: str
    url: str
    username: str | None
    enabled_at: dt.datetime
    sent: int
    pending: int
    last_submitted_at: dt.datetime | None
    paused: bool
    error: str | None


class RewindItem(BaseModel):
    name: str
    artist: str | None
    listens: int
    listening_ms: int
    item_key: int | None = Field(description="Library artist or album (songs: the album).")
    thumb: str | None
    colour: str | None = Field(description="The album cover's main colour, if known.")
    track_key: int | None = Field(default=None, description="Songs: the library song (to play).")


class RewindRepeat(BaseModel):
    name: str
    artist: str
    track_key: int | None = Field(default=None, description="The library song (to play).")
    runs: int = Field(description="Times it was played two or more times in a row.")
    longest: int = Field(description="The most times in a row.")
    shortest: int = Field(description="The fewest times in a row (of those runs).")


class RewindGenreTime(BaseModel):
    when: str = Field(
        description='A weekday ("0" = Monday) or night / morning / afternoon / evening.'
    )
    genre: str
    share: float


class RewindGenre(BaseModel):
    genre: str
    listens: int


class RewindGame(BaseModel):
    rounds: int
    correct: int
    points: int
    best_streak: int
    days: int


class RewindOut(BaseModel):
    start: dt.date
    end: dt.date = Field(description="The last day (inclusive).")
    listens: int
    listening_ms: int
    days: int = Field(description="Days with listens.")
    period_days: int
    artists: int
    tracks: int
    top_artists: list[RewindItem]
    top_albums: list[RewindItem]
    top_tracks: list[RewindItem]
    new_artists: list[RewindItem] = Field(description="First played in the period, played a lot.")
    new_albums: list[RewindItem]
    new_releases: list[RewindItem] = Field(description="Released in the period.")
    weekdays: list[int] = Field(description="Listens per weekday, Monday first.")
    hours: list[int] = Field(description="Listens per hour of the day.")
    genres: list[RewindGenre]
    genre_days: list[RewindGenreTime]
    genre_parts: list[RewindGenreTime]
    repeats: list[RewindRepeat]
    longest_repeat: RewindRepeat | None
    game: RewindGame | None
    app_seconds: int | None = Field(description="Time in Humpback (recorded since Nov 2026).")


class AppTimeIn(BaseModel):
    seconds: int = Field(ge=1, le=120, description="Time in use since the last report.")


class AchievementOut(BaseModel):
    id: str
    name: str
    group: Literal["library", "rating", "game", "gigs", "connections", "listening", "network"]
    message: str
    hint: str
    goal: int
    progress: int = Field(description="Where you are now (may be past the goal).")
    unlocked_at: dt.datetime | None
    seen: bool


class AchievementsOut(BaseModel):
    enabled: bool = Field(description="On for you (and for everyone, by the admins).")
    items: list[AchievementOut]


class AchievementsSeenIn(BaseModel):
    ids: list[str] = Field(max_length=100)


class AchievementsSettings(BaseModel):
    enabled: bool = Field(
        description="Achievements on for everyone (each person can still turn them off)."
    )


class TodayLibraryOut(BaseModel):
    """Something in your library that happened on this day."""

    kind: Literal["album", "born", "died", "formed", "split"]
    year: int
    years: int = Field(description="How many years ago.")
    title: str = Field(description="The album's title, or the artist's name.")
    artist: str | None = Field(default=None, description="An album's artist.")
    item_key: int = Field(description="The album or the artist.")
    artist_key: int | None = None
    thumb: str | None = None


class TodayWorldOut(BaseModel):
    """Something in music that happened on this day."""

    kind: Literal["number_one", "event", "film"]
    year: int
    text: str = Field(description="The track (a number one), what happened, or the film.")
    artist: str | None = Field(default=None, description="A number one's artist.")
    chart: str | None = Field(default=None, description="A number one's chart.")
    link: str | None = Field(default=None, description="Its Wikipedia page.")
    album_key: int | None = Field(
        default=None, description="A number one in your library: the album it's on."
    )
    artist_key: int | None = Field(
        default=None, description="A number one's artist, when they're in your library."
    )


class TodayOut(BaseModel):
    day: str = Field(description='"MM-DD".')
    library: list[TodayLibraryOut]
    number_ones: list[TodayWorldOut]
    events: list[TodayWorldOut]
    films: list[TodayWorldOut]
    charts: list[str] = Field(description="The charts shown (the person's choice).")
    pending: bool = Field(description="Still being fetched: ask again shortly.")
