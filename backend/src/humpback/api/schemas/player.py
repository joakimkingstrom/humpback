"""The player (Play mode), previews, the games, radio stations and MOAR!"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from humpback.api.schemas.library import CoverOf, CreditPart, TracksIn
from humpback.playlists.definition import Dial, Dials, Instrument


class PreviewOut(BaseModel):
    item_key: int
    url: str = Field(description="The clip (AAC in MP4, 40 seconds).")
    start_ms: int = Field(description="Where the music starts in the clip (after silence).")
    quiet_intro: bool = Field(description="Silent or near-silent for 8 seconds or more.")


class QueueItemOut(BaseModel):
    """A song in a play queue, with what the player needs for fades and level matching."""

    item_id: int = Field(description="The item's id in the queue (a song can be in it twice).")
    item_key: int
    colour: str | None = Field(
        default=None,
        description="Its album cover's liveliest colour (#rrggbb), for colours from what's "
        "playing: the most colourful hue, by how much of the cover has it. None: not worked "
        "out yet, or a cover without colour.",
    )
    cover_of: CoverOf | None = Field(
        default=None, description="A cover (Cover songs): whose song it is."
    )
    title: str
    artist: str | None
    artist_parts: list[CreditPart] = Field(
        default_factory=list,
        description="`artist` in pieces, each artist in the library with their key: to open "
        "any of them.",
    )
    album: str | None
    year: int | None = Field(default=None, description="Its album's year.")
    album_item_key: int | None
    artist_item_key: int | None
    duration_ms: int | None
    thumb: str | None
    user_rating: float | None = Field(default=None, description="0-10.")
    codec: str | None
    container: str | None
    bitrate: int | None = Field(description="kbps.")
    sampling_rate: int | None
    bit_depth: int | None
    loudness: float | None = Field(description="Integrated loudness, LUFS.")
    gain: float | None = Field(description="The gain to the reference level, dB.")
    peak: float | None
    album_gain: float | None = Field(
        default=None, description="Its album's gain to the reference level, dB."
    )
    album_peak: float | None = Field(default=None, description="Its album's peak.")
    start_ramp: list[list[float]] = Field(
        description="The intro's level rising: (dB, seconds from the start) pairs."
    )
    end_ramp: list[list[float]] = Field(
        description="The ending's level falling: (dB, seconds back from the end) pairs."
    )
    music_from: float | None = Field(
        default=None,
        description="Where the music starts after talk at the start (seconds), when there's "
        "talk there to skip (Settings → Play: skip_talk).",
    )
    music_until: float | None = Field(
        default=None,
        description="Where talk at the end begins (seconds from the start), when there's talk "
        "there to skip.",
    )
    friend: str | None = Field(
        default=None,
        description="The paired server it plays from, when it's from a friend's library.",
    )
    added_by: AddedBy = Field(
        default="you",
        description="Who put it in: you, the station, a DJ (a station's bridge too) or MOAR!.",
    )
    requested: bool = Field(default=False, description="A listener of your broadcast asked for it.")


# Who put a track in the queue.
AddedBy = Literal["you", "station", "dj", "moar"]


class CloseEnoughOut(BaseModel):
    """Two items the bridge put nothing between, because they already sound close enough."""

    after: int = Field(description="The item that played first.")
    next: int = Field(description="The one after it.")


class QueueOut(BaseModel):
    queue_id: int
    version: int
    selected_item_id: int | None
    total: int
    shuffled: bool
    items: list[QueueItemOut] = Field(description="Part of the queue, in order.")
    station: QueueStationOut | None = Field(
        default=None, description="The station of Humpback's playing it, if one is."
    )
    dj: GuestDj | None = Field(
        default=None,
        description="The DJ on what's playing (with no station): its tracks go in after each "
        "of yours as it starts.",
    )
    close: list[CloseEnoughOut] = Field(default_factory=list)


PLAYER_ID = r"^[A-Za-z0-9-]{8,64}$"


class AlbumNeighbourOut(BaseModel):
    """The artist's album before or after one, by release date (for autoplay)."""

    item_key: int
    title: str
    year: int | None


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
    its end; empty when it hasn't been measured. And how its intro rises and its ending falls,
    for smooth fades."""

    levels: list[float]
    start_ramp: list[list[float]] = Field(
        default_factory=list,
        description="The intro: (dB against the track's level, seconds from the start) pairs, "
        "every half second of its first 30.",
    )
    end_ramp: list[list[float]] = Field(
        default_factory=list,
        description="The ending: (dB against the track's level, seconds back from the end) "
        "pairs, every half second of its last 30.",
    )


class LyricsOut(BaseModel):
    """A song's lyrics: timed by the word, by the line, plain, or none."""

    kind: Literal["word", "synced", "plain", "none"]
    lines: list[LyricLineOut]
    # No lyrics: LRCLIB lists it as instrumental.
    instrumental: bool = False
    # No lyrics, and LRCLIB is worth asking now (not asked yet, or not lately): Play looks
    # them up for the track playing.
    look_up: bool = False
    credit: str | None = Field(
        default=None, description="Found by a plugin: its attribution, to show with them."
    )


