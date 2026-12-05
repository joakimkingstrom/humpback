"""Request/response models for the HTTP API (these also define the frontend's types)."""

from __future__ import annotations

import datetime as dt
import re
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, Field, StringConstraints, field_validator

from plekstender.config import AccessMode
from plekstender.player.transcode import Quality
from plekstender.playlists.definition import Definition, Dials
from plekstender.playlists.images import PlaylistArt


class GameSettings(BaseModel):
    """Guess the intro, per account."""

    round_seconds: Literal[15, 20, 25, 30] = Field(default=30, description="Length of a round.")
    max_guesses: int = Field(default=3, ge=0, le=10, description="Guesses per round; 0 = any.")
    artist_feedback: bool = Field(
        default=True, description="Song and album modes: say whether the artist guessed is right."
    )
    playlist: str = Field(
        default="Guess the intro",
        min_length=1,
        max_length=100,
        description="The Plex playlist songs are added to (created when missing).",
    )
    popularity: Literal["popular", "mixed", "deep"] = Field(
        default="popular", description="Well-known songs, any, or deep cuts."
    )


BestCoverSource = Literal["deezer", "itunes", "tidal", "coverartarchive"]
CoverTab = Literal[
    "deezer", "itunes", "coverartarchive", "tidal", "fanart", "plex", "search", "upload"
]  # fmt: skip
BEST_COVER_SOURCES: tuple[BestCoverSource, ...] = ("deezer", "itunes", "tidal", "coverartarchive")


ReleaseKind = Literal["album", "ep", "single", "live", "compilation", "other"]


def _default_release_kinds() -> list[ReleaseKind]:
    return ["album", "ep"]


class ReleaseSettings(BaseModel):
    """Library -> Releases, per account."""

    kinds: list[ReleaseKind] = Field(
        default_factory=_default_release_kinds, max_length=6, description="Kinds shown."
    )
    follow_rating: int = Field(
        default=8,
        ge=0,
        le=10,
        description="Follow artists rated this or more (0-10, half stars = 1); 0: not by rating.",
    )
    follow_top: int = Field(
        default=50, ge=0, le=5000, description="Follow your N most played artists; 0: none."
    )


class GigPlaylistSettings(BaseModel):
    """Playlists made for gigs (in Plex), per account."""

    before: bool = Field(
        default=False,
        description="Before a starred gig: the songs the artists have been playing lately.",
    )
    after: bool = Field(default=False, description="After a gig you went to: its setlist.")
    delete_after: int = Field(
        default=0,
        ge=0,
        le=365,
        description="Delete gig playlists this many units after the gig; 0: keep them.",
    )
    delete_unit: Literal["days", "weeks", "months"] = Field(
        default="weeks", description="The unit of delete_after."
    )


class GigPlaylistOut(BaseModel):
    kind: Literal["before", "after"]
    gig_date: dt.date
    songs: int = Field(description="Songs found in the library (0: none, so no playlist).")
    playlist_id: int | None = Field(description="None: none made, or deleted since.")
    name: str | None
    server_id: int | None = Field(description="The server (your connection) it's on.")
    status: str | None


class GigPlaylistsOut(BaseModel):
    setlistfm: bool = Field(description="setlist.fm is set up (an admin's key): needed.")
    items: list[GigPlaylistOut] = Field(description="The latest, newest gig first.")


CoverFamily = Literal[
    "red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "white", "grey", "black"
]


class BackgroundSettings(BaseModel):
    """Album covers slowly panning behind the pages."""

    mode: Literal["off", "covers", "colour"] = Field(
        default="off",
        description="covers: light covers in light mode, dark ones in dark mode; colour: only "
        "covers of one colour family.",
    )
    family: CoverFamily = Field(default="blue", description="The colour, in colour mode.")
    speed: Literal["slow", "normal", "fast"] = Field(
        default="normal", description="How long each cover stays (about 30, 22 or 14 s)."
    )
    blur: int = Field(
        default=0,
        ge=0,
        le=24,
        description="How much the covers are blurred behind the page's content (px; 0: not at "
        "all), fading out towards its edges.",
    )


class BackgroundCover(BaseModel):
    rating_key: int
    thumb: str
    title: str = Field(default="", description="The album's.")
    artist: str | None = Field(default=None, description="Its album artist.")
    artist_rating_key: int | None = None


class PlayerSettings(BaseModel):
    """The player's settings (Settings → Player), per account."""

    tap: Literal["one", "two"] = Field(
        default="one",
        description="1-tap: a cover's play button plays it and its … opens the quick menu. "
        "2-tap: a click opens the menu (the choice is the second tap); no play or … buttons.",
    )
    hold: Literal["next", "queue", "menu", "artist", "album"] = Field(
        default="next",
        description="In Play, holding a track, an album or an artist: play it next, add it to "
        "the queue, open the quick menu, or go to its artist's or album's page.",
    )
    hold_ms: int = Field(
        default=1000, ge=700, le=3000, description="How long a hold is (ms), until it acts."
    )
    hold_swap: bool = Field(
        default=False,
        description="Swapped: a click on what plays does the hold's action, and holding it plays "
        "it (with nothing playing yet, a click still plays).",
    )
    mini_size: Literal["s", "m", "l"] = Field(default="m", description="The mini player's size.")
    cover_side: Literal["left", "right"] = Field(
        default="left", description="Now playing: the cover on the left or the right."
    )
    track_list: Literal["flip", "fade"] = Field(
        default="flip",
        description="Now playing: a click on the cover turns it over to the track list, or "
        "fades it in.",
    )
    sidebar: bool = Field(
        default=True, description="Play mode: the sidebar (what's pinned, radios, playlists)."
    )
    artist_hero: Literal["standard", "large", "whole"] = Field(
        default="standard",
        description="Play mode: how much of an artist's picture their page shows at first "
        "(the nearest size the picture allows).",
    )
    fades: bool = Field(
        default=True,
        description="Sweet fades: each song fades into the next, overlapping its quiet ending "
        "with the next one's quiet intro (from Plex's loudness ramps); an album's songs stay "
        "gapless.",
    )
    fade_seconds: int = Field(default=15, ge=5, le=30, description="The longest a fade is.")
    skip_fade: bool = Field(
        default=False,
        description="A click on Next (and Previous, or a song in the queue) fades into the "
        "next song, rather than skipping at once.",
    )
    hold_fade: bool = Field(
        default=True,
        description="A long press on Next fades into the next song, rather than skipping at once.",
    )
    skip_fade_seconds: int = Field(
        default=3, ge=1, le=10, description="How long a fade when you skip takes."
    )
    autoplay: bool = Field(
        default=True,
        description="When what you started ends (an album, a playlist, an artist, a mix; not "
        "tracks picked one by one), something carries on: see autoplay_albums.",
    )
    autoplay_albums: Literal["next", "previous", "radio"] = Field(
        default="next",
        description="After an album: the artist's next album (by release date), their "
        "previous one, or a radio of its last track. Anything else, and an album with none "
        "before or after it: a radio of the last track.",
    )
    history: bool = Field(
        default=True,
        description="What plays here goes into Plex's history (and from there into Plekstender's "
        "and any scrobbling). Off: nothing played here is recorded, for trying things out (a "
        "staging build) or listening privately.",
    )
    autoplay_recent: bool = Field(
        default=False,
        description="Whether what autoplay starts goes into Play's Recently played.",
    )
    radio_degrees: int = Field(
        default=2,
        ge=1,
        le=6,
        description="Plex's radios: how far they roam from where they started (degrees of "
        "separation: 1 close by ... 6 far and wide).",
    )
    moar_mode: Literal["artist", "alike"] = Field(
        default="artist",
        description="MOAR!: another song by the playing artist, or one that sounds like it.",
    )
    quality: Quality = Field(
        default="original",
        description="How tracks are sent, on Wi-Fi or a wire: as the file is, CD quality (FLAC "
        "16-bit), or AAC at a bitrate. Higher files are converted.",
    )
    quality_mobile: Quality = Field(
        default="original",
        description="The same on mobile data (where the browser says so: Chrome on Android; "
        "elsewhere `quality` is used).",
    )
    loudness: bool = Field(
        default=False,
        description="Loudness levelling: each track played at the same loudness (Plex's "
        "analysis: its gain to ReplayGain's -18 LUFS; an album's tracks together keep the "
        "album's).",
    )
    preamp_db: int = Field(
        default=0, ge=-12, le=12, description="Levelling: dB to add to the reference level."
    )
    limiter: bool = Field(
        default=True,
        description="Levelling: a limiter at the end, so a track turned up never clips.",
    )
    dsd_gain_db: int = Field(
        default=0, ge=0, le=12, description="dB added to DSD files (they're quiet as PCM)."
    )
    headroom_db: int = Field(
        default=0,
        ge=0,
        le=12,
        description="Levelling without the limiter: dB everything is turned down, so the "
        "loudest have room before they clip.",
    )
    downmix: bool = Field(default=False, description="Multichannel files (5.1…) played as stereo.")
    moar_pick: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description="MOAR! by the artist: 0 the deep cuts … 1 the favourites (popularity and "
        "your ratings together).",
    )


SidebarSectionId = Literal["sessions", "pinned", "recent", "radios", "playlists"]


class SidebarSection(BaseModel):
    id: SidebarSectionId
    shown: bool = True
    count: int | None = Field(
        default=None, ge=1, le=50, description="At most this many items (None: all of them)."
    )


def _sidebar_sections() -> list[SidebarSection]:
    return [
        SidebarSection(id="sessions"),
        SidebarSection(id="pinned"),
        SidebarSection(id="recent", count=5),
        SidebarSection(id="radios"),
        SidebarSection(id="playlists"),
    ]


class SidebarLayout(BaseModel):
    """Play's sidebar, as each person has it: its sections (in order, shown or not, how many
    items each), and the items taken off it (a swipe right)."""

    sections: list[SidebarSection] = Field(default_factory=_sidebar_sections, max_length=10)
    hidden: list[str] = Field(
        default_factory=list,
        max_length=300,
        description='Items taken off the sidebar, by kind and key ("playlist:4", "radio:2", …).',
    )


class Pin(BaseModel):
    """Something pinned to Play's sidebar, with what the sidebar shows for it."""

    kind: Literal["album", "artist", "playlist", "station"]
    key: str = Field(
        min_length=1,
        max_length=300,
        description="The album's, artist's or Plex playlist's rating key, or a station's key.",
    )
    title: str = Field(max_length=500)
    subtitle: str | None = Field(default=None, max_length=500)
    thumb: str | None = Field(default=None, max_length=1000)


TrackColumnId = Literal[
    "number",
    "title",
    "artist",
    "album",
    "year",
    "length",
    "plays",
    "recent",
    "last_played",
    "rating",
    "added",
    "popularity",
    "genre",
    "format",
    "size",
    "lyrics",
    "cover",
]


class TracksColumn(BaseModel):
    id: TrackColumnId
    width: int = Field(ge=40, le=800, description="In pixels.")


class TracksView(BaseModel):
    """Play's Tracks page, as each person has it."""

    columns: list[TracksColumn] = Field(min_length=1, max_length=20)  # (each column once)
    sort: str = Field(default="artist", max_length=20)
    desc: bool = False


class HomeBox(BaseModel):
    """A widget's size on Play's home: its width in sixths of the page (a third, a half, two
    thirds or the whole) and its height in rows (a row of tiles with their titles)."""

    w: Literal[2, 3, 4, 6] = 3
    h: Literal[1, 2, 3] = 1


TodayChart = Literal["billboard", "uk", "se"]
TODAY_CHARTS: tuple[TodayChart, ...] = ("billboard", "uk", "se")


