"""Each account's settings and preferences: the player, Play's background, the sidebar,
the Tracks view, the home page, the intro game, releases, gig playlists."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, Field, StringConstraints, model_validator

from humpback.api.schemas.player import GuestDj
from humpback.api.schemas.themes import BUILT_IN_STYLES, LATER_STYLES, ThemeDefinition
from humpback.player.transcode import Quality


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
        description="The playlist tracks are added to (created when missing).",
    )
    popularity: Literal["popular", "mixed", "deep"] = Field(
        default="popular", description="Well-known songs, any, or deep cuts."
    )


BestCoverSource = Literal["deezer", "itunes", "tidal", "coverartarchive", "servers"]
# A picture plugin's tab (humpback.plugins.pictures): where what it finds is kept.
PluginTab = Annotated[str, Field(pattern=r"^plugin:[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$")]
CoverTab = Literal[
    "deezer", "itunes", "coverartarchive", "tidal", "fanart", "search", "upload", "servers"
]  # fmt: skip
BEST_COVER_SOURCES: tuple[BestCoverSource, ...] = (
    "deezer", "itunes", "tidal", "coverartarchive", "servers"
)  # fmt: skip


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


class RatingSettings(BaseModel):
    """You -> Profile -> Ratings: how the person rates (humpback.ratings.scale). Ratings are
    kept 0-10 whichever it is."""

    scale: Literal["half", "whole", "thumbs"] = Field(
        default="half",
        description="half: five stars with halves; whole: five whole stars; thumbs: like and "
        "dislike.",
    )
    like: Literal[6, 8, 10] = Field(
        default=6,
        description="thumbs: the rating a like saves (three, four or five stars). A dislike "
        "saves 2 (one star). Read back, over 5 is a like, and 5 or under a dislike.",
    )


class GigPlaylistSettings(BaseModel):
    """Playlists made for gigs, per account."""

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
    library_id: int | None = Field(description="The library it's in.")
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
    item_key: int
    thumb: str
    title: str = Field(default="", description="The album's.")
    artist: str | None = Field(default=None, description="Its album artist.")
    artist_item_key: int | None = None


WhoseChoice = Annotated[str, StringConstraints(pattern=r"^(all|friend-[0-9]{1,9})$")]
HexColour = Annotated[str, StringConstraints(pattern=r"^#[0-9a-f]{6}$")]


class PlayerSettings(BaseModel):
    """The player's settings (Settings → Play), per account."""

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
    artist_logo: Literal["small", "standard", "large"] = Field(
        default="standard",
        description="Play mode: how big an artist's logo is in the header of their page.",
    )
    hide_artist_picture: bool = Field(
        default=True,
        description="Play mode: leave the artist's round picture off their page when its "
        "header has a picture (with their logo or their name on it).",
    )
    fades: bool = Field(
        default=True,
        description="Smooth fades: the next track starts in the quiet ending of the one "
        "before, by its own quiet intro (from the tracks' loudness ramps), so the gap between "
        "them is as small as it can be. Neither one's volume changes. An album's tracks stay "
        "gapless.",
    )
    fade_seconds: int = Field(
        default=15, ge=5, le=30, description="The longest two tracks overlap."
    )
    fade_end_db: int = Field(
        default=-20,
        ge=-30,
        le=-3,
        description="How much quieter than the rest of a song (dB) its ending must be to count "
        "as its quiet ending, where the next one comes in. Lower: the next comes in later.",
    )
    fade_start_db: int = Field(
        default=-16,
        ge=-30,
        le=-3,
        description="How much quieter than the rest of a song (dB) its intro must be to count "
        "as its quiet intro, played under the end of the song before. Lower: less of it is.",
    )
    fade_silent_intro: bool = Field(
        default=False,
        description="Smooth fades: the next song stays silent through the overlap until it "
        "takes over (when it's the louder of the two). Then it comes in and the one before "
        "goes out, so only one song is heard at a time.",
    )
    sound_level_panel: bool = Field(
        default=False,
        description="A panel over the page shows how loud the playing songs are now, in dB "
        "against the song's own loudness (as the quiet ending and intro are set) and against "
        "full scale: for setting smooth fades.",
    )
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
    skip_talk: bool = Field(
        default=False,
        description="Talk at the start and end of a track (a spoken intro, a word to the "
        "crowd, a skit at the end) is skipped: it starts where the music does and ends where "
        "the talk begins. Not between tracks that follow each other on an album.",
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
        description="What plays here goes into the listening history (and from there to any "
        "scrobbling). Off: nothing played here is recorded, for trying things out (a "
        "staging build) or listening privately.",
    )
    autoplay_recent: bool = Field(
        default=False,
        description="Whether what autoplay starts goes into Play's Recently played.",
    )
    sound_curve: bool = Field(
        default=False,
        description="Beta. The progress curve also shows what the track sounds like along it, from "
        "our own analysis: how wide its bars are is how heavy, their colour how energetic. Off: "
        "the loudness curve alone. Only for tracks that have been analysed.",
    )
    whose_names: bool = Field(
        default=True,
        description="Play's header: the library switch shows the choice's name beside its "
        "icon. Off: the icon alone, the name in its tooltip.",
    )
    whose_colours: dict[WhoseChoice, HexColour] = Field(
        default_factory=dict,
        max_length=12,
        description="Play's header: the library switch's icon colour for Everything ('all') "
        "or a library shared with you ('friend-<id>'). Not set: the text colour for "
        "Everything, the accent colour for a friend's. Only mine is always the text colour.",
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
    tracks_ahead: int = Field(
        default=1,
        ge=0,
        le=20,
        description="The iPhone app: how many of the queue's next tracks it downloads in "
        "advance on Wi-Fi or a wire, so they play with no connection. 0: the next one loads "
        "shortly before it starts. A radio keeps at least this many tracks ahead.",
    )
    tracks_ahead_mobile: int = Field(default=1, ge=0, le=20, description="The same on mobile data.")
    speed_limit_mbps: int = Field(
        default=0,
        ge=0,
        le=1000,
        description="The iPhone app: the fastest it downloads tracks in advance, and albums and "
        "playlists to keep, in megabits a second (0: no limit). The playing track isn't slowed.",
    )
    loudness: bool = Field(
        default=False,
        description="Loudness levelling: each track played at the same loudness (the "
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
    bridge_min: int = Field(
        default=0,
        ge=0,
        le=7,
        description="The bridge DJ: the fewest tracks it puts between two of yours that don't "
        "sound alike (for those only a little apart). Two that sound close get none.",
    )
    bridge_max: int = Field(
        default=5, ge=1, le=7, description="The bridge DJ: the most (for those far apart)."
    )
    guest_dj: GuestDj | None = Field(
        default=None,
        description="The DJ you chose last for what you play (not a station), on every device: "
        "the one a DJ button turns on. Anything new starts without a DJ. None: none chosen yet.",
    )

    @model_validator(mode="after")
    def _bridge_range(self) -> PlayerSettings:
        if self.bridge_min > self.bridge_max:
            raise ValueError("The bridge's fewest tracks can't be more than its most")
        return self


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
    items each), the items taken off it (a swipe right), and the order its playlists are in."""

    sections: list[SidebarSection] = Field(default_factory=_sidebar_sections, max_length=10)
    hidden: list[str] = Field(
        default_factory=list,
        max_length=300,
        description='Items taken off the sidebar, by kind and key ("playlist:4", "radio:2", …).',
    )
    playlists: list[str] = Field(
        default_factory=list,
        max_length=500,
        description=(
            'The playlists\' order in the sidebar ("playlist:4", "playlist:other:812", …), dragged '
            "there. Playlists not in it follow, in their usual order."
        ),
    )


class Pin(BaseModel):
    """Something pinned to Play's sidebar, with what the sidebar shows for it."""

    kind: Literal["album", "artist", "playlist", "station"]
    key: str = Field(
        min_length=1,
        max_length=300,
        description="The album's, artist's or playlist's key, or a station's key.",
    )
    title: str = Field(max_length=500)
    subtitle: str | None = Field(default=None, max_length=500)
    thumb: str | None = Field(default=None, max_length=1000)


TrackColumnId = Literal[
    "number",
    "title",
    "artist",
    "album_artist",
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
    "key",
    "tempo",
    "sounds",
    "country",
]


class TracksColumn(BaseModel):
    id: TrackColumnId
    width: int = Field(ge=40, le=800, description="In pixels.")


class TracksSortKey(BaseModel):
    """A further sort on the Tracks page (shift-click a column's header)."""

    sort: str = Field(max_length=20)
    desc: bool = False


class TracksView(BaseModel):
    """Play's Tracks page, as each person has it."""

    columns: list[TracksColumn] = Field(
        min_length=1, max_length=len(get_args(TrackColumnId))
    )  # (each column once)
    sort: str = Field(default="artist", max_length=20)
    desc: bool = False
    then: list[TracksSortKey] = Field(
        default_factory=list, max_length=2, description="Sorted further by these, in turn."
    )


class HomeBox(BaseModel):
    """A widget's size on Play's home: its width in sixths of the page (a third, a half, two
    thirds or the whole) and its height in rows (a row of tiles with their titles)."""

    w: Literal[2, 3, 4, 6] = 3
    h: Literal[1, 2, 3] = 1


TodayChart = Literal["billboard", "uk", "se"]
TODAY_CHARTS: tuple[TodayChart, ...] = ("billboard", "uk", "se")


MAX_THEMES = 10


class FontChoices(BaseModel):
    """Fonts of the person's own choosing for the app itself, from those offered here (the
    text logo fonts). None: the app's own."""

    heading: str | None = Field(default=None, max_length=64, description="Page and card titles.")
    display: str | None = Field(default=None, max_length=64, description="Names and numbers.")
    text: str | None = Field(default=None, max_length=64, description="Everything else.")


class GetStartedProgress(BaseModel):
    """Get started, as far as it has got."""

    step: str | None = Field(default=None, max_length=40, description="The step it was on.")
    done: bool = Field(default=False, description="Finished: it doesn't open by itself again.")


class PhoneSettings(BaseModel):
    """The iPhone app's own settings, kept on the account apart from the web app's: its Home
    is one column (the web's has up to three side by side), and its look is chosen on the
    phone. Each None: as the web app's, until it's chosen on the phone."""

    home: list[str] | None = Field(
        default=None, max_length=40, description="Home's widgets, in order."
    )
    theme: Literal["dark", "light", "auto", "black", "white"] | None = Field(
        default=None,
        description="Dark or light: a background from the colours of the cover playing; black "
        "or white: plain; auto: dark or light, as the iPhone is set.",
    )
    style: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9-]{1,29}$",
        description="The style: soft, pop, chart, receiver or the id of one of `themes`.",
    )
    cover_colours: bool | None = Field(
        default=None,
        description="Colours from what's playing (older versions of the app: newer ones use "
        "`theme`, `background` and `accent`).",
    )
    background: Literal["random", "cover", "blurred"] | None = Field(
        default=None,
        description="Dark and light's background: the cover's colours scattered at random, "
        "laid out as they are on the cover, or the cover itself, blurred.",
    )
    background_moves: bool | None = Field(
        default=None, description="Dark and light's background drifts slowly."
    )
    background_strength: int | None = Field(
        default=None, ge=0, le=100, description="How strong dark and light's colours are (%)."
    )
    accent: str | None = Field(
        default=None,
        pattern=r"^(#[0-9a-f]{6}|track|humpback)$",
        description="The accent: a colour, the cover playing's (track) or Humpback's teal "
        "(humpback); None: the web app's.",
    )