class HubItemOut(BaseModel):
    kind: Literal["album", "artist", "track"]
    item_key: int
    title: str
    subtitle: str | None
    thumb: str | None


class QueueCreate(BaseModel):
    """What to play: songs (in this order), an album, a playlist, an artist, a collection,
    a station of Humpback's, or what a Tracks list lets through (in its order)."""

    kind: Literal["songs", "album", "playlist", "artist", "collection", "station", "tracks"]
    item_keys: list[int] = Field(
        default_factory=list,
        max_length=500,
        description="The songs; for a station, the ones it starts with (when it carries on "
        "from a saved session), else it picks one.",
    )
    station: QueueStationIn | None = Field(default=None, description="The station to play.")
    tracks: TracksIn | None = Field(
        default=None,
        description="The Tracks list to play: at most 10,000 of its tracks (shuffled, a random "
        "10,000 of them all; in order, from a little before `start_item_key`).",
    )
    key: int | None = Field(default=None, description="The album, playlist, artist or collection.")
    shuffle: bool = False
    start_item_key: int | None = Field(default=None, description="Start at this song.")
    dj: GuestDj | None = Field(
        default=None,
        description="A DJ on it from the start (not on a station, which has its own). None: "
        "no DJ, as anything new starts.",
    )


class DescribeIn(BaseModel):
    """Tracks to describe for keeping on a device: given ones, an album, a playlist or an
    artist."""

    kind: Literal["songs", "album", "playlist", "artist"]
    item_keys: list[int] = Field(default_factory=list, max_length=500, description="The tracks.")
    key: int | None = Field(default=None, description="The album, playlist or artist.")


class DescribedOut(BaseModel):
    """Each track as a queue has it (its file's format, loudness, album), in playing order,
    with no queue around it: item IDs count from one."""

    items: list[QueueItemOut]


class QueueAdd(BaseModel):
    """Songs to put into the queue, kept in this order: after an item, or at the end."""

    item_keys: list[int] = Field(min_length=1, max_length=100)
    after_item_id: int | None = Field(default=None, description="None: at the end.")


class QueueShuffle(BaseModel):
    shuffle: bool


class SessionSong(BaseModel):
    item_key: int
    title: str = Field(max_length=500)
    artist: str | None = Field(default=None, max_length=500)
    thumb: str | None = Field(default=None, max_length=1000)


class SavedStation(BaseModel):
    """One of Humpback's stations, as it was when its session was saved: what it plays,
    what it has played (oldest first: it goes on from there) and how long it had been on."""

    id: int | None = None
    name: str = Field(max_length=60)
    spec: StationSpec
    rules: StationRules
    played: list[int] = Field(default_factory=list, max_length=500)
    elapsed_s: int = Field(default=0, ge=0)


class SavedSessionIn(BaseModel):
    """What's playing, saved for later: the queue and the place in it, and the songs from the
    playing one on (what plays if the queue is gone); a station of Humpback's,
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


A_DAY_MS = 86_400_000
FadeMs = Annotated[int, Field(ge=0, le=600_000)]


class Handover(BaseModel):
    """How the playing track gives way to the next, as the player means to do it: said ahead,
    so those who listen along can do the same at the same place."""

    item_id: int = Field(description="The next track's place in the queue.")
    at_ms: int = Field(ge=0, le=A_DAY_MS, description="Where in the playing one the next starts.")
    from_ms: int = Field(default=0, ge=0, le=A_DAY_MS, description="Where the next starts from.")
    out_after_ms: FadeMs | None = Field(
        default=None,
        description="How long after the next starts the playing one begins to fade out. None: "
        "it plays to its end.",
    )
    out_ms: FadeMs = Field(default=0, description="How long it takes to fade out.")
    in_after_ms: FadeMs = Field(default=0, description="How long the next is silent at first.")
    in_ms: FadeMs = Field(default=0, description="How long the next takes to come in.")


class SkipFade(BaseModel):
    """The fade of a skip to the playing track: the one before out, and this one in."""

    out_ms: FadeMs
    in_ms: FadeMs


class TimelineIn(BaseModel):
    """What the player is doing (for counting the play)."""

    queue_id: int
    item_id: int
    item_key: int
    queue_version: int = 1
    state: Literal["buffering", "playing", "paused", "stopped"]
    time_ms: int = Field(ge=0)
    duration_ms: int = Field(ge=0)
    volume: float | None = Field(default=None, ge=0, le=1, description="The player's own volume.")
    muted: bool | None = None
    can_start: bool | None = Field(
        default=None,
        description="Whether it can start sound without a click (a browser tab nobody has "
        "clicked can't). The apps always can.",
    )
    handover: Handover | None = Field(
        default=None, description="How the next track will start. None: not known (yet)."
    )
    skipped: SkipFade | None = Field(
        default=None, description="Skipped to with a fade: how long it took."
    )


class LatePlay(BaseModel):
    """A play the server didn't hear of as it happened."""

    item_key: int
    started_at: AwareDatetime