class Preferences(BaseModel):
    """Per-user settings, stored on the account so they follow the user across devices."""

    accent: str | None = Field(
        default=None,
        pattern=r"^#[0-9a-f]{6}$",
        description="Accent colour; None = the brand amber.",
    )
    skip_threshold: int = Field(
        default=80,
        ge=10,
        le=95,
        description=(
            "A play counts as skipped when less than this % of the track was heard and "
            "another track started straight after."
        ),
    )
    phone_start: Literal["rate", "home"] = Field(
        default="rate", description="The page the app opens on, on a phone."
    )
    game: GameSettings = Field(default_factory=GameSettings)
    releases: ReleaseSettings = Field(default_factory=ReleaseSettings)
    gig_playlists: GigPlaylistSettings = Field(default_factory=GigPlaylistSettings)
    theme: Literal["dark", "light"] | None = Field(
        default=None, description="Light or dark on every device; None: each browser's own choice."
    )
    achievements: bool = Field(default=True, description="Achievements and their pop-ups.")
    player: PlayerSettings = Field(default_factory=PlayerSettings)
    play_pins: list[Pin] = Field(
        default_factory=list, max_length=60, description="Play's sidebar: what's pinned."
    )
    play_recent: list[Pin] = Field(
        default_factory=list,
        max_length=30,
        description="Play's sidebar: the albums, playlists and radios played lately, newest first.",
    )
    play_sidebar: SidebarLayout = Field(default_factory=lambda: SidebarLayout())
    background: BackgroundSettings = Field(default_factory=BackgroundSettings)
    lyrics_icons: bool = Field(
        default=False,
        description="Small icons on song and album rows: what lyrics their files have.",
    )
    track_previews: bool = Field(
        default=False,
        description="A play button on song rows (album and artist pages): a 40-second preview.",
    )
    instance_notifications: bool = Field(
        default=True, description="Admins: notifications about this Plekstender's services."
    )
    cover_source: Literal[
        "deezer", "itunes", "coverartarchive", "tidal", "fanart", "plex", "search"
    ] = Field(default="deezer", description="Album covers: the source an album opens on.")
    best_cover_sources: list[BestCoverSource] = Field(
        default_factory=lambda: list(BEST_COVER_SOURCES),
        min_length=1,
        max_length=4,
        description="Album covers: where a best match may come from.",
    )
    cover_tabs: list[CoverTab] = Field(
        default_factory=list,
        max_length=8,
        description="Album covers: the sources' tabs in this order (others after them).",
    )
    square_covers: bool = Field(
        default=False,
        description="Album covers: crop a cover chosen by hand to a square, unless unticked "
        "(best matches always are).",
    )
    cover_colours: bool = Field(
        default=False,
        description="The whole app takes its colours from the cover that's playing, changing "
        "slowly from track to track (stopping goes back to the accent chosen).",
    )
    shortcuts: dict[str, str] = Field(
        default_factory=dict,
        max_length=60,
        description='Keyboard shortcuts changed from their keys as they come ("next": "Shift+N"), '
        "by what they do.",
    )
    play_home: list[str] | None = Field(
        default=None,
        description="Play mode's home: the widgets shown, in order (None: the standard set).",
        max_length=40,
    )
    tracks_view: TracksView | None = Field(
        default=None,
        description="Play's Tracks page: its columns (in order, with their widths) and sort; "
        "None: as it comes.",
    )
    play_home_sizes: dict[str, Literal["s", "m", "l"]] = Field(
        default_factory=dict,
        description="Play mode's home: each widget's size (small, medium, large; medium unless "
        "said), by widget.",
        max_length=40,
    )
    play_home_boxes: dict[str, HomeBox] = Field(
        default_factory=dict,
        description="Play mode's home: each widget's width and height, by widget (those not "
        "here: from `play_home_sizes`, else the widget's own).",
        max_length=40,
    )
    today_charts: list[TodayChart] = Field(
        default_factory=lambda: list(TODAY_CHARTS),
        max_length=3,
        description="Play's Today in music: the charts whose number ones it shows (Billboard "
        "Hot 100, the UK singles chart, Sverigetopplistan).",
    )
    tour_offered: bool | None = Field(
        default=None,
        description="The tour (Show me around): False until it's been offered, once, to a new "
        "account; None for accounts from before it (never offered).",
    )


class UserOut(BaseModel):
    id: int
    username: str
    email: str | None
    thumb_url: str | None
    is_admin: bool
    preferences: Preferences = Field(default_factory=Preferences)


class PinStartIn(BaseModel):
    setup_code: str | None = Field(
        default=None,
        max_length=64,
        description="While nobody has signed in: the setup code from the web app's log.",
    )


class PinStartOut(BaseModel):
    auth_url: str


class SetupOut(BaseModel):
    claimed: bool = Field(description="Someone has signed in (so no setup code is needed).")


class PinCheckOut(BaseModel):
    status: Literal["pending", "ok", "expired", "denied"]
    detail: str | None = None
    user: UserOut | None = None


class ServerOut(BaseModel):
    """A server the current user has connected to Plekstender."""

    id: int
    machine_identifier: str
    name: str
    is_owner: bool
    approved: bool
    connection_kind: str
    music_section_keys: list[str]
    last_connected_at: dt.datetime | None


class AvailableServerOut(BaseModel):
    """A server the user can see on plex.tv."""

    machine_identifier: str
    name: str
    owned: bool
    online: bool
    version: str | None
    connected: bool
    allowed: bool


class ConnectServerIn(BaseModel):
    machine_identifier: str = Field(min_length=1, max_length=64)


class ProbeOut(BaseModel):
    uri_host: str
    kind: str
    ok: bool
    error: str | None


class ConnectServerOut(BaseModel):
    server: ServerOut
    probes: list[ProbeOut]


class SectionOut(BaseModel):
    key: str
    title: str
    selected: bool


class SelectSectionsIn(BaseModel):
    keys: list[str] = Field(max_length=50)


class AccessSettingsOut(BaseModel):
    mode: AccessMode
    allowlist: list[str]
    initial_admin_configured: bool


class AccessSettingsIn(BaseModel):
    mode: AccessMode
    allowlist: list[str] = Field(default_factory=list, max_length=1000)


class AdminServerOut(BaseModel):
    id: int
    machine_identifier: str
    name: str
    approved: bool
    user_count: int


class AdminServerIn(BaseModel):
    approved: bool


class AdminUserOut(BaseModel):
    id: int
    username: str
    email: str | None
    thumb_url: str | None
    is_admin: bool
    created_at: dt.datetime
    last_login_at: dt.datetime | None
    server_count: int


class AdminUserIn(BaseModel):
    is_admin: bool


class WorkerHealth(BaseModel):
    healthy: bool
    last_heartbeat: dt.datetime | None


class AboutOut(BaseModel):
    version: str = Field(description="e.g. 0.2.212; ends in -staging or -dev for those builds.")
    channel: Literal["release", "staging", "dev"]
    commit: str | None
    source_url: str
    releases_url: str


class LatestReleaseOut(BaseModel):
    version: str = Field(description="The newest release on GitHub, e.g. 0.2.300.")
    url: str = Field(description="Its release notes.")
    published_at: dt.datetime | None
    newer: bool = Field(description="Newer than the version running.")
    checked_at: dt.datetime


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str = Field(description="e.g. 0.1.212 for a published image; ends in -dev otherwise.")
    commit: str | None = Field(description="The commit the image was built from, if known.")
    database: bool
    worker: WorkerHealth


# --- library sync -----------------------------------------------------------------------


class SyncRunOut(BaseModel):
    id: int
    kind: Literal["full", "incremental"]
    trigger: str
    status: Literal["queued", "running", "succeeded", "failed"]
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None
    progress: dict[str, Any]
    stats: dict[str, Any]
    error: str | None


class LibraryCounts(BaseModel):
    artists: int
    albums: int
    tracks: int
    rated_tracks: int
    plays: int


class SyncStatusOut(BaseModel):
    active: SyncRunOut | None
    last: SyncRunOut | None
    last_full_sync_at: dt.datetime | None
    last_sync_at: dt.datetime | None
    owner_full_sync_at: dt.datetime | None = Field(
        description="On a server someone else owns: their last full sync, the kind that clears "
        "out what was removed from Plex (null for the owner, who runs those)."
    )
    is_owner: bool = Field(
        default=True,
        description="The server's owner. Someone else's syncs read their own ratings and plays "
        "(the library itself comes with the owner's).",
    )
    counts: LibraryCounts
    # Current schedule (instance-wide, set by admins).
    incremental_minutes: int
    full_days: int


class SyncIn(BaseModel):
    kind: Literal["full", "incremental"] = "incremental"


# --- library browsing -------------------------------------------------------------------


class TagOut(BaseModel):
    id: int
    kind: str
    name: str
    count: int | None = None


class ArtistSummary(BaseModel):
    rating_key: int
    title: str
    thumb: str | None
    popularity: int | None
    user_rating: float | None
    plays: int
    album_count: int
    country_code: str | None = Field(
        default=None, description="Where they're from (ISO code), when sorted by country."
    )


class CoverStatArtist(BaseModel):
    name: str
    rating_key: int | None = Field(description="Their page, when they're in the library.")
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
    artist_rating_key: int | None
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
    rating_key: int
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


class AlbumSummary(BaseModel):
    rating_key: int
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
        description="Album, EP, Single, Compilation, Live, Soundtrack… (from Plex's tags).",
    )
    video: str | None = Field(
        default=None,
        description="Its video cover (cover.mp4 in its folder), to play: an API path.",
    )
    lyrics: AlbumLyricsOut | None = Field(
        default=None,
        description="How many of its songs have lyrics in their files; None: the lyrics icons "
        "preference is off, or none of its files have been read.",
    )


class TagAlbum(AlbumSummary):
    artist_rating_key: int | None
    artist_title: str | None


class AppearsOnSong(BaseModel):
    rating_key: int
    title: str


class AppearsOnAlbum(TagAlbum):
    """An album by someone else that the artist is on."""

    songs: list[AppearsOnSong] = Field(description="The artist's songs on it, in album order.")


class AppearsOnOut(BaseModel):
    albums: list[AppearsOnAlbum] = Field(description="Newest first.")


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
    artist_rating_key: int | None = Field(
        default=None, description="The original artist, when they're in the library."
    )
    original_rating_key: int | None = Field(
        default=None,
        description="The original song in the library (its oldest release), when it's there.",
    )
    original_album_rating_key: int | None = Field(default=None, description="Its album.")
    original_versions: int = Field(
        default=0, description="Releases of the original song in the library."
    )