class Preferences(BaseModel):
    """Per-user settings, stored on the account so they follow the user across devices."""

    accent: str | None = Field(
        default=None,
        pattern=r"^(#[0-9a-f]{6}|track)$",
        description="Accent colour; track: the main colour of the cover playing; None: the "
        "brand's teal.",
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
    fonts: FontChoices = Field(default_factory=FontChoices)
    game: GameSettings = Field(default_factory=GameSettings)
    releases: ReleaseSettings = Field(default_factory=ReleaseSettings)
    gig_playlists: GigPlaylistSettings = Field(default_factory=GigPlaylistSettings)
    theme: Literal["dark", "light", "black", "white"] | None = Field(
        default=None,
        description="The theme on every device (dark and light glow with the colours of the "
        "cover playing; black and white are plain); None: each browser's own choice.",
    )
    backdrop: Literal["random", "cover", "blurred"] | None = Field(
        default=None,
        description="Dark and Light's background: the cover's colours scattered at random, "
        "placed as on the cover, or the cover itself blurred; None: as on the cover.",
    )
    backdrop_moves: bool = Field(
        default=False, description="Dark and Light's background drifts slowly."
    )
    backdrop_speed: Literal["slow", "normal", "fast"] | None = Field(
        default=None,
        description="How fast what moves behind the page moves: Dark and Light's drifting "
        "colours (slow: half as fast, fast: twice), and the covers; None: normal.",
    )
    backdrop_strength: int | None = Field(
        default=None,
        ge=10,
        le=100,
        description="How strong the cover's colours are in Dark and Light's background (%); "
        "None: 60.",
    )
    style: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9-]{1,29}$",
        description="The style on every device, kept with the theme: soft (the app's own), pop "
        "(the website's look), chart, receiver or the id of one of `themes`; None: each "
        "browser's own choice.",
    )
    themes: list[ThemeDefinition] = Field(
        default_factory=list,
        max_length=MAX_THEMES,
        description="Themes the person uploaded (styles of their own), on the account.",
    )
    achievements: bool = Field(default=True, description="Achievements and their pop-ups.")
    ratings: RatingSettings = Field(default_factory=RatingSettings)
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
    search_shared: bool = Field(
        default=False,
        description="The header's search looks in the libraries friends share too (else only "
        "this server's own music, until ticked).",
    )
    ignore_articles: bool = Field(
        default=False,
        description='Artists sorted and filed without a leading article ("The Beatles" under '
        "B), in English, German, French, Spanish, Italian and Dutch.",
    )
    instance_notifications: bool = Field(
        default=True, description="Admins: notifications about this Humpback's services."
    )
    server_stats_count: bool = Field(
        default=True,
        description="Admins: the header's Server stats icon beats while streams play.",
    )
    cover_source: Literal[
        "deezer", "itunes", "coverartarchive", "tidal", "fanart", "search", "servers"
    ] = Field(default="deezer", description="Album covers: the source an album opens on.")
    best_cover_sources: list[BestCoverSource] = Field(
        default_factory=lambda: list(BEST_COVER_SOURCES),
        min_length=1,
        max_length=5,
        description="Album covers: where a best match may come from (servers: paired servers).",
    )
    cover_tabs: list[CoverTab] = Field(
        default_factory=list,
        max_length=8,
        description="Album covers: the sources' tabs in this order (others after them).",
    )
    # (Picture plugins' tabs are kept apart from the built-in sources': apps know those.)
    cover_plugin_default: PluginTab | None = Field(
        default=None,
        description="Album covers: a picture plugin's tab (plugin:<id>) an album opens on, "
        "while the plugin's on; else cover_source.",
    )
    cover_plugin_tabs: list[PluginTab] = Field(
        default_factory=list,
        max_length=20,
        description="Album covers: picture plugins' tabs in this order, before Search.",
    )
    cover_low_px: Literal[600, 1000, 1500] | None = Field(
        default=None,
        description="Album covers: low resolution is under this many pixels on the shorter "
        "side (None: not chosen, 600). Covers under it are replaced by a bigger one from a "
        "paired server album covers are taken from (the highest of the library's owners).",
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
    phone: PhoneSettings = Field(
        default_factory=PhoneSettings,
        description="The iPhone app's own Home and look, apart from the web app's.",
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
    news_left_out: list[int] = Field(
        default_factory=list,
        max_length=200,
        description="Play's news widgets: the feeds (by id) whose stories you've left out.",
    )
    news_no_artists: list[Annotated[str, StringConstraints(min_length=1, max_length=200)]] = Field(
        default_factory=list,
        max_length=500,
        description="Play's news widgets: artists (by name) you want no news about. Stories "
        "naming one of them are left out.",
    )
    today_charts: list[TodayChart] = Field(
        default_factory=lambda: list(TODAY_CHARTS),
        max_length=3,
        description="Play's Today in music: the charts whose number ones it shows (Billboard "
        "Hot 100, the UK singles chart, Sverigetopplistan).",
    )
    get_started: GetStartedProgress | None = Field(
        default=None,
        description="How far Get started has got, so it picks up there (on any device, and "
        "after Humpback is started again); None for accounts from before it was kept.",
    )
    tour_offered: bool | None = Field(
        default=None,
        description="The tour (Show me around): False until it's been offered, once, to a new "
        "account; None for accounts from before it (never offered).",
    )

    @model_validator(mode="after")
    def _own_themes(self) -> Preferences:
        # (Dropped rather than turned down: the rest of the account's themes stay.)
        self.themes = [t for t in self.themes if t.id not in LATER_STYLES]
        ids = [t.id for t in self.themes]
        if any(i in BUILT_IN_STYLES for i in ids):
            raise ValueError("a theme of your own can't use the id of one of the app's own")
        if len(set(ids)) != len(ids):
            raise ValueError("two of your themes have the same id")
        return self