class LatePlaysIn(BaseModel):
    """Plays with no connection, for the history: each one the player counted itself (half
    the track heard, or four minutes of it, by a track of 30 seconds or more)."""

    plays: list[LatePlay] = Field(min_length=1, max_length=500)


class ElsewhereOut(BaseModel):
    """Another of the person's players and where it is, to carry on from here."""

    player: str
    client: str | None = Field(description="What it is, for example Firefox · macOS.")
    playing: bool = Field(description="Still playing there now.")
    queue_id: int
    item_id: int
    item_key: int
    title: str
    artist: str | None
    album: str | None
    thumb: str | None
    position_ms: int
    duration_ms: int | None
    reported_at: dt.datetime


PlayerCommandKind = Literal[
    "play", "pause", "stop", "next", "previous", "seek", "volume", "jump", "queue", "carry_on"
]
COMMAND_KINDS = """play, pause: at once. stop: let the queue go (another plays it now). next,
previous: the next or previous track. seek: to `ms`. volume: to `level` (0 to 1) and/or
`muted`. jump: play the item `item_id` of its queue. queue: its queue changed, read it again
(`version`, the newest). carry_on: play the queue `queue_id` from item `item_id`, `ms` in,
playing or paused (`playing`); the music moved from the player that sent it, which stops once
this one plays, unless `moved` is false (something new to play there: that one plays on)."""


class PlayerCommandArgs(BaseModel):
    """What goes with a command, as its kind needs (see PlayerCommandOut's `command`)."""

    ms: int | None = Field(default=None, ge=0)
    level: float | None = Field(default=None, ge=0, le=1)
    muted: bool | None = None
    item_id: int | None = None
    queue_id: int | None = None
    version: int | None = None
    playing: bool | None = None
    moved: bool | None = None


class PlayerCommandIn(PlayerCommandArgs):
    """Something to tell another of your players (remote control). Quick presses of the same
    kind make one command, the last (a volume slider's steps, a seek's)."""

    command: PlayerCommandKind = Field(description=COMMAND_KINDS)

    @model_validator(mode="after")
    def _says_enough(self) -> PlayerCommandIn:
        needs = {
            "seek": self.ms is not None,
            "volume": self.level is not None or self.muted is not None,
            "jump": self.item_id is not None,
            "carry_on": self.queue_id is not None and self.item_id is not None,
        }
        if not needs.get(self.command, True):
            raise ValueError(f"A {self.command} command needs more: see `command`.")
        return self

    def args(self) -> dict[str, object]:
        return self.model_dump(exclude={"command"}, exclude_none=True)


class PlayerCommandOut(PlayerCommandArgs):
    """Something the player is told to do by another of the person's players (or a script
    with a token). It says when it's done it (POST …/player/commands/{id}/done), and is told
    it again until then, while it counts: ten seconds for the player's moves (play, pause,
    next, previous, seek, volume, jump), 30 for queue and carry_on, two minutes for stop and a
    take-over's pause."""

    id: int
    command: PlayerCommandKind = Field(description=COMMAND_KINDS)
    by: str | None = Field(description="The player that asked, as ElsewhereOut's `client`.")
    by_player: str | None = Field(
        default=None,
        description="The player that asked (its id): the one a carry_on takes over from. None "
        "for a script with a token.",
    )
    take_over: bool = Field(description="Because that player carried on from this one.")


class PlayerCommandDoneIn(BaseModel):
    """Done, or not: `failed` says why ("needs a click": a browser tab nobody has clicked
    can't start sound). `timeline`: what the player's doing now, so the one that asked shows
    it at once."""

    failed: str | None = Field(default=None, max_length=40)
    timeline: TimelineIn | None = None


class CommandAnswerOut(BaseModel):
    """A command this player sent has been done by the other (or couldn't be: `failed`)."""

    id: int
    player: str
    command: PlayerCommandKind
    failed: str | None


class PlayerOut(BaseModel):
    """Another of the person's players, for a remote: what it is, whether it's open now (only
    an open one can be told anything), and what it's playing, as it last said."""

    player: str
    client: str | None = Field(description="What it is, for example Firefox · macOS.")
    kind: Literal["browser", "desktop", "phone"] = Field(description="For its icon.")
    there: bool = Field(description="Open now: it hears commands as they're sent.")
    state: Literal["buffering", "playing", "paused", "stopped"]
    playing: bool = Field(description="Playing now (it's said so lately).")
    can_start: bool = Field(description="Can start sound without a click.")
    volume: float | None
    muted: bool | None
    queue_id: int | None
    queue_version: int | None
    item_id: int | None
    item_key: int | None
    title: str | None
    artist: str | None
    album: str | None
    thumb: str | None
    position_ms: int = Field(description="Where it is now, counted on while it plays.")
    duration_ms: int | None
    reported_at: dt.datetime