class TrackOut(BaseModel):
    rating_key: int
    title: str
    original_title: str | None
    disc: int | None
    number: int | None
    duration_ms: int | None
    popularity: int | None
    user_rating: float | None
    plays: int
    album_rating_key: int | None
    album_title: str | None
    album_thumb: str | None
    artist_rating_key: int | None = Field(
        default=None, description="The album's artist (Plex's grandparent), for the song's menu."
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

    rating_key: int
    title: str
    artist: str | None = Field(description="The track's own artist, else its album's.")
    artist_rating_key: int | None = Field(description="The album's artist.")
    album_title: str | None
    album_rating_key: int | None
    album_thumb: str | None
    year: int | None = Field(description="Its album's year.")
    disc: int | None
    number: int | None
    duration_ms: int | None
    plays: int
    recent_plays: int = Field(
        default=0, description="Listens in the last 30 days (your history, Plex plays and imports)."
    )
    last_played: dt.datetime | None = Field(description="In Plex, or in your listens.")
    user_rating: float | None = Field(description="0-10, as Plex has it.")
    added_at: dt.datetime | None
    popularity: int | None = Field(
        description="Popularity: Last.fm listeners, as Plex has them (Plex's popularity)."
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


class TrackListPage(BaseModel):
    items: list[TrackRow]
    total: int
    offset: int
    limit: int
    formats: list[str] = Field(
        default_factory=list,
        description="The file types in the library, for the filter (on the first page only).",
    )


class SongVersion(BaseModel):
    rating_key: int
    title: str
    album_rating_key: int | None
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

    rating_key: int
    title: str
    artist: str | None
    artist_rating_key: int | None
    album_rating_key: int | None
    album_title: str | None
    album_thumb: str | None
    year: int | None
    original: bool = Field(description="Chosen as the cover's original.")


class CoverOriginalsOut(BaseModel):
    title: str = Field(description="The song the cover is of.")
    songs: list[SameTitleSong] = Field(description="Oldest first.")
    can_choose: bool = Field(description="The user may choose the original (admins).")


class CoverOriginalIn(BaseModel):
    rating_key: int | None = Field(
        description="The library song that's the original; None: none of them (no artist)."
    )


class SongVersionsOut(BaseModel):
    title: str
    artist: str | None
    versions: list[SongVersion] = Field(description="Oldest release first.")


class SearchHit(BaseModel):
    rating_key: int
    title: str
    thumb: str | None
    subtitle: str | None = Field(description="Albums and songs: the artist (songs: · album).")
    album_rating_key: int | None = Field(default=None, description="Songs: their album.")


class LibrarySearchOut(BaseModel):
    artists: list[SearchHit]
    albums: list[SearchHit]
    songs: list[SearchHit]


class SimilarArtistOut(BaseModel):
    name: str
    rating_key: int | None  # set when the artist is in your library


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
    it (by Plex's similar lists, either way: they list it, or it lists them)."""

    rating_key: int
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


class CollectionOut(BaseModel):
    """One of Plex's collections in a music library."""

    rating_key: int
    title: str
    thumb: str | None
    kind: Literal["album", "artist", "track"] = Field(description="What it collects.")
    count: int
    summary: str | None = None


class CollectionItemOut(BaseModel):
    """An album, artist or track in a collection."""

    rating_key: int
    title: str
    thumb: str | None
    subtitle: str | None = Field(default=None, description="An album's or a track's artist.")
    artist_rating_key: int | None = None
    year: int | None = None


class CollectionDetailOut(BaseModel):
    collection: CollectionOut
    items: list[CollectionItemOut]


class ScrobbledChoiceOut(BaseModel):
    """An artist in the history hidden from "Scrobbled, not in your library", or linked to one
    of the library's artists."""

    key: str
    name: str
    hidden: bool
    server_id: int | None = None
    rating_key: int | None = None
    linked_to: str | None = Field(default=None, description="The library artist's name.")


class ScrobbledChoiceIn(BaseModel):
    key: str = Field(min_length=1, max_length=500)
    name: str = Field(min_length=1, max_length=500)
    choice: Literal["hide", "link", "clear"]
    server_id: int | None = Field(default=None, description="Linking: the server (yours).")
    rating_key: int | None = Field(default=None, description="Linking: the library artist.")


class NewsArtistOut(BaseModel):
    rating_key: int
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
    """The user's own listening history for an artist or album (from Plekstender's
    history, incl. imported Last.fm scrobbles; not Plex's play count)."""

    listens: int
    first_at: dt.datetime | None
    last_at: dt.datetime | None
    years: list[YearListens]
    songs: list[SongListens]
    artist_keys: list[str] = Field(description="Filters for /api/listens: these artists…")
    album_key: str | None = Field(description="…and, for an album, this album.")


class ArtistCover(BaseModel):
    """A song by the artist that's a cover (its oldest release in the library)."""

    rating_key: int
    title: str
    artist: str | None = Field(
        default=None,
        description="Who the song credits, when that isn't the artist whose page it is (Various"
        ' Artists, "Radiohead & Friends").',
    )
    artist_rating_key: int | None = None
    album_rating_key: int | None
    album_title: str | None
    year: int | None
    cover_of: CoverOf


class CoveredSong(BaseModel):
    """The artist's song, covered by someone else in the library (the cover's oldest
    release)."""

    rating_key: int
    title: str
    artist: str | None = Field(description="Who covered it.")
    artist_rating_key: int | None
    album_rating_key: int | None
    album_title: str | None
    year: int | None
    original_title: str | None = Field(description="The song as the artist recorded it.")
    original_rating_key: int | None = Field(
        default=None, description="The artist's own recording in the library (oldest release)."
    )
    original_album_rating_key: int | None = None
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


class ArtistDetail(ArtistSummary):
    summary: str | None
    art: str | None
    country: str | None = Field(
        default=None,
        description="Where they're from: an ISO 3166 code (Plex's, else MusicBrainz's).",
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

    rating_key: int
    title: str
    disc: int | None
    number: int | None


class SongSource(BaseModel):
    """A release a live album's or a compilation's songs first came out on."""

    rating_key: int
    title: str
    artist: str | None = Field(description="Its album artist.")
    year: int | None
    thumb: str | None
    release_type: str
    songs: int = Field(description="Songs on the album first released on it.")
    tracks: list[SourceSong] = Field(description="Those songs, in the album's order.")


class AlbumDetail(AlbumSummary):
    summary: str | None
    released: dt.date | None
    studio: str | None
    artist_rating_key: int | None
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


# --- library settings (admin) -------------------------------------------------------------


class PopularityPreviewItem(BaseModel):
    rating_key: int
    title: str
    popularity: int
    current_rank: int


# --- listening history -------------------------------------------------------------------

ListenSource = Literal["lastfm", "plex", "listenbrainz"]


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
    source: Literal["lastfm", "listenbrainz", "lb_send"] = Field(
        description="lb_send: sending the history to ListenBrainz."
    )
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


class DeletedOut(BaseModel):
    deleted: int


class LastFmKeyOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None
    scrobbling: bool = Field(description="The shared secret is set too, so people can scrobble.")
    note: str | None = Field(
        default=None, description="On saving: something to know (it can't be used to import)."
    )


class LastFmKeyIn(BaseModel):
    """A key (with or without its shared secret), a secret for the key already there, or
    neither to clear both."""

    api_key: str | None = Field(default=None, pattern=r"^[0-9A-Fa-f]{32}$")
    shared_secret: str | None = Field(default=None, pattern=r"^[0-9A-Fa-f]{32}$")


class LastFmScrobblingOut(BaseModel):
    available: bool = Field(description="An admin has set the Last.fm API key and its secret.")


class PlexCaptureOut(BaseModel):
    server_id: int = Field(description="The user's server, as in /api/servers.")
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


# --- listening stats ---------------------------------------------------------------------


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
    rating_key: int | None = Field(description="Library artist / album (for tracks: album).")
    thumb: str | None
    track_rating_key: int | None = Field(
        default=None, description="Tracks: the song itself in the library (one release of it)."
    )
    artist_rating_key: int | None = Field(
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


# --- ratings -----------------------------------------------------------------------------

RateKind = Literal["track", "album", "artist"]


class RateQueueIn(BaseModel):
    kind: RateKind
    pool: Literal["listened", "unrated", "all"] = "listened"
    order: Literal["weighted", "plays", "popular", "known", "obscure"] = "weighted"
    exclude: list[int] = Field(default_factory=list, max_length=5000)
    limit: int = Field(default=20, ge=1, le=50)
    tag_id: int | None = Field(default=None, description="Only items with this genre (tag).")


class RateItemOut(BaseModel):
    rating_key: int
    kind: RateKind
    title: str
    subtitle: str | None = Field(description="Artist, for songs and albums.")
    artist_key: int | None = Field(
        default=None, description="The artist's rating key (songs and albums; artists: itself)."
    )
    album_title: str | None
    album_rating_key: int | None
    thumb: str | None = Field(description="Album cover for songs.")
    year: int | None
    duration_ms: int | None
    popularity: int | None
    summary: str | None = Field(description="Album review or artist biography.")
    critic_rating: float | None
    user_rating: float | None = Field(description="0-10; for songs, of any release.")
    plays: int = Field(description="Plex plays or listens in your history, whichever is more.")


class RatingIn(BaseModel):
    rating_key: int
    rating: int | None = Field(ge=0, le=10, description="0-10 (half stars = 1); None clears.")


class RatingOut(BaseModel):
    rating_key: int
    item_type: RateKind
    user_rating: float | None


# --- artwork -----------------------------------------------------------------------------

ArtworkStatus = Literal["none", "custom", "done"]


class ArtworkArtistOut(BaseModel):
    rating_key: int
    title: str
    thumb: str | None
    status: ArtworkStatus
    source: str | None
    applied_at: dt.datetime | None
    has_mbid: bool
    folder: str | None = Field(default=None, description="Where artist.jpg was last saved.")
    folder_saved_at: dt.datetime | None = Field(
        default=None, description="When it was saved there."
    )
    folder_error: str | None = Field(
        default=None, description="Why artist.jpg wasn't saved, the last time."
    )
    folder_queued: bool = Field(
        default=False, description="Apply: artist.jpg is being written by the worker."
    )
    added_at: dt.datetime | None = Field(default=None, description="Added to Plex.")


class ArtworkArtistPage(BaseModel):
    items: list[ArtworkArtistOut]
    total: int
    counts: dict[str, int] = Field(description="Artists per status, for the filter.")


class ArtworkStatusIn(BaseModel):
    status: ArtworkStatus


class ArtworkBulkStatusIn(BaseModel):
    status: Literal["custom", "done"] = Field(description="New status for every To do artist.")


class ArtworkBulkStatusOut(BaseModel):
    changed: int = Field(description="Artists whose status changed.")


class CandidateOut(BaseModel):
    token: str = Field(description="Signed reference: pass it back to preview or apply.")
    thumb: str = Field(description="Proxied thumbnail URL for <img>.")
    label: str | None
    likes: int | None
    width: int | None
    height: int | None
    up_to: int | None = Field(
        default=None, description="Size not known: at most this many pixels a side."
    )


class CandidatesOut(BaseModel):
    candidates: list[CandidateOut]
    note: str | None


class UploadOut(BaseModel):
    upload_id: str


class FontGroup(BaseModel):
    name: str
    fonts: list[str]


FontGroupName = Literal["Sans serif", "Serif", "Display", "Handwriting", "Monospace"]


class FontIn(BaseModel):
    name: str = Field(
        min_length=1, max_length=64, description="A Google Fonts family, any capitals."
    )
    group: FontGroupName | None = Field(
        default=None,
        description="Only needed when the Google Fonts catalogue can't be reached "
        "(otherwise it comes from the catalogue).",
    )


class CatalogueFont(BaseModel):
    name: str
    group: FontGroupName
    offered: bool = Field(description="Already in the list.")


class CataloguePage(BaseModel):
    items: list[CatalogueFont]
    total: int
    available: bool = Field(description="False when Google Fonts couldn't be reached.")


class CoverSourcesSettings(BaseModel):
    """The album cover sources that need nothing set up: on (the default) or off."""

    deezer: bool = True
    itunes: bool = True
    coverartarchive: bool = True


class FanartKeyOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None


class FanartKeyIn(BaseModel):
    api_key: str | None = Field(default=None, pattern=r"^[0-9A-Fa-f]{32}$")


class AcoustIdKeyOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None


AlbumCoverState = Literal["missing", "low", "ok", "unchecked"]
AlbumCoverFilter = Literal["needs", "missing", "low", "ok", "all"]
# Under how many pixels (on its shorter side) a cover counts as low resolution.
LOW_RESOLUTIONS = (600, 1000, 1500)
# name: by artist then album; added: newest in Plex first; changed: the covers changed here
# most recently first; smallest: no cover first, then the smallest covers (the default,
# except for "all", which is by name).
AlbumCoverSort = Literal["name", "added", "changed", "smallest"]


class AlbumCoverOut(BaseModel):
    rating_key: int
    title: str
    artist: str | None
    year: int | None
    thumb: str | None
    width: int | None = Field(description="The cover's size in Plex, once measured.")
    height: int | None
    state: AlbumCoverState = Field(
        description="missing: no cover (or one that can't be read); low: under low_px (600 by "
        "default) on its "
        "shorter side; unchecked: not measured yet."
    )
    kept: bool = Field(description="Marked as fine as it is: left out of the lists to improve.")
    source: str | None
    applied_at: dt.datetime | None
    added_at: dt.datetime | None = Field(default=None, description="Added to Plex.")


class AlbumCoverPage(BaseModel):
    items: list[AlbumCoverOut]
    total: int
    counts: dict[str, int] = Field(
        description="missing and low (not counting kept ones), ok, unchecked, kept."
    )


class AlbumBestOut(BaseModel):
    outcome: Literal["applied", "not_found", "already"] = Field(
        description="applied: saved to Plex; not_found: no cover of this album at least "
        "1000 x 1000 (and square); already: Plex's cover is at least as big."
    )
    cover: AlbumCoverOut | None = Field(description="The album now (applied, already).")
    source: str | None = Field(description="Where the best match is from.")
    width: int | None
    height: int | None
    problems: list[str] = Field(description="Sources that couldn't be asked, and why.")


class AlbumCoverKeepIn(BaseModel):
    kept: bool


class TidalOut(BaseModel):
    configured: bool
    client_id: str | None


class TidalIn(BaseModel):
    """Both to set, neither to remove."""

    client_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{8,64}$")
    client_secret: str | None = Field(default=None, min_length=8, max_length=200)


class MusicBrainzContactOut(BaseModel):
    contact: str | None = Field(description="What MusicBrainz is told (none: no contact).")
    source: Literal["settings", "environment"] | None


class MusicBrainzContactIn(BaseModel):
    # An email address or a web page; nothing that could break out of a header.
    contact: str | None = Field(
        default=None,
        max_length=200,
        pattern=r"^(?:[^\s@()]+@[^\s@()]+\.[^\s@()]+|https?://[^\s()]+)$",
    )


class AcoustIdKeyIn(BaseModel):
    api_key: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{6,64}$")


class UnsplashKeyIn(BaseModel):
    api_key: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{20,100}$")


class ArtworkJobOut(BaseModel):
    id: int
    kind: Literal["fanart", "text", "export", "import", "covers"]
    status: Literal["queued", "running", "succeeded", "failed"]
    progress: dict[str, Any]
    stats: dict[str, Any]
    error: str | None
    created_at: dt.datetime
    finished_at: dt.datetime | None
    download: str | None = Field(default=None, description="Export: where to download it.")
    stop_requested: Literal["stop", "cancel"] | None = Field(
        default=None, description="Asked to stop (or cancel): it does so at its next item."
    )


class BestCoversJobIn(BaseModel):
    show: Literal["needs", "missing", "low", "ok"] = Field(
        default="needs",
        description="The albums listed with this filter (and search); ok: upgrade covers "
        "that are fine (a cover is only replaced by a bigger one).",
    )
    rating_keys: list[int] | None = Field(
        default=None, max_length=10000, description="These albums instead (the ticked ones)."
    )
    q: str | None = Field(default=None, max_length=200)
    low_px: int = Field(
        default=600, description="Low resolution: under this many pixels (600, 1000 or 1500)."
    )
    sources: list[BestCoverSource] | None = Field(
        default=None,
        min_length=1,
        max_length=4,
        description="Where matches may come from; None: the user's preference.",
    )


class FanartJobIn(BaseModel):
    rating_keys: list[int] | None = Field(default=None, max_length=10000)
    status: Literal["none", "custom", "done", "all"] = Field(
        default="none", description="Without rating_keys: every artist with this status."
    )
    q: str | None = Field(
        default=None, max_length=200, description="Without rating_keys: names containing this."
    )


class TextJobIn(FanartJobIn):
    """Text logos for many artists: each artist's name, in one font and colour, or in one
    picked at random (per artist) from several."""

    fonts: list[str] = Field(min_length=1, max_length=40)
    colours: list[str] = Field(min_length=1, max_length=12)
    case: Literal["none", "upper", "lower"] = "none"

    @field_validator("colours")
    @classmethod
    def _colours(cls, value: list[str]) -> list[str]:
        for colour in value:
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
                raise ValueError(f"not a colour: {colour!r}")
        return value


class FolderSettingsIn(BaseModel):
    enabled: bool
    plex_prefix: str | None = Field(default=None, max_length=1000)
    local_prefix: str | None = Field(default=None, max_length=1000)


class FolderExample(BaseModel):
    artist: str
    local_folder: str | None
    exists: bool
    problem: str | None


class FolderSettingsOut(BaseModel):
    enabled: bool
    plex_prefix: str | None
    local_prefix: str | None
    plex_root: str | None = Field(description="The common start of Plex's music paths (a hint).")
    example: FolderExample | None
    checking: bool = Field(default=False, description="The worker is checking the mapping.")
    problem: str | None = Field(default=None, description="From the check: what's wrong.")


class ImportMatchOut(BaseModel):
    rating_key: int
    title: str
    thumb: str | None
    status: str | None


class ImportEntryOut(BaseModel):
    index: int
    artist_name: str
    mbid: str | None
    image: str = Field(description="Thumbnail URL of the pack's image.")
    match: ImportMatchOut | None
    matched_by: Literal["mbid", "name"] | None


class ImportPreviewOut(BaseModel):
    import_id: str
    entries: list[ImportEntryOut]
    matched: int
    total: int


class ImportItemIn(BaseModel):
    index: int = Field(ge=0)
    rating_key: int


class ImportApplyIn(BaseModel):
    items: list[ImportItemIn] = Field(min_length=1, max_length=20000)


class SkippedItemOut(BaseModel):
    rating_key: int
    name: str
    artist: str | None
    thumb: str | None
    skips: int
    plays: int = Field(description="Plays seen live by the session watcher.")


class SkipsOut(BaseModel):
    threshold: int = Field(description="Percent heard below which a play counts as skipped.")
    watching: bool = Field(description="Whether any plays have been seen live yet.")
    items: list[SkippedItemOut]


class SkipRateOut(BaseModel):
    threshold: int = Field(description="Percent heard below which a play counts as skipped.")
    watching: bool = Field(description="Whether any plays have been seen live yet.")
    skips: int
    plays: int = Field(description="Plex plays seen live by the session watcher in the period.")
    min_plays: int = Field(description="Plays an artist needs to be in `artists`.")
    artists: list[SkippedItemOut] = Field(description="Highest share of plays skipped first.")


# --- looking back (on this day, taste over time, rediscover) -----------------------------


class DayArtistOut(BaseModel):
    name: str
    listens: int
    rating_key: int | None = Field(description="The library artist, when one matches.")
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
    album_rating_key: int | None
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
    rating_key: int
    title: str
    artist: str | None
    album: str | None
    album_rating_key: int | None
    thumb: str | None
    rating: float | None
    plays: int
    last_played_at: dt.datetime | None
    hidden: bool = Field(description="Hidden from Rediscover (only listed when asked for).")
    artist_rating_key: int | None = Field(default=None, description="The album's artist.")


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


# --- releases (MusicBrainz) ----------------------------------------------------------------


class ReleaseOut(BaseModel):
    mbid: str = Field(description="MusicBrainz release group ID.")
    title: str
    kind: ReleaseKind
    first_release_date: str | None = Field(description='"2019", "2019-05" or "2019-05-21".')
    in_library: bool
    hidden: bool


class ReleaseArtistOut(BaseModel):
    rating_key: int
    name: str
    thumb: str | None


class NewReleaseOut(ReleaseOut):
    artist: ReleaseArtistOut
    upcoming: bool = Field(description="Not out yet.")


class NewReleasesOut(BaseModel):
    items: list[NewReleaseOut] = Field(description="Newest first; coming ones first of all.")
    following: int = Field(description="How many of your artists count as followed.")
    following_with_mbid: int = Field(
        description="Of those, the ones Plex has a MusicBrainz ID for (only they can be read)."
    )
    following_read: int = Field(
        description="Of those, the ones whose releases have been read from MusicBrainz so far."
    )
    settings: ReleaseSettings = Field(description="Your settings these were found with.")
    new_days: int = Field(description="Releases from this many days back count as new.")


class MissingArtistOut(ReleaseArtistOut):
    releases: list[ReleaseOut]


class ReleaseCoverageOut(BaseModel):
    artists: int = Field(description="Your library's artists.")
    with_mbid: int = Field(description="Those Plex has a MusicBrainz ID for.")
    checked: int = Field(description="Those whose releases have been read from MusicBrainz.")


class MissingReleasesOut(BaseModel):
    artists: list[MissingArtistOut]
    total_artists: int = Field(description="Artists with anything missing (all pages).")
    coverage: ReleaseCoverageOut


# --- smart playlists ---------------------------------------------------------------------

Schedule = Literal["manual", "daily", "weekly", "monthly"]


class SeedArtist(BaseModel):
    rating_key: int
    title: str
    thumb: str | None


class SeedTrack(BaseModel):
    rating_key: int
    title: str
    artist: str | None
    thumb: str | None
    duration_ms: int | None = None


class PlaylistSearchOut(BaseModel):
    artists: list[SeedArtist]
    tracks: list[SeedTrack]


class PlaylistSuggestionsOut(BaseModel):
    similar: list[SeedArtist] = Field(description="Plex's similar artists, in your library.")
    sonic_artists: list[SeedArtist] = Field(description="Sonically similar (Plex Pass analysis).")
    sonic_tracks: list[SeedTrack]


class PlaylistSong(BaseModel):
    rating_key: int
    title: str
    artist: str | None
    artist_key: int | None
    album: str | None
    thumb: str | None
    duration_ms: int | None
    rating: float | None
    album_key: int | None = None


class PlaylistSongsOut(BaseModel):
    """A saved playlist's songs, as last built into Plex, in its order."""

    songs: list[PlaylistSong]
    built: bool = Field(description="False until it's been built once.")


class PlaylistPreviewOut(BaseModel):
    matched: int = Field(description="Songs matching, before the limit.")
    count: int
    duration_ms: int
    artists: int
    top_artists: list[str]
    songs: list[PlaylistSong] = Field(description="Up to 100 of the songs, in playlist order.")


class PlaylistIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    definition: Definition
    display: dict[str, Any] = Field(default_factory=dict)
    schedule: Schedule = "manual"
    art: PlaylistArt = Field(
        default_factory=lambda: PlaylistArt(kind="preset"),
        description="Its image in Plex: the server's default preset unless said otherwise.",
    )


class PlaylistAddIn(BaseModel):
    rating_keys: list[int] = Field(min_length=1, max_length=500, description="Songs, in order.")


class PlaylistOut(BaseModel):
    id: int
    name: str
    description: str | None
    definition: dict[str, Any]
    display: dict[str, Any]
    schedule: Schedule
    plex_playlist_key: int | None
    status: Literal["new", "queued", "running", "ok", "error"]
    error: str | None
    last_result: dict[str, Any]
    last_built_at: dt.datetime | None
    next_run_at: dt.datetime | None
    created_at: dt.datetime
    exportable: bool = Field(description="Built at least once, so it can be exported as M3U.")
    art: PlaylistArt = Field(default_factory=PlaylistArt)


class PlaylistDetail(PlaylistOut):
    seed_artists: list[SeedArtist]
    seed_tracks: list[SeedTrack]


# --- listens map -------------------------------------------------------------------------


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


# --- previews and the intro game ---------------------------------------------------------


class PreviewOut(BaseModel):
    rating_key: int
    url: str = Field(description="The clip (AAC in MP4, 40 seconds).")
    start_ms: int = Field(description="Where the music starts in the clip (after silence).")
    quiet_intro: bool = Field(description="Silent or near-silent for 8 seconds or more.")


# --- the player (Play mode) ---------------------------------------------------------------


class QueueItemOut(BaseModel):
    """A song in a play queue, with what the player needs for fades and level matching."""

    item_id: int = Field(description="The item's id in the queue (a song can be in it twice).")
    rating_key: int
    colour: str | None = Field(
        default=None, description="Its album cover's main colour (#rrggbb), when worked out."
    )
    cover_of: CoverOf | None = Field(
        default=None, description="A cover (Cover songs): whose song it is."
    )
    title: str
    artist: str | None
    album: str | None
    album_rating_key: int | None
    artist_rating_key: int | None
    duration_ms: int | None
    thumb: str | None
    user_rating: float | None = Field(default=None, description="0-10, as Plex has it.")
    codec: str | None
    container: str | None
    bitrate: int | None = Field(description="kbps.")
    sampling_rate: int | None
    bit_depth: int | None
    loudness: float | None = Field(description="Integrated loudness, LUFS.")
    gain: float | None = Field(description="The gain to the reference level, dB.")
    peak: float | None
    album_gain: float | None = Field(
        default=None, description="Its album's gain to the reference level, dB (Plex's)."
    )
    album_peak: float | None = Field(default=None, description="Its album's peak (Plex's).")
    start_ramp: list[list[float]] = Field(
        description="The intro's level rising: (dB, seconds from the start) pairs."
    )
    end_ramp: list[list[float]] = Field(
        description="The ending's level falling: (dB, seconds back from the end) pairs."
    )


class QueueOut(BaseModel):
    queue_id: int
    version: int
    selected_item_id: int | None
    total: int
    shuffled: bool
    items: list[QueueItemOut] = Field(description="Part of the queue, in order.")


PLAYER_ID = r"^[A-Za-z0-9-]{8,64}$"
# A Plex mix's key (its tracks), as Plex gives it: a library path, with a query at most.
MIX_PATH = r"^/(library|playlists|hubs)/[A-Za-z0-9/_.,-]+(\?[A-Za-z0-9=&%_.,:-]*)?$"


class PlexMixOut(BaseModel):
    """One of Plex's own mixes for the library ("Mixes for you"), played as Plexamp plays it."""

    title: str
    key: str = Field(description="Its tracks, as Plex gives them (to play, or keep).")
    subtitle: str | None = None
    thumb: str | None = Field(default=None, description="Its picture (Plex's, often four covers).")
    covers: list[str] = Field(
        default_factory=list,
        description="Without a picture of its own: up to four covers of its albums, to show.",
    )


STATION_PATH = (
    r"^/library/sections/\d+/stations/[A-Za-z0-9_-]+(/\d+/[A-Za-z0-9-]+)?$"
    r"|^/library/metadata/\d+/station/[A-Za-z0-9_-]+$"
)


class AlbumNeighbourOut(BaseModel):
    """The artist's album before or after one, by release date (for autoplay)."""

    rating_key: int
    title: str
    year: int | None


class StationOut(BaseModel):
    """A radio station Plex offers for the library (started with kind "station")."""

    title: str
    station: str = Field(description="Its key, for starting it.")
    thumb: str | None


class LyricWordOut(BaseModel):
    time_ms: int
    text: str
    end_ms: int | None = Field(default=None, description="When it ends, when the file says.")


class LyricLineOut(BaseModel):
    time_ms: int | None = Field(description="When it's sung (None: untimed lyrics).")
    text: str
    words: list[LyricWordOut] = Field(description="Each word's time, when the file has them.")


class LevelsOut(BaseModel):
    """A song's loudness along it (for the progress curve): dB, evenly spaced from its start to
    its end; empty when Plex hasn't analysed it."""

    levels: list[float]


class LyricsOut(BaseModel):
    """A song's lyrics: timed by the word, by the line, plain, or none."""

    kind: Literal["word", "synced", "plain", "none"]
    lines: list[LyricLineOut]


class HubItemOut(BaseModel):
    kind: Literal["album", "artist", "track"]
    rating_key: int
    title: str
    subtitle: str | None
    thumb: str | None


class HubOut(BaseModel):
    """One of Plex's home hubs for the library (e.g. "music.recent.played")."""

    id: str = Field(description="Plex's hub identifier, without the library's number.")
    title: str
    items: list[HubItemOut]


class QueueCreate(BaseModel):
    """What to play: songs (in this order), an album, a playlist, an artist, a station, one
    of Plex's mixes, or a Plex collection."""

    kind: Literal["songs", "album", "playlist", "artist", "station", "mix", "collection"]
    rating_keys: list[int] = Field(default_factory=list, max_length=500)
    key: int | None = Field(default=None, description="The album, playlist, artist or collection.")
    station: str | None = Field(
        default=None, pattern=STATION_PATH, description="A station's key, as Plex gives it."
    )
    max_degrees: int | None = Field(
        default=None, ge=1, le=6, description="A station's degrees of separation."
    )
    mix: str | None = Field(
        default=None, pattern=MIX_PATH, max_length=500, description="A Plex mix's key."
    )
    shuffle: bool = False
    start_rating_key: int | None = Field(default=None, description="Start at this song.")


class QueueAdd(BaseModel):
    """Songs to put into the queue, kept in this order: after an item, or at the end."""

    rating_keys: list[int] = Field(min_length=1, max_length=100)
    after_item_id: int | None = Field(default=None, description="None: at the end.")


class QueueShuffle(BaseModel):
    shuffle: bool


class SessionSong(BaseModel):
    rating_key: int
    title: str = Field(max_length=500)
    artist: str | None = Field(default=None, max_length=500)
    thumb: str | None = Field(default=None, max_length=1000)


class SavedStation(BaseModel):
    """One of Plekstender's stations, as it was when its session was saved: what it plays,
    what it has played (oldest first: it goes on from there) and how long it had been on."""

    id: int | None = None
    name: str = Field(max_length=60)
    spec: StationSpec
    rules: StationRules
    played: list[int] = Field(default_factory=list, max_length=500)
    elapsed_s: int = Field(default=0, ge=0)


class SavedSessionIn(BaseModel):
    """What's playing, saved for later: the queue and the place in it, and the songs from the
    playing one on (what plays if Plex no longer has the queue); a station of Plekstender's,
    to carry on."""

    label: str | None = Field(default=None, max_length=500)
    source: QueueCreate | None = None
    queue_id: int
    item_id: int
    position: float = Field(ge=0)
    songs: list[SessionSong] = Field(min_length=1, max_length=100)
    station: SavedStation | None = None


class SavedSessionOut(SavedSessionIn):
    id: int
    created_at: dt.datetime
    expires_at: dt.datetime


class QueueMove(BaseModel):
    after_item_id: int | None = Field(description="None: to the start.")


class TimelineIn(BaseModel):
    """What the player is doing, for Plex (Now Playing, and counting the play)."""

    queue_id: int
    item_id: int
    rating_key: int
    queue_version: int = 1
    state: Literal["buffering", "playing", "paused", "stopped"]
    time_ms: int = Field(ge=0)
    duration_ms: int = Field(ge=0)


GameMode = Literal["track", "album", "artist"]


class GameRoundOut(BaseModel):
    playable: bool
    reason: str | None = Field(description="Why not: short-title, quiet-intro, no-file.")
    preview: PreviewOut | None = Field(description="The song to play for this round.")
    song_title: str | None = Field(default=None, description="Its title (a hint, late in a round).")


class GameSearchItem(BaseModel):
    rating_key: int
    kind: GameMode
    title: str
    subtitle: str | None = Field(description="The artist, for albums and songs.")
    thumb: str | None


class GameCheckIn(BaseModel):
    mode: GameMode
    target: int = Field(description="The item being guessed (song, album or artist).")
    guess: int
    guess_kind: GameMode | None = Field(
        default=None, description="What `guess` is, when not the mode's kind (an artist)."
    )


class GameCheckOut(BaseModel):
    correct: bool
    artist_correct: bool | None = Field(
        description="Song and album modes: whether the guess is by the right artist."
    )


class GamePlaylistIn(BaseModel):
    mode: GameMode
    target: int = Field(description="The card: its artist's most popular songs are added.")


class GamePlaylistOut(BaseModel):
    playlist: str
    added: list[str] = Field(description="Titles of the songs added.")
    already: int = Field(description="Songs that were in the playlist already.")


class GameResultIn(BaseModel):
    mode: GameMode
    correct: bool
    points: int = Field(ge=0, le=100)
    streak: int = Field(ge=0, le=100_000)


class GameStatsOut(BaseModel):
    mode: GameMode
    rounds: int
    correct: int
    points: int
    best_streak: int


# --- your ratings ------------------------------------------------------------------------


class RatedItemOut(BaseModel):
    rating_key: int
    kind: Literal["track", "album", "artist"]
    title: str
    subtitle: str | None = Field(description="Songs: artist · album; albums: artist.")
    thumb: str | None
    user_rating: float
    rated_at: dt.datetime | None = Field(description="When it was last rated (Plex or here).")
    link_key: int | None = Field(description="The album (songs, albums) or artist to link to.")
    undo_to: float | None = Field(
        default=None, description="The rating an undo would put back (None: unrated)."
    )
    undoable: bool = Field(
        default=False,
        description="Rated here, and not changed since (ratings set in Plex have no undo).",
    )


class RatedPage(BaseModel):
    items: list[RatedItemOut]
    total: int


class LeaderboardRow(BaseModel):
    user_id: int
    username: str
    thumb_url: str | None
    you: bool
    points: int
    rounds: int
    correct: int
    best_streak: int
    last_score: int | None = Field(
        description="Points in the latest game (rounds without a 30-minute break)."
    )
    last_rounds: int | None = Field(description="Rounds in the latest game.")
    last_played_at: dt.datetime | None


# --- music files (tag editor) --------------------------------------------------------------


class FileScanOut(BaseModel):
    id: int
    status: Literal["queued", "running", "succeeded", "failed"]
    progress: dict[str, Any]
    stats: dict[str, Any]
    error: str | None
    created_at: dt.datetime
    finished_at: dt.datetime | None
    stop_requested: Literal["stop", "cancel"] | None = Field(
        default=None, description="Asked to stop (or cancel): it does so at its next item."
    )


class FilesSummaryOut(BaseModel):
    mapped: bool = Field(description="The music folder is mapped (Settings → Music files).")
    tag_editing: bool = Field(default=False, description="Tags may be edited (owner's choice).")
    files: int
    matched: int = Field(description="Files that are a Plex track.")
    errors: int = Field(description="Files whose tags couldn't be read.")
    active: FileScanOut | None
    last: FileScanOut | None


class TrackFileOut(BaseModel):
    rating_key: int
    file_id: int | None = Field(default=None, description="The music file, for edits.")
    disc: int | None
    number: int | None
    plex: dict[str, Any] = Field(description="Plex's values, in the same fields as `tags`.")
    file: str | None = Field(description="The file, relative to the music folder.")
    format: str | None
    duration_ms: int | None
    has_cover: bool
    tags: dict[str, Any]
    error: str | None
    differences: list[str] = Field(description="Fields where the file and Plex disagree.")


class AlbumFilesOut(BaseModel):
    scanned: bool = Field(description="The music folder has been scanned.")
    tracks: list[TrackFileOut]


TagValue = str | list[str] | None


class TagEditChange(BaseModel):
    file_id: int
    field: Literal[
        "title", "artist", "album", "albumartist", "date", "genre",
        "tracknumber", "discnumber", "composer", "originaldate", "releasecountry",
        "label", "catalognumber", "barcode", "musicbrainz_albumid",
        "musicbrainz_releasegroupid", "musicbrainz_albumartistid",
    ]  # fmt: skip
    value: TagValue = Field(description="New value; a list for genre; null removes the tag.")


class TagEditIn(BaseModel):
    description: str | None = Field(default=None, max_length=200)
    changes: list[TagEditChange] = Field(min_length=1, max_length=5000)


class TagChangeOut(BaseModel):
    id: int
    file_id: int | None
    path: str
    rating_key: int | None
    field: str
    old_value: TagValue
    new_value: TagValue
    status: Literal["pending", "applied", "conflict", "failed"]
    error: str | None
    undoes_id: int | None
    undone: bool = Field(description="An applied undo put this change back.")


class DupeFileOut(BaseModel):
    file_id: int
    path: str
    format: str | None
    size: int
    duration_ms: int | None
    kbps: int | None = Field(description="Average bitrate.")
    rating_key: int | None = Field(description="The Plex track, if Plex has it.")
    title: str | None
    artist: str | None
    album: str | None
    sidecars: list[str] = Field(description="Lyrics files next to it (moved with it).")
    keep: bool = Field(description="The suggested copy to keep.")


class DupeGroupOut(BaseModel):
    confirmed: bool = Field(description="Compared by sound: they're the same recording.")
    similarity: float | None = Field(description="How alike the least alike pair sounds (0-1).")
    files: list[DupeFileOut]


class DuplicatesOut(BaseModel):
    job: FileScanOut
    groups: list[DupeGroupOut]
    total_groups: int
    files: int = Field(description="Files checked.")
    fingerprint_error: str | None = Field(description="Why files couldn't be compared by sound.")
    applied_set_id: int | None


class DuplicatesApplyIn(BaseModel):
    remove: list[int] = Field(min_length=1, max_length=5000, description="Files to take out.")


class LyricsApplyIn(BaseModel):
    sidecar: bool = Field(default=True, description="A .lrc (synced) or .txt next to each song.")
    lyricsfile: bool = Field(default=False, description="A .lyricsfile.yaml next to each song.")
    embedded: bool = Field(default=False, description="The plain lyrics in each song's tags.")
    overwrite: bool = Field(default=False, description="Replace lyrics the files already have.")


class LyricsLookupIn(BaseModel):
    albums: list[int] = Field(
        default_factory=list, max_length=1000, description="These albums; none: the library."
    )
    mode: Literal["new", "missing", "unsynced", "all"] | None = Field(
        default=None,
        description="new: songs not looked up before; missing: songs without lyrics; "
        "unsynced: songs without synced lyrics; all: every song. Left out: from `again`.",
    )
    again: bool = Field(default=False, description="Old form of mode=all (False: mode=new).")
    write: LyricsApplyIn | None = Field(
        default=None,
        description="Write lyrics as they're found (one edit), instead of after the lookup.",
    )


class LyricsSampleOut(BaseModel):
    path: str
    status: str
    lrc: bool = Field(description="A .lrc (synced lyrics) is written next to it.")
    txt: bool = Field(description="A .txt (plain lyrics) is written next to it.")
    lyricsfile: bool = Field(description="A .lyricsfile.yaml is written next to it.")
    word_synced: bool = Field(description="The lyrics found time each word.")
    lyrics: bool = Field(description="The lyrics are written into its tags.")
    had_lyrics: bool = Field(description="It had lyrics already (replaced when overwriting).")
    preview: str | None = Field(description="The start of the lyrics.")


class LyricsPlanOut(BaseModel):
    job: FileScanOut
    files: int = Field(description="Files the job covers.")
    looked_up: int
    synced: int
    word_synced: int = Field(description="Of the synced ones, those timed word by word.")
    plain: int = Field(description="Found without times.")
    instrumental: int
    none: int = Field(description="LRCLIB has nothing for them.")
    untagged: int = Field(description="No artist or title to look up.")
    errors: int
    had_lyrics: int = Field(description="Files that already had lyrics somewhere.")
    lrc: int = Field(description=".lrc files that writing would make or replace.")
    txt: int
    lyricsfile: int = Field(description=".lyricsfile.yaml files writing would make or replace.")
    lyrics: int = Field(description="Files whose tags would get lyrics.")
    songs: int = Field(description="Files that writing would change.")
    sample: list[LyricsSampleOut] = Field(description="The first 100 of them.")
    applied_set_id: int | None


class JobStopIn(BaseModel):
    cancel: bool = Field(
        default=False,
        description="Also take back what it did, where that's possible (else it's kept).",
    )


class JobStopOut(BaseModel):
    status: str
    error: str | None
    stop_requested: Literal["stop", "cancel"] | None


class LyricsStopIn(BaseModel):
    cancel: bool = Field(
        default=False, description="Throw away the lyrics it found (else they're kept)."
    )
    undo: bool = Field(
        default=True, description="When cancelling: take out the lyrics it wrote too."
    )


class LyricsCoverageOut(BaseModel):
    files: int = Field(description="Music files in the folder.")
    word: int = Field(description="With lyrics timed word by word.")
    synced: int = Field(description="With lyrics timed line by line.")
    plain: int = Field(description="With lyrics without times.")
    instrumental: int = Field(description="Marked as instrumental (a Lyricsfile says so).")
    none: int = Field(description="Without lyrics.")
    unchecked: int = Field(description="Not looked at since lyrics were counted (scan again).")


class TagChangeSetOut(BaseModel):
    id: int
    kind: Literal["edit", "undo"]
    description: str
    status: Literal["queued", "running", "applied", "partial", "failed"]
    error: str | None
    user: str | None
    created_at: dt.datetime
    applied_at: dt.datetime | None
    total: int = Field(default=0, description="All its changes.")
    counts: dict[str, int] = Field(
        default_factory=dict, description="Changes per status (pending, applied, ...)."
    )
    undoable: int = Field(default=0, description="Written changes not undone yet.")
    changes: list[TagChangeOut] = Field(description="The first 200 (big edits are listed in part).")
    stop_requested: Literal["stop", "cancel"] | None = Field(
        default=None, description="Asked to stop (or cancel): it does so at its next item."
    )


class TagUndoIn(BaseModel):
    change_ids: list[int] = Field(default_factory=list, max_length=5000)
    set_id: int | None = Field(default=None, description="Undo all of an edit (any size).")


SyncField = Literal[
    "title", "artist", "album", "albumartist", "tracknumber", "discnumber", "date", "genre",
    "rating",
]  # fmt: skip


class PlexSyncIn(BaseModel):
    scope: Literal["library", "artist", "album"]
    key: int | None = Field(default=None, description="The artist or album.")
    fields: list[SyncField] = Field(
        default_factory=lambda: [f for f in get_args(SyncField) if f != "rating"],
        min_length=1,
        description='Your ratings are only written when asked for ("rating").',
    )
    description: str | None = Field(default=None, max_length=200)


class PlexSyncSample(BaseModel):
    path: str
    field: str
    old_unknown: bool = Field(
        default=False, description="The file was scanned before this field was read."
    )
    old_value: TagValue
    new_value: TagValue


class PlexSyncPreviewOut(BaseModel):
    files: int = Field(description="Files that would change.")
    changes: int
    by_field: dict[str, int]
    samples: list[PlexSyncSample] = Field(description="The first 100 changes.")


MbField = Literal[
    "title", "artist", "album", "albumartist", "tracknumber", "discnumber", "date",
    "originaldate", "genre", "releasecountry", "musicbrainz_trackid", "musicbrainz_releasetrackid",
    "musicbrainz_albumid", "musicbrainz_artistid", "musicbrainz_albumartistid",
    "musicbrainz_releasegroupid",
]  # fmt: skip


class MbReleaseSummary(BaseModel):
    id: str
    score: int = Field(description="MusicBrainz's search score (0-100).")
    title: str
    artist: str
    date: str | None
    country: str | None
    formats: str = Field(description="The media: CD, two CDs, Digital Media...")
    track_count: int
    label: str | None
    catalog_number: str | None
    type: str | None = Field(description='"Album", "Album + Live"...')
    status: str | None
    disambiguation: str | None
    barcode: str | None


class MbTrackOut(BaseModel):
    id: str
    disc: int
    position: int
    title: str
    artist: str
    length_ms: int | None


class MbApplyIn(BaseModel):
    release_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    mapping: dict[int, str | None] | None = Field(
        default=None,
        description="File id -> release track id (None: leave the file alone). "
        "Left out: matched automatically.",
    )
    fields: list[MbField] = Field(default_factory=lambda: list(get_args(MbField)), min_length=1)


class MbFieldChange(BaseModel):
    field: str
    old_unknown: bool = Field(
        default=False, description="The file was scanned before this field was read."
    )
    old_value: TagValue
    new_value: TagValue


class MbFileOut(BaseModel):
    file_id: int
    path: str
    disc: int | None
    track: int | None
    title: str | None
    duration_ms: int | None
    track_id: str | None = Field(description="The release track it's matched to.")
    changes: list[MbFieldChange]


class MbPreviewOut(BaseModel):
    release: MbReleaseSummary
    tracks: list[MbTrackOut]
    files: list[MbFileOut]
    changes: int


UnknownKind = Literal["missing", "unmatched", "no_mbid"]


class IdentifyIn(BaseModel):
    kind: UnknownKind | None = Field(default=None, description="Every file of this kind...")
    file_ids: list[int] = Field(default_factory=list, max_length=5000, description="...or these.")
    album_key: int | None = Field(default=None, description="...or an album's files.")
    again: bool = Field(default=False, description="Look up files identified before again.")


class IdentifyStatusOut(BaseModel):
    configured: bool = Field(description="An AcoustID key is set.")
    active: FileScanOut | None
    last: FileScanOut | None


class IdentityRelease(BaseModel):
    id: str
    title: str
    artist: str
    date: str | None
    country: str | None
    format: str | None
    disc: int
    discs: int
    track_count: int
    position: int
    track_id: str | None


class IdentityRecording(BaseModel):
    id: str
    title: str
    artist: str
    duration: int | None = Field(description="Seconds.")
    releases: list[IdentityRelease]

    @field_validator("duration", mode="before")
    @classmethod
    def _whole_seconds(cls, value: object) -> object:
        """AcoustID gives some lengths with a fraction (133.426); results kept from before
        rounding was added still have them."""
        return round(value) if isinstance(value, float) else value


class IdentityResult(BaseModel):
    acoustid: str | None
    score: float = Field(description="How alike it sounds, 0-1.")
    recordings: list[IdentityRecording]


class IdentityChoice(BaseModel):
    file_id: int
    recording_id: str
    track_id: str | None = Field(default=None, description="A release track; none: song only.")


class UnknownFileOut(BaseModel):
    file_id: int
    path: str
    in_plex: bool
    duration_ms: int | None
    tags: dict[str, Any]
    status: Literal["new", "identified", "no_match", "error"]
    error: str | None
    results: list[IdentityResult]
    suggestion: IdentityChoice | None


class UnknownFolder(BaseModel):
    folder: str = Field(description="Relative to the music folder; '' for files right in it.")
    files: int


class UnknownFilesOut(BaseModel):
    total: int
    folders: list[UnknownFolder] = Field(
        default_factory=list, description="The folders the files are in, by path, with how many."
    )
    files: list[UnknownFileOut] = Field(
        description="The first 200 (in the folder asked for, when one was)."
    )


class IdentifyApplyIn(BaseModel):
    choices: list[IdentityChoice] = Field(min_length=1, max_length=5000)
    fields: list[MbField] = Field(default_factory=lambda: list(get_args(MbField)), min_length=1)


class IdentifyFileChanges(BaseModel):
    file_id: int
    path: str
    changes: list[MbFieldChange]


class IdentifyPreviewOut(BaseModel):
    files: list[IdentifyFileChanges]
    changes: int


class RenameIn(BaseModel):
    scope: Literal["album", "artist"]
    key: int
    template: str = Field(min_length=1, max_length=300)


class RenameMove(BaseModel):
    kind: Literal["song", "sidecar", "folder"] = Field(
        description="A song, a file named like a song (lyrics), or a folder's other files."
    )
    source: str
    target: str


class RenameSkip(BaseModel):
    path: str
    target: str | None
    reason: str


class RenamePlanOut(BaseModel):
    job: FileScanOut
    template: str | None
    songs: int = Field(description="Songs the template was applied to.")
    unchanged: int = Field(description="Songs already where the template puts them.")
    moves: list[RenameMove]
    skipped: list[RenameSkip]
    applied_set_id: int | None = Field(description="The edit that made these moves, once made.")


class NfoOut(BaseModel):
    path: str
    kind: Literal["artist", "album"]
    data: dict[str, Any] = Field(
        description="album: title, artist, year, release_date, label, type, review, "
        "musicbrainz_albumid, musicbrainz_releasegroupid, genres, styles, moods, themes. "
        "artist: name, sort_name, type, gender, disambiguation, born, died, years_active, "
        "biography, musicbrainz_artistid, genres, styles, moods, themes."
    )
    error: str | None
    file_release_ids: list[str] = Field(
        default_factory=list, description="Album: the MusicBrainz release IDs in its files."
    )
    plex_mbid: str | None = Field(default=None, description="Artist: Plex's MusicBrainz ID.")


class FolderImageOut(BaseModel):
    path: str
    kind: Literal["cover", "artist"]
    sha1: str | None
    width: int | None
    height: int | None
    size: int
    error: str | None


class EmbeddedCoverOut(BaseModel):
    sha1: str
    mime: str
    bytes: int
    width: int | None
    height: int | None
    files: int = Field(description="Songs with this cover.")
    oversized: bool = Field(description="Bigger than players cope with well.")


class AlbumArtworkOut(BaseModel):
    songs: int = Field(description="The album's songs with a file.")
    without_cover: int
    covers: list[EmbeddedCoverOut] = Field(description="Embedded covers, most songs first.")
    folder_images: list[FolderImageOut]
    folder: str | None = Field(description="The album's folder (where cover.jpg goes).")
    plex_poster: bool


class EmbedCoverIn(BaseModel):
    source: Literal["folder", "plex"]
    path: str | None = Field(default=None, description="The folder image (source folder).")
    max_px: int = Field(default=1000, ge=300, le=3000)


class FolderCoverIn(BaseModel):
    source: Literal["embedded", "plex"]
    sha1: str | None = Field(default=None, description="Which embedded cover (source embedded).")
    name: Literal["cover.jpg", "folder.jpg"] = "cover.jpg"


class ArtworkSummaryOut(BaseModel):
    songs: int
    without_cover: int
    oversized: int = Field(description="Embedded covers over 1000 px or about 1 MB.")
    folders_without_cover: int = Field(description="Folders with songs and no cover image.")


class ShrinkCoversIn(BaseModel):
    max_px: int = Field(default=1000, ge=300, le=3000)


class TagSettingsIn(BaseModel):
    tag_editing: bool


# --- live ----------------------------------------------------------------------------------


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
    server_id: int | None = None
    rating_key: int | None = None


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
        default=None, description="When Plekstender first found it (any source)."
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
    calls: int = Field(description="Requests Plekstender sent this month.")
    cap: int = Field(description="Plekstender stops at this many requests a month.")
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
    calls: int = Field(description="Requests Plekstender sent today (UTC).")
    cap: int = Field(description="Plekstender stops at this many requests a day.")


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
    renewed_at: dt.datetime | None = Field(description="When Plekstender last renewed them.")
    error: str | None = Field(description="Why renewing failed, the last time.")
    day: str
    calls: int = Field(description="Requests Plekstender sent today (UTC).")
    cap: int
    limit: int | None = Field(description="Data Thistle's monthly limit, as it last said.")
    remaining: int | None
    resets_at: dt.datetime | None


# --- gigs (the ones the user went to) -------------------------------------------------------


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


class PlaylistImportMatch(BaseModel):
    rating_key: int
    title: str
    artist: str | None
    album: str | None
    duration_ms: int | None
    how: Literal["exact", "title"] = Field(
        description="exact: title and artist; title: only a lone same-title song of that length."
    )


class PlaylistImportSong(BaseModel):
    index: int
    title: str
    artist: str
    album: str | None
    duration_ms: int | None
    match: PlaylistImportMatch | None


class PlaylistImportPreviewOut(BaseModel):
    name: str | None
    total: int
    matched: int
    songs: list[PlaylistImportSong]


class PlaylistImportIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    rating_keys: list[int] = Field(min_length=1, max_length=5000)


class PlexPlaylistOut(BaseModel):
    """One of your playlists in Plex that Plekstender didn't make (made in Plex, Plexamp, or
    imported from a file or a link)."""

    key: int
    title: str
    summary: str | None = None
    smart: bool = Field(description="A smart playlist: Plex keeps it up to date.")
    tracks: int
    duration_ms: int | None = None
    picture: str | None = Field(default=None, description="Its image's path in Plex.")


class PlaylistImportOut(BaseModel):
    plex_playlist_key: int
    songs: int


class SpotifyAppIn(BaseModel):
    client_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{20,64}$")
    client_secret: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{20,64}$")


class SpotifyAppOut(BaseModel):
    configured: bool
    source: Literal["settings", "environment"] | None
    client_id: str | None = Field(description="Not secret: shown so the app can be recognised.")


class SpotifyImportIn(BaseModel):
    """A playlist's link (Spotify or Tidal)."""

    url: str = Field(min_length=10, max_length=500)


class ConnectionStatus(BaseModel):
    name: str
    group: Literal["yours", "instance"]
    state: Literal["ok", "warning", "error", "off"] = Field(
        description="off: not set up; warning: working, but look (nearly at a limit)."
    )
    subtitle: str | None = Field(
        default=None, description="Which one: the server's, account's or calendar's name."
    )
    detail: str | None = None
    usage: float | None = Field(
        default=None, description="Share of a request limit used (0-1), for admins."
    )
    link: str | None = Field(default=None, description="Where it's set up or fixed.")


class AlbumIssues(BaseModel):
    """An album with scanned files, and how many of them need a look, per kind."""

    rating_key: int
    title: str
    year: int | None
    thumb: str | None
    artist_rating_key: int | None
    artist_title: str | None
    files: int
    differs: int = Field(description="Files whose tags differ from Plex's metadata.")
    differing_fields: list[str] = Field(description="Which fields differ, in any file.")
    no_mbid: int = Field(description="Files without a MusicBrainz release ID.")
    missing: int = Field(description="Files without a title, artist, album or track number.")
    errors: int = Field(description="Files whose tags couldn't be read.")
    skipped_at: dt.datetime | None = Field(
        default=None, description="When you last skipped it in a MusicBrainz lookup."
    )


class AlbumIssuesPage(BaseModel):
    items: list[AlbumIssues]
    total: int
    offset: int
    limit: int
    albums: int = Field(description="Albums with scanned files.")
    counts: dict[str, int] = Field(description="Albums with each kind of issue (and any).")
    not_in_plex: int = Field(description="Readable files that aren't a Plex track.")
    skipped_hidden: int = Field(
        default=0, description="Albums with this filter left out as skipped lately."
    )


class MbBestOut(BaseModel):
    """MusicBrainz's most likely release for an album's files."""

    release: MbReleaseSummary | None
    source: Literal["tags", "sound", "search"] | None = Field(
        description="Found by the release ID in the files, by sound, or by searching."
    )
    files: int
    matched: int = Field(description="Files matched to one of the release's tracks.")
    changes: int = Field(description="Tags that writing it would change.")
    clear: bool = Field(description="Sure enough to accept with the other clear matches.")
    note: str | None = Field(description="Why it isn't a clear match.")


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
    sized: int = Field(description="Songs whose file size is known (Plex's, or the scan's).")


class LibraryStatsOut(BaseModel):
    artists: int
    albums: int
    tracks: int
    growth: list[GrowthPoint] = Field(
        description="Running totals at the end of each month, by when items were added to Plex."
    )
    decades: list[DecadeCount]
    undated_albums: int


class ReleasedAlbum(BaseModel):
    rating_key: int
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
    rating_key: int
    title: str
    thumb: str | None
    artist_title: str | None
    hex: str


class RecentItem(BaseModel):
    """An album or artist recently added to Plex."""

    rating_key: int
    title: str
    subtitle: str | None = Field(description="Albums: the artist.")
    thumb: str | None
    added_at: dt.datetime | None


class RewindItem(BaseModel):
    name: str
    artist: str | None
    listens: int
    listening_ms: int
    rating_key: int | None = Field(description="Library artist or album (songs: the album).")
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
    app_seconds: int | None = Field(description="Time in Plekstender (recorded since Nov 2026).")


class AppTimeIn(BaseModel):
    seconds: int = Field(ge=1, le=120, description="Time in use since the last report.")


class NotificationOut(BaseModel):
    id: int
    level: Literal["warning", "error", "info"] = Field(
        description="warning / error: something needs a look; info: news (new gigs)."
    )
    title: str
    detail: str | None
    link: str | None
    instance: bool = Field(description="About this Plekstender (for admins), not just you.")
    first_at: dt.datetime
    updated_at: dt.datetime
    resolved_at: dt.datetime | None = Field(description="Fixed (it went away by itself).")
    read: bool


class NotificationsOut(BaseModel):
    items: list[NotificationOut]
    unread: int


class NotificationsReadIn(BaseModel):
    ids: list[int] | None = Field(default=None, description="Left out: all of them.")


class ProfileServer(BaseModel):
    name: str
    is_owner: bool


class ProfileOut(BaseModel):
    username: str
    email: str | None
    thumb_url: str | None
    is_admin: bool
    joined_at: dt.datetime
    servers: list[ProfileServer]
    scrobbles: int
    first_listen_at: dt.datetime | None
    ratings: int
    gigs: int


class AchievementOut(BaseModel):
    id: str
    name: str
    group: Literal["library", "rating", "game", "gigs", "connections", "listening"]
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


class SuggestionSourceOut(BaseModel):
    name: str
    rating_key: int


class SuggestionArtOut(BaseModel):
    """fanart.tv artwork of a top suggestion (kept by Plekstender): where to load each."""

    background: str | None
    banner: str | None
    logo: str | None


class ArtistSuggestionOut(BaseModel):
    key: str
    name: str
    similar_to: int = Field(description="Library artists Plex names it as similar to.")
    sources: list[SuggestionSourceOut] = Field(description="Some of them, most played first.")
    listens: int = Field(description="Your listens to it (scrobbles count too).")
    art: SuggestionArtOut | None = Field(
        default=None, description="The top suggestions' artwork, once looked up (if any)."
    )


class ArtistSuggestionsOut(BaseModel):
    items: list[ArtistSuggestionOut]
    total: int
    hidden: int = Field(description="How many you've hidden.")


class HideSuggestionIn(BaseModel):
    key: str = Field(max_length=300)
    name: str = Field(max_length=255)


# --- Lidarr -------------------------------------------------------------------------------

LidarrAccess = Literal["admins", "everyone"]


class LidarrAdminOut(BaseModel):
    configured: bool
    url: str | None = None
    root_folder: str | None = None
    quality_profile_id: int | None = None
    metadata_profile_id: int | None = None
    access: LidarrAccess = "admins"


class LidarrCheckIn(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    api_key: str | None = Field(
        default=None, max_length=100, description="Left out: the saved one."
    )


class LidarrFolderOut(BaseModel):
    path: str
    free_space: int | None = None


class LidarrProfileOut(BaseModel):
    id: int
    name: str


class LidarrOptionsOut(BaseModel):
    """What the Lidarr at that address offers, to choose from."""

    version: str
    root_folders: list[LidarrFolderOut]
    quality_profiles: list[LidarrProfileOut]
    metadata_profiles: list[LidarrProfileOut]


class LidarrIn(LidarrCheckIn):
    root_folder: str = Field(min_length=1, max_length=500)
    quality_profile_id: int
    metadata_profile_id: int
    access: LidarrAccess = "admins"


class LidarrStatusOut(BaseModel):
    available: bool = Field(description="Lidarr is connected and you may use it.")


LidarrAlbumState = Literal["absent", "monitored", "unmonitored", "downloaded"]


class LidarrStatesIn(BaseModel):
    mbids: list[str] = Field(max_length=300, description="Release group MBIDs.")


class LidarrAlbumIn(BaseModel):
    mbid: str = Field(pattern=r"^[0-9a-f-]{36}$", description="The release group's MBID.")
    search: bool = Field(
        default=False,
        description="Have Lidarr search its indexers and download the best now (else it's "
        "only monitored: grabbed when it turns up, or chosen by hand).",
    )


class LidarrAlbumOut(BaseModel):
    id: int
    title: str
    state: LidarrAlbumState


class LidarrReleaseOut(BaseModel):
    guid: str
    indexer_id: int
    indexer: str | None
    title: str
    size: int | None
    quality: str | None
    protocol: str | None = Field(description="torrent or usenet.")
    seeders: int | None
    leechers: int | None
    age_days: int | None
    approved: bool = Field(description="Lidarr would take it (its profile allows it).")
    rejections: list[str]


class LidarrGrabIn(BaseModel):
    guid: str = Field(min_length=1, max_length=2000)
    indexer_id: int


class LidarrArtistOut(BaseModel):
    mbid: str
    name: str
    disambiguation: str | None
    kind: str | None = Field(description="Group, Person, ... as MusicBrainz says.")
    overview: str | None = Field(description="The start of Lidarr's biography.")
    in_lidarr: bool


class LidarrArtistIn(BaseModel):
    mbid: str = Field(pattern=r"^[0-9a-f-]{36}$")
    monitor: Literal["none", "future", "latest", "all"] = Field(
        default="future",
        description="Which albums Lidarr gets: none yet, new ones, the latest and new ones, "
        "or all.",
    )
    search: bool = Field(default=False, description="Look for the monitored albums now.")


class LidarrArtistAddedOut(BaseModel):
    id: int
    name: str


class GigShowPlaylistOut(BaseModel):
    playlist_id: int | None = Field(description="None: none of the setlists' songs were found.")
    songs: int
    missing: int = Field(description="Setlist songs not in the library.")


class ArtistNeighbourOut(BaseModel):
    rating_key: int
    title: str


class ArtistNeighboursOut(BaseModel):
    """The artists before and after one, in the library's order by name."""

    previous: ArtistNeighbourOut | None
    next: ArtistNeighbourOut | None


class SkipAlbumsIn(BaseModel):
    album_keys: list[int] = Field(min_length=1, max_length=500)


# --- Jobs (Settings → Jobs) -----------------------------------------------------------------


class JobWaitingOut(BaseModel):
    what: str = Field(description="The job ahead of it, or why it hasn't started.")
    since: dt.datetime | None = Field(description="When that job started.")


class JobOut(BaseModel):
    kind: Literal["sync", "artwork", "files", "edits", "imports"]
    id: int
    what: str
    subkind: str | None = Field(description="scan, identify, lyrics, fanart, lastfm...")
    status: str = Field(description="queued, running, succeeded, failed, applied, partial...")
    server_id: int | None
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None
    progress: dict[str, Any]
    error: str | None
    stop_requested: str | None
    stoppable: bool = Field(description="Can be stopped from the jobs page.")
    waiting_for: JobWaitingOut | None


class JobsOut(BaseModel):
    active: list[JobOut] = Field(description="Running, then waiting (oldest first).")
    finished: list[JobOut] = Field(description="The latest finished, newest first.")


# --- automatic actions for new music ---------------------------------------------------------


class NewMusicLyricsWrite(BaseModel):
    sidecar: bool = Field(default=True, description="A .lrc (synced) or .txt next to each song.")
    lyricsfile: bool = Field(default=False, description="A .lyricsfile.yaml next to each song.")
    embedded: bool = Field(default=False, description="The plain lyrics in each song's tags.")
    overwrite: bool = Field(default=False, description="Replace lyrics the files already have.")


class NewMusicIn(BaseModel):
    logos: bool = Field(description="fanart.tv's most liked logo for new artists.")
    covers: bool = Field(description="The best cover match for new albums.")
    lyrics: bool = Field(description="Look up lyrics for new albums' songs.")
    lyrics_write: NewMusicLyricsWrite | None = Field(
        default=None,
        description="Where found lyrics are written (tag editing on); none: only looked up.",
    )


class NewMusicOut(NewMusicIn):
    since: dt.datetime | None = Field(description="Added to Plex after this counts as new.")
    fanart_ready: bool = Field(description="fanart.tv has an API key (logos need one).")
    folder_ready: bool = Field(description="The music folder is set up (lyrics need it).")
    tag_editing: bool = Field(description="Tag editing is on (writing lyrics needs it).")


class BandMemberOut(BaseModel):
    mbid: str
    name: str
    instruments: list[str] = Field(description="What they play, as MusicBrainz says.")
    begin: str | None = Field(description="When they joined: a year, or a date.")
    end: str | None = Field(description="When they left; None while they're in the band.")
    current: bool
    founder: bool
    rating_key: int | None = Field(description="Their own artist page in the library, if any.")
    bio: str | None = Field(description="The start of their English Wikipedia article.")
    page_url: str | None = Field(description="That article.")
    photo: str | None = Field(description="Their photo (from Wikimedia Commons): an API path.")
    photo_page: str | None = Field(description="The photo's page on Wikimedia Commons (credit).")


class BandMembersOut(BaseModel):
    status: Literal["none", "looking", "done"] = Field(
        description="none: not a band, or not on MusicBrainz; looking: the worker is on it."
    )
    members: list[BandMemberOut] = Field(description="Current members first.")


class TailscaleOut(BaseModel):
    available: bool = Field(description="Tailscale's container is there (the compose profile).")
    state: str | None = Field(description="NeedsLogin, Running, Stopped...")
    url: str | None = Field(description="Plekstender's address on the tailnet.")
    login_url: str | None = Field(description="Where to sign the container in to Tailscale.")
    https: bool = Field(description="The tailnet gives it HTTPS certificates.")
    funnel_allowed: bool = Field(description="The tailnet's policy lets it use Funnel.")
    serve: bool = Field(description="Plekstender is served on the tailnet (HTTPS).")
    funnel: bool = Field(description="...and on the internet (Funnel).")
    disconnected: bool = Field(
        default=False, description="An admin disconnected it (still signed in; kept so)."
    )
    error: str | None = None


class TailscaleIn(BaseModel):
    serve: bool
    funnel: bool = False


class TracklistTrack(BaseModel):
    rating_key: int
    title: str
    duration_ms: int | None
    disc: int | None
    number: int | None


class AlbumTracklist(BaseModel):
    rating_key: int
    studio: str | None = Field(default=None, description="The record label, as Plex has it.")
    tracks: list[TracklistTrack]


class TracklistsOut(BaseModel):
    """Albums' track lists, for the backs of the sleeves in the crate."""

    albums: list[AlbumTracklist]


# --- public links -------------------------------------------------------------------------


class SharingAddress(BaseModel):
    url: str
    source: str = Field(description="APP_URL, Tailscale or EXTRA_ORIGINS.")
    https: bool = Field(description="Links work here (https only).")


class SharingOut(BaseModel):
    """Public links: whether they're on, where they work, and the admin's settings."""

    enabled: bool
    can_enable: bool = Field(description="One of the app's addresses is https.")
    addresses: list[SharingAddress]
    address: str | None = Field(description="The address offered first.")
    expiry: Literal["never", "1", "7", "30"]
    bandwidth_mb: int | None
    quality: Quality = Field(description="The most a link sends; above it, converted.")


class MixLook(BaseModel):
    """How a mix tape or a CD looks: what's written on it, the note beside it (in one of the
    handwritings), its colours, and (a tape) how it sounds."""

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
    rating_key: int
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


class ShareLinkIn(BaseModel):
    """An album or a song (by its key); or a mix tape or a CD: made from a playlist (its id),
    with its songs (in order) and its look."""

    kind: Literal["album", "song", "tape", "cd"]
    rating_key: int = Field(
        description="The album or song; a mix's playlist (its id), or 0 for one made from scratch."
    )
    expiry: Literal["never", "1", "7", "30"] = "never"
    songs: list[int] | None = Field(default=None, min_length=1, max_length=500)
    look: MixLook | None = None
    picture: str | None = Field(
        default=None,
        max_length=MIX_PICTURE_MAX,
        description="A mix's picture (a playlist image, as a data: URL, from its preview).",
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


class PublicTrack(BaseModel):
    n: int = Field(description="Its place on the link (what plays it).")
    title: str
    artist: str | None
    duration_ms: int | None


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


# --- radio stations ----------------------------------------------------------------------


class StationSource(BaseModel):
    """Where a station plays from: the whole library, the songs you've forgotten, the ones you
    haven't heard for ten years, one of your playlists, or an artist, an album or a song (and
    the DJ goes on from there)."""

    kind: Literal["library", "rediscover", "unheard", "playlist", "artist", "album", "song"] = (
        "library"
    )
    ref: int | None = Field(
        default=None, description="The playlist's id, or the artist's, album's or song's key."
    )
    name: str | None = Field(default=None, max_length=300, description="What it is, in words.")


class LeftOut(BaseModel):
    """Something a station never plays: an artist (by key) or a genre, style or mood (a tag)."""

    kind: Literal["artist", "genre", "style", "mood"]
    key: int
    name: str = Field(max_length=300)


class StationRules(BaseModel):
    """For "a real radio": what's shown of the queue, and whether you can skip or go back."""

    queue: Literal["shown", "next", "hidden"] = "shown"
    skip: bool = True
    back: bool = True


StationDj = Literal["none", "bridge", "arc", "stretch", "gemini", "freeze", "contempo", "groupie"]
# A DJ for anything that plays (an album, a playlist, tracks): Plekstender's bridge, or one of
# the Plex DJs (as Plexamp has them). The energy arc needs a station: it picks by energy.
GuestDj = Literal["bridge", "stretch", "gemini", "freeze", "contempo", "groupie"]


class StationSpec(BaseModel):
    """What a station plays (all the radio engine needs: a draft can be tried as it is)."""

    source: StationSource = Field(default_factory=StationSource)
    dj: StationDj = Field(
        default="bridge",
        description=(
            "Plekstender's: none; bridge (an expanded DJ Stretch: 1-5 tracks that lead from "
            "one to the next when they're far apart, more varied than Stretch); arc (energy "
            "builds for half an hour, then winds down). The Plex DJs (as Plexamp has them): "
            "stretch (a sonic path to the next, further afield); gemini (the closest-sounding "
            "track after each); freeze (two more like each, holding the mood); contempo (one "
            "from the same era after each); groupie (another by the same artist after each)."
        ),
    )
    left_out: list[LeftOut] = Field(default_factory=list, max_length=100)
    dials: Dials = Field(default_factory=Dials)


class RadioStationIn(StationSpec):
    name: str = Field(min_length=1, max_length=60)
    picture: int = Field(default=0, ge=0, le=100_000, description="Which picture (a seed).")
    picture_preset: int | None = Field(
        default=None,
        description="Its picture's look: a playlist image preset (None: the server's default).",
    )
    picture_colours: (
        list[Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]] | None
    ) = Field(
        default=None,
        min_length=3,
        max_length=3,
        description="Its picture in colours of its own (the look's three, changed); None: the "
        "look's.",
    )
    rules: StationRules = Field(default_factory=StationRules)


class RadioStationOut(RadioStationIn):
    id: int
    ready_made: str | None = Field(
        default=None, description="One of the stations everyone starts with (its kind)."
    )


class RadioNextIn(BaseModel):
    """The next songs for a station: what it is, what it has played (oldest first, so the
    last is the song to go on from), and how long it has been on."""

    station: StationSpec
    history: list[int] = Field(default_factory=list, max_length=500)
    count: int = Field(default=5, ge=1, le=15)
    elapsed_s: int = Field(default=0, ge=0, description="For the energy arc.")


class GuestDjIn(BaseModel):
    """A DJ on what's playing (not a station): the track that just started (the DJ's tracks go
    right after it), the next of yours after it (for the sonic paths), and what's in the queue
    (not played again)."""

    dj: GuestDj
    after: int
    next: int | None = None
    avoid: list[int] = Field(default_factory=list, max_length=2000)


class RadioSong(BaseModel):
    rating_key: int
    title: str
    artist: str | None
    bridge: bool = Field(default=False, description="Put in by the DJ, to lead the way.")


class RadioNextOut(BaseModel):
    songs: list[RadioSong]


# --- MOAR! -------------------------------------------------------------------------------


class MoarIn(BaseModel):
    """The song playing, and the songs already in the queue around it (not picked again)."""

    rating_key: int
    exclude: list[int] = Field(default_factory=list, max_length=500)


class MoarOut(BaseModel):
    rating_key: int
    title: str
    artist: str | None


class MoarSeenOut(BaseModel):
    count: int = Field(description="Songs MOAR! has added in the last 30 days (left out).")


class TodayLibraryOut(BaseModel):
    """Something in your library that happened on this day."""

    kind: Literal["album", "born", "died", "formed", "split"]
    year: int
    years: int = Field(description="How many years ago.")
    title: str = Field(description="The album's title, or the artist's name.")
    artist: str | None = Field(default=None, description="An album's artist.")
    rating_key: int = Field(description="The album or the artist.")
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


class TodayOut(BaseModel):
    day: str = Field(description='"MM-DD".')
    library: list[TodayLibraryOut]
    number_ones: list[TodayWorldOut]
    events: list[TodayWorldOut]
    films: list[TodayWorldOut]
    charts: list[str] = Field(description="The charts shown (the person's choice).")
    pending: bool = Field(description="Still being fetched: ask again shortly.")