class TakeOverIn(BaseModel):
    """The player this one carries on from (ElsewhereOut's `player`): it pauses now, and
    stops once this one plays."""

    player: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")


class TimelineOut(BaseModel):
    """The queue's version once the server has seen to what started (a DJ's tracks put in, a
    station kept ten ahead): when it's newer than the player's, the player reads it again.
    And what the player's been told and hasn't done, for one with no line open (GET
    …/player/line)."""

    queue_version: int | None = Field(description="None: the queue has gone.")
    commands: list[PlayerCommandOut] = Field(default_factory=list)


GameMode = Literal["track", "album", "artist"]


class GameRoundOut(BaseModel):
    playable: bool
    reason: str | None = Field(description="Why not: short-title, quiet-intro, no-file.")
    preview: PreviewOut | None = Field(description="The song to play for this round.")
    song_title: str | None = Field(default=None, description="Its title (a hint, late in a round).")


class GameSearchItem(BaseModel):
    item_key: int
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
    played_at: dt.datetime | None = Field(
        default=None,
        description="When the round was played, for one played offline and sent later (at "
        "most 30 days back); None: now.",
    )


class GamePackIn(BaseModel):
    mode: GameMode
    item_keys: list[int] = Field(
        min_length=1, max_length=10, description="The cards to make rounds for, in order."
    )


class GameAnswerOut(BaseModel):
    """What a guess is checked against, for the phone to check guesses offline as `…/check`
    does: the same `by` (or the same item), and for tracks and albums the same `core` too."""

    core: str | None = Field(
        description="Tracks and albums: the title as guesses are compared (versions and "
        "editions left out)."
    )
    by: str | None = Field(description="Who it's by, as guesses are compared.")


class GamePackRoundOut(GameRoundOut):
    """A round made ahead, to play offline: its music, and its answer."""

    item_key: int = Field(description="The card it's for.")
    answer: GameAnswerOut | None = Field(description="None: not playable.")


class GameNameOut(BaseModel):
    """An artist, album or track as a guess: the name, and what it's compared by."""

    item_key: int
    title: str
    subtitle: str | None = Field(description="Albums and tracks: who it's by, as shown.")
    artist: int | None = Field(description="Tracks: the artist's key.")
    core: str | None = Field(description="Albums and tracks: the title as compared.")
    by: str | None = Field(description="Who it's by, as compared.")


class GameNamesOut(BaseModel):
    """Every artist, album and track a guess can be (as `…/search` finds them), the best known
    first, for guessing offline: the iPhone app keeps them with the rounds it takes along.
    Each track is here once, however many releases have it."""

    artists: list[GameNameOut]
    albums: list[GameNameOut]
    tracks: list[GameNameOut]


class GameStatsOut(BaseModel):
    mode: GameMode
    rounds: int
    correct: int
    points: int
    best_streak: int


QuizLevel = Literal["easy", "medium", "hard", "adaptive"]
SixDegreesLevel = Literal["easy", "medium", "hard"]
QuizKind = Literal[
    "members",
    "album_year",
    "lyrics",
    "country",
    "started",
    "cover",
    "number_one",
    "names",
    "life",
    "released",
    "backwards",
    "tracklist",
    "covers",
    "originals",
    "next_line",
    "longest",
    "history",
]
QuizNewer = Annotated[
    list[Annotated[str, Field(max_length=20)]],
    Field(
        max_length=20,
        description="The newer kinds of question the app can show: names, life, released, "
        "backwards, tracklist, covers, originals, next_line, longest, history. Others are left "
        "out. (An app that doesn't say isn't asked any of them.) history is only asked of one "
        "player, never of several taking turns.",
    ),
]


class QuizKindOut(BaseModel):
    kind: QuizKind
    have: int = Field(description="What there is to ask about: bands, albums, tracks...")
    need: int = Field(description="What it needs before it's asked.")


PlayerName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]


class TurnsIn(BaseModel):
    """Taking turns: two to six players on one screen, each with their own questions or rounds."""

    players: list[PlayerName] | None = Field(
        default=None,
        min_length=2,
        max_length=6,
        description="Taking turns: the players' names, in the order they play. None: one player.",
    )
    each: int | None = Field(
        default=None,
        ge=1,
        le=10,
        description="Taking turns: how many questions or rounds each player has.",
    )

    @model_validator(mode="after")
    def _different_names(self) -> TurnsIn:
        if self.players and len({p.casefold() for p in self.players}) < len(self.players):
            raise ValueError("Each player needs a name of their own.")
        return self


class QuizIn(TurnsIn):
    level: QuizLevel = "medium"
    newer: QuizNewer = []


class QuizChoiceOut(BaseModel):
    label: str = Field(
        description="What it says. `covers`: only its number, as the picture is the choice."
    )
    sub: str | None = Field(default=None, description="The artist, for a track.")
    picture: str | None = Field(default=None, description="A library picture's path.")
    whole: str | None = Field(
        default=None, description="`covers`: the cover with its words, to show once answered."
    )
    photo: str | None = Field(default=None, description="A band member's photo, its address.")
    country: str | None = Field(default=None, description="An ISO country code.")


class QuizMaskOut(BaseModel):
    """How a cover question's picture (`covers`: each choice's) is hidden at first. It all comes
    back as time runs out."""

    way: str = Field(
        description="tiles: in pieces that have changed places. squares: under squares lifted "
        "one by one. zoom: from close up. dots: in big dots that get finer. hole: through a "
        "round hole that grows. blur, or one the app doesn't know: blurred."
    )
    amount: float = Field(
        description="tiles, squares: how many a side. zoom: how many times. dots: how many "
        "across at first. hole: its radius at first, per cent of the cover's side."
    )
    order: list[int] = Field(
        description="tiles: piece n (left to right, top to bottom) starts at place order[n]. "
        "squares: the order they're lifted in."
    )
    x: float = Field(description="zoom, hole: round which point, 0 (left) to 1.")
    y: float = Field(description="zoom, hole: 0 (top) to 1.")


class QuizQuestionOut(BaseModel):
    kind: QuizKind
    prompt: str
    quote: str | None = Field(description="Lyrics: one to four lines, a line of text each.")
    picture: str | None = Field(
        description="The artist's picture or the album's cover (path). A cover question's is "
        "hidden at first (`mask`), and all there as the time runs out."
    )
    whole: str | None = Field(
        default=None,
        description="A cover question's picture to show once answered: `picture` has the words on "
        "the cover hidden (none: it's the same one).",
    )
    mask: QuizMaskOut | None = None
    sound: bool = Field(
        default=False,
        description="It has a sound to play: "
        "/api/quiz/{game}/questions/{number, from 0}/sound.m4a.",
    )
    choices: list[QuizChoiceOut]


class QuizOut(BaseModel):
    id: int
    level: QuizLevel
    seconds: int = Field(description="The time for each question.")
    count: int = Field(description="How many questions the game has.")
    questions: list[QuizQuestionOut] = Field(
        description="The questions: an adaptive game's first only (each answer brings the next)."
    )
    skill: float | None = Field(
        default=None, description="An adaptive game: the player's level as it starts (0 to 1)."
    )
    players: list[str] | None = Field(
        default=None,
        description="Taking turns: the players, in order (question i is player i % players).",
    )


class QuizAnswerIn(BaseModel):
    question: int = Field(ge=0, description="Which question, from 0: answered in order.")
    choice: int | None = Field(ge=0, le=3, description="None: skipped, or the time ran out.")
    ms: int = Field(ge=0, le=600_000, description="How long it took.")


class QuizAnswerOut(BaseModel):
    correct: bool
    answer: int = Field(description="The right choice.")
    points: int
    score: int = Field(description="The game's score so far.")
    finished: bool
    next: QuizQuestionOut | None = Field(
        default=None, description="An adaptive game: the next question, chosen by how it's going."
    )
    skill: float | None = Field(
        default=None, description="An adaptive game: the player's level now (0 to 1)."
    )
    scores: list[int] | None = Field(
        default=None, description="Taking turns: each player's score so far, in their order."
    )


class QuizPackIn(BaseModel):
    level: QuizLevel = "medium"
    newer: QuizNewer = []
    games: int = Field(default=3, ge=1, le=10, description="How many games to make.")


class QuizPackQuestionOut(QuizQuestionOut):
    answer: int = Field(description="The right choice: the phone marks the answers itself.")
    hardness: float = Field(
        description="0 (the easiest) to 1: an adaptive game picks each next question by it."
    )


class QuizPackGameOut(BaseModel):
    id: int
    level: QuizLevel
    questions: list[QuizPackQuestionOut] = Field(
        description="A fixed level's questions, in order. An adaptive game's bank: the phone "
        "picks each next one as the server does (`QuizPackRules`), and says which it asked."
    )
    kept_until: dt.datetime = Field(description="Played after this, it's no longer taken.")


class QuizPackRules(BaseModel):
    """The rules the server plays by, for the phone to play the same way offline."""

    questions: int = Field(description="Questions in a game.")
    seconds: int = Field(description="The time for each question.")
    right: int = Field(description="Points for a right answer...")
    speed: int = Field(description="...and up to this many more, by the share of time left.")
    adaptive_start: float = Field(description="Where an adaptive player starts (0 to 1)...")
    adaptive_down: float = Field(description="...down this much for a wrong answer...")
    adaptive_up: float = Field(description="...up this much for a right one...")
    quick: float = Field(description="...or, answered within this share of the time...")
    quick_up: float = Field(description="...up this much.")
    kind_asked: float = Field(
        description="Picking the next question: the one nearest the player's level, a kind "
        "asked already counting this much further for each time, and not the kind just asked "
        "while there's another."
    )


class QuizPackOut(BaseModel):
    games: list[QuizPackGameOut]
    skill: float | None = Field(
        description="Adaptive: the player's level now (0 to 1), for the first offline game. "
        "Each game after it starts where the one before ended."
    )
    rules: QuizPackRules
    pictures: list[str] = Field(description="The library pictures the questions show (paths).")
    photos: list[str] = Field(description="The band members' photos they show (addresses).")


class QuizPlayedAnswerIn(BaseModel):
    question: int = Field(
        ge=0,
        description="Which of the game's questions: a fixed level's in order; an adaptive "
        "game's, which of its bank, in the order asked, each once.",
    )
    choice: int | None = Field(ge=0, le=3, description="None: skipped, or the time ran out.")
    ms: int = Field(ge=0, le=600_000, description="How long it took.")


class QuizPlayedIn(BaseModel):
    """A game from a pack, played offline: every answer, sent once the phone is back online."""

    answers: list[QuizPlayedAnswerIn] = Field(min_length=1, max_length=50)
    finished_at: dt.datetime = Field(description="When the last question was answered.")
    skill: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Adaptive: the level the game started at (the pack's, or where the game "
        "before it ended).",
    )


class QuizPlayedOut(BaseModel):
    score: int
    correct: int
    skill: float | None = Field(description="Adaptive: the player's level after it.")


class QuizLeaderboardRow(BaseModel):
    user_id: int
    username: str
    thumb_url: str | None
    you: bool
    points: int = Field(description="All finished games' points.")
    games: int
    correct: int = Field(description="Questions answered right, in all.")
    questions: int
    best_score: int
    last_score: int | None
    last_played_at: dt.datetime | None


class SixDegreesReadyOut(BaseModel):
    """Whether Six degrees can be played here: artists with "Sounds like" artists of their
    own, and how many it needs."""

    have: int
    need: int


class SixDegreesArtistOut(BaseModel):
    key: int
    title: str
    thumb: str | None


class SixDegreesRoundOut(BaseModel):
    """A round as it stands: where it started, where it goes, the way taken so far, and the
    artists the one reached sounds like (the choices for the next click)."""

    number: int = Field(description="Which round, from 0.")
    start: SixDegreesArtistOut
    goal: SixDegreesArtistOut
    path: list[SixDegreesArtistOut] = Field(
        description="The way so far, from the start to the artist reached (undos taken away)."
    )
    choices: list[SixDegreesArtistOut] = Field(
        description="The next click's choices: a few of the reached artist's Sounds like (the "
        "level's number), one of them nearer the goal, in no telling order."
    )
    clicks: int = Field(description="Clicks so far, the ones out of time included.")
    undos: int = Field(description="Backsies (goes back) so far.")


class SixDegreesOut(BaseModel):
    id: int
    level: SixDegreesLevel
    rounds: int = Field(description="How many rounds the game has.")
    seconds: int = Field(description="The time for each click.")
    backsies: int = Field(
        description="Goes back each round: free, but no more (by level: 3, 2, 1)."
    )
    most_clicks: int = Field(description="A round ends, unreached, after this many clicks.")
    round: SixDegreesRoundOut
    players: list[str] | None = Field(
        default=None,
        description="Taking turns: the players, in order (round i is player i % players).",
    )


class SixDegreesIn(TurnsIn):
    """A new game: one player, or players taking turns, at a level: Easy shows three choices a
    step and has three backsies a round, Medium four and two, Hard six and one, with longer
    ways between less familiar artists."""

    level: SixDegreesLevel = "medium"


class SixDegreesMoveIn(BaseModel):
    round: int = Field(ge=0, description="Which round, from 0.")
    artist: int | None = Field(description="The artist clicked; None: the time ran out.")
    ms: int = Field(ge=0, le=600_000, description="How long the click took.")


class SixDegreesRoundIn(BaseModel):
    round: int = Field(ge=0, description="Which round, from 0.")


class SixDegreesPointsOut(BaseModel):
    clicks: int = Field(
        description="For reaching the goal: the level's most the shortest way, less for each "
        "click more."
    )
    speed: int = Field(description="For quick clicks.")
    total: int


class SixDegreesEndOut(BaseModel):
    """How a round ended."""

    outcome: Literal["reached", "gave_up", "out_of_clicks"]
    clicks: int
    shortest: int = Field(description="The clicks the shortest way takes.")
    way: list[SixDegreesArtistOut] = Field(description="One of the shortest ways.")
    rating: Literal["amazing", "great", "decent", "there"] | None = Field(
        description="Reached the shortest way, in one click more, two or three more, or more; "
        "None: not reached."
    )
    points: SixDegreesPointsOut | None


class SixDegreesStepOut(BaseModel):
    """After a click, an undo, or giving up: the round now, whether the click brought the goal
    nearer, how the round ended (if it did), and the next round (if there is one)."""

    round: SixDegreesRoundOut
    direction: Literal["closer", "same", "further"] | None = Field(
        description="Whether the click brought the goal nearer; None: no click (out of time, "
        "an undo)."
    )
    end: SixDegreesEndOut | None = None
    next: SixDegreesRoundOut | None = None
    score: int = Field(description="The game's score so far.")
    finished: bool
    scores: list[int] | None = Field(
        default=None, description="Taking turns: each player's score so far, in their order."
    )


class SixDegreesPackIn(BaseModel):
    level: SixDegreesLevel = "medium"
    games: int = Field(default=3, ge=1, le=10, description="How many games to make.")


class SixDegreesPackRoundOut(BaseModel):
    """A round to play offline, with everything the server keeps to itself online."""

    start: int
    goal: int
    shortest: int = Field(description="The clicks the shortest way takes.")
    way: list[int] = Field(description="One of the shortest ways, the start and goal included.")
    to_goal: dict[int, int] = Field(
        description="Every artist that can reach the goal in `most_clicks` or fewer, and how "
        "many clicks from it: for the colours, and for what each step can offer."
    )


class SixDegreesPackGameOut(BaseModel):
    id: int
    level: SixDegreesLevel
    rounds: list[SixDegreesPackRoundOut]
    kept_until: dt.datetime = Field(description="Played after this, it's no longer taken.")


class SixDegreesPackRules(BaseModel):
    """The rules the server plays by, for the phone to play the same way offline: each step
    offers `choices` of the artist's Sounds like that can still reach the goal, one of them a
    click nearer (the way's next artist while on it); the rest on Easy any, on Medium ones no
    nearer first, on Hard ones just as near first, then ones further; the artists not shown yet
    in the game first, and the ones the path has been through last."""

    rounds: int = Field(description="Rounds in a game.")
    seconds: int = Field(description="The time for each click.")
    most_clicks: int = Field(description="A round ends, unreached, after this many clicks.")
    choices: int = Field(description="Artists offered at each step.")
    backsies: int = Field(description="Goes back each round.")
    top: int = Field(description="Points for reaching the goal the shortest way...")
    click_share: float = Field(description="...this share less for each click more...")
    least_share: float = Field(description="...down to this share...")
    speed_share: float = Field(
        description="...and up to this share more for quick clicks (each click's share of the "
        "time left, on average). Points round half to even."
    )


class SixDegreesPackOut(BaseModel):
    games: list[SixDegreesPackGameOut]
    rules: SixDegreesPackRules
    artists: list[SixDegreesArtistOut] = Field(description="Every artist the rounds can reach.")
    sounds_like: dict[int, list[int]] = Field(
        description="Each of those artists' Sounds like, nearest first (only ones among them)."
    )


class SixDegreesPlayedStepIn(BaseModel):
    artist: int | None = Field(
        default=None, description="The artist clicked; None: the time ran out (or a backsy)."
    )
    ms: int = Field(default=0, ge=0, le=600_000, description="How long the click took.")
    back: bool = Field(default=False, description="A backsy: back to the artist before.")


class SixDegreesPlayedRoundIn(BaseModel):
    steps: list[SixDegreesPlayedStepIn] = Field(max_length=200, description="In order.")
    gave_up: bool = Field(default=False, description="It ended by giving up.")


class SixDegreesPlayedIn(BaseModel):
    """A game from a pack, played offline: every round's steps, sent once the phone is back
    online."""

    rounds: list[SixDegreesPlayedRoundIn] = Field(min_length=1, max_length=20)
    finished_at: dt.datetime = Field(description="When the last round ended.")


class SixDegreesPlayedOut(BaseModel):
    score: int
    reached: int = Field(description="Rounds whose goal was reached.")


class PartyOut(BaseModel):
    """A finished game played taking turns."""

    game: Literal["quiz", "six_degrees"]
    id: int
    level: QuizLevel | None = Field(default=None, description="The game's level.")
    players: list[str]
    scores: list[int] = Field(description="Each player's score, in their order.")
    finished_at: dt.datetime


class SixDegreesLeaderboardRow(BaseModel):
    user_id: int
    username: str
    thumb_url: str | None
    you: bool
    points: int = Field(description="All finished games' points.")
    games: int
    reached: int = Field(description="Rounds whose goal was reached, in all.")
    rounds: int
    best_score: int
    last_score: int | None
    last_played_at: dt.datetime | None


class StationSource(BaseModel):
    """Where a station plays from: the whole library, the songs you've forgotten, the ones you
    haven't heard for ten years, one of your playlists, or an artist, an album or a song (and
    the DJ goes on from there). An artist's can have more artists with it: it starts with
    any of them, goes on from there and comes back to them."""

    kind: Literal["library", "rediscover", "unheard", "playlist", "artist", "album", "song"] = (
        "library"
    )
    ref: int | None = Field(
        default=None, description="The playlist's id, or the artist's, album's or song's key."
    )
    refs: list[int] = Field(
        default_factory=list,
        max_length=500,
        description="For an artist's: more artists, by key (the soniverse's chosen artists).",
    )
    name: str | None = Field(default=None, max_length=300, description="What it is, in words.")


class LeftOut(BaseModel):
    """Something a station never plays: an artist (by key), a genre, style or mood (a tag),
    or a music folder (by id: the tracks whose files are all in it)."""

    kind: Literal["artist", "genre", "style", "mood", "folder"]
    key: int
    name: str = Field(max_length=300)


class StationRules(BaseModel):
    """For "a real radio": what's shown of the queue, and whether you can skip or go back."""

    queue: Literal["shown", "next", "hidden"] = "shown"
    skip: bool = True
    back: bool = True


# A DJ for anything that plays (an album, a playlist, tracks): humpback.player.guest_dj.
# The energy arc needs a station: it picks by energy. (The names are Plexamp's DJs', whose
# ideas they follow; the app has names of its own for them.)
GuestDj = Literal["bridge", "stretch", "freeze", "contempo", "twofer", "groupie", "friends"]
# A station's DJ: any of them. The radio does the bridge and the energy arc itself, as it
# picks; the others play along as on anything else (the app asks for their tracks as each
# of the station's starts).
StationDj = Literal[
    "none", "bridge", "arc", "stretch", "freeze", "contempo", "twofer", "groupie", "friends"
]
# A DJ there was while a Plex library could play (as Plexamp has it) and isn't any more: a
# station saved with one has the bridge, the nearest of ours.
GONE_DJS = ("gemini",)


class StationSpec(BaseModel):
    """What a station plays (all the radio engine needs: a draft can be tried as it is)."""

    source: StationSource = Field(default_factory=StationSource)
    dj: StationDj = Field(
        default="bridge",
        description=(
            "none; bridge (1-5 tracks that lead from one to the next when they're far "
            "apart); arc (energy builds for half an hour, then winds down); or any of the "
            "DJs that play along with anything (GuestDj), whose tracks the app asks for."
        ),
    )

    @field_validator("dj", mode="before")
    @classmethod
    def _dj_there_still_is(cls, value: object) -> object:
        return "bridge" if value in GONE_DJS else value

    left_out: list[LeftOut] = Field(default_factory=list, max_length=100)
    dials: Dials = Field(default_factory=Dials)
    own_dials: dict[str, Dial] = Field(
        default_factory=dict,
        max_length=8,
        description="The same for the server's own dials (made on the Sonic page), by their "
        "slugs: -2 very much the first end ... 2 very much the second. They lean the picks by "
        "each track's place among the library's (tracks without one in the middle). A dial "
        "that's gone does nothing.",
    )
    instrument: Instrument | None = Field(
        default=None,
        description="An instrument radio: only tracks the analysis hears this instrument in "
        "(how much of each is a dial of its own; tracks with more of it are likelier).",
    )
    without: list[Instrument] = Field(
        default_factory=list,
        max_length=10,
        description="Never plays tracks the analysis hears these in, from that much of the "
        'track up ("Talking" for skits and introductions, "Live audience" for live '
        "recordings, or any instrument). Tracks not analysed yet still play.",
    )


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


class StationOrderIn(BaseModel):
    ids: list[int] = Field(
        max_length=500,
        description="The person's stations, by id, in the order they're to be in. Any left out "
        "(one hidden for now, say) follow them, in the order they were.",
    )


class RadioSong(BaseModel):
    item_key: int
    title: str
    artist: str | None
    bridge: bool = Field(default=False, description="Put in by the DJ, to lead the way.")


class MoarOut(BaseModel):
    item_key: int
    title: str
    artist: str | None


class QueueMoarOut(BaseModel):
    """The queue, with MOAR!'s track put in after the playing one (and MOAR!'s before it)."""

    queue: QueueOut
    added: MoarOut


class MoarSeenOut(BaseModel):
    count: int = Field(description="Songs MOAR! has added in the last 30 days (left out).")


class QueueStationIn(BaseModel):
    """A station of Humpback's to play (sent as it is, so a draft or changed dials play
    too): what it has played and how long it has been on, when it carries on."""

    id: int | None = Field(default=None, description="The saved station, if it's one.")
    name: str = Field(min_length=1, max_length=300)
    spec: StationSpec
    rules: StationRules = Field(default_factory=StationRules)
    played: list[int] = Field(default_factory=list, max_length=500)
    elapsed_s: int = Field(default=0, ge=0, description="For the energy arc.")


class QueueStationOut(BaseModel):
    id: int | None
    name: str
    spec: StationSpec
    rules: StationRules
    started_at: dt.datetime = Field(description="When it started (the energy arc's place).")


class StationTune(BaseModel):
    """The playing station's dials or DJ, turned: only what's sent changes."""

    dials: Dials | None = None
    own_dials: dict[str, Dial] | None = Field(default=None, max_length=8)
    instrument: Instrument | None = None
    dj: StationDj | None = None


class QueueDjIn(BaseModel):
    """The DJ on what's playing. One put on is kept for the person as the DJ they chose last
    (`guest_dj`); none leaves that be."""

    dj: GuestDj | None


QueueOut.model_rebuild()
QueueCreate.model_rebuild()
