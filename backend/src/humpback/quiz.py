"""The quiz (Play → Games): ten questions with four choices each, about the player's library.

Only what the data proves is asked. The right choice is a fact the data has, and each wrong
choice is proven wrong by the data too, not just missing from it: a wrong band member is a
listed member of another band and not in this band's list, a wrong track's lyrics are known
and don't have the line. Nothing is asked that missing data could make wrong ("the only…",
"the first…", "just two…").

The questions are made from `QuizData`, loaded by the route (`api.routes.quiz`): this module
reads nothing itself, so it's tested on plain data. Most kinds are asked both ways round (`_ways`):
who has been in a band, and which band someone has been in. Difficulty comes from how familiar each
subject is: the player's scrobbles of it and its popularity, as percentiles. A fixed level
asks about its third of them; the adaptive level picks each next question by how the player
is doing, from a bank of questions spread over all of them. Lyrics are the exception: only
well-known tracks by well-known artists are asked about, at every level (`hits`)."""

from __future__ import annotations

import calendar
import datetime as dt
import itertools
import math
import random
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from humpback.countries import NAMES as COUNTRY_NAMES

Fixed = Literal["easy", "medium", "hard"]
Level = Literal["easy", "medium", "hard", "adaptive"]
Kind = Literal[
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
KINDS: tuple[Kind, ...] = (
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
)
# Kinds that came later: only for apps that say they know them, as the others can't show them.
NEWER: tuple[Kind, ...] = KINDS[KINDS.index("names") :]
# About the player's own scrobbles: only asked of one playing alone.
ALONE: tuple[Kind, ...] = ("history",)

QUESTIONS = 10
CHOICES = 4
SECONDS = 20
# Points: right, plus up to as many again for speed (the share of the time left).
RIGHT = 100
SPEED = 100

# What each kind of question needs before it's asked: subjects with the facts it asks about.
NEEDS: dict[Kind, int] = {
    "members": 4,  # bands with members listed
    "album_year": 8,  # studio albums with a year
    "lyrics": 8,  # tracks with lyrics
    "country": 4,  # countries among the artists
    "started": 4,  # artists with their years active
    "cover": 8,  # albums with a cover
    "names": 4,  # well-known bands with their members' names
    "life": 4,  # well-known musicians with a birthday
    "released": 4,  # well-known artists with albums from several years
    "backwards": 8,  # hits with a file to play
    "tracklist": 4,  # well-known artists' studio albums, with every track
    "covers": 8,  # albums with a cover
    "originals": 8,  # covers of other artists' songs
    "next_line": 8,  # tracks with lyrics
    "longest": 8,  # hits
    "history": 4,  # what the player has scrobbled enough of
    "number_one": 12,  # chart number ones (Play's Today in music reads the charts)
}
# How much the player's scrobbles count beside popularity in how familiar something is.
SCROBBLE_SHARE = 0.6
# How hard a question is, from 0 (the easiest) to 1: each fixed level's questions are made as
# hard as the middle of its third.
HARDNESS: dict[Fixed, float] = {"easy": 1 / 6, "medium": 1 / 2, "hard": 5 / 6}
# Year choices: how far apart, by level.
YEAR_STEPS: dict[Fixed, tuple[int, int]] = {"easy": (4, 8), "medium": (2, 4), "hard": (1, 2)}
# Album covers: which question, by level (at random, these often): whose album it is (the
# artists to choose from), which album (albums by different artists), or which of an
# artist's albums (the hardest).
COVER_FORMS: dict[Fixed, dict[str, float]] = {
    "easy": {"artist": 0.75, "album": 0.25},
    "medium": {"artist": 0.25, "album": 0.6, "same_artist": 0.15},
    "hard": {"album": 0.5, "same_artist": 0.5},
}
# How a cover is hidden at first, and how much, by level; it all comes back as time runs out.
# In pieces that have changed places (so many a side), under squares lifted one by one (so many
# a side), from close up (so many times), in big dots (so many across), or through a hole (its
# radius, per cent of the cover's side). "blur" is the clients' own.
MASKS: dict[str, dict[Fixed, float]] = {
    "blur": {"easy": 1, "medium": 1, "hard": 1},
    "tiles": {"easy": 3, "medium": 4, "hard": 5},
    "squares": {"easy": 3, "medium": 4, "hard": 5},
    "zoom": {"easy": 3, "medium": 5, "hard": 8},
    "dots": {"easy": 10, "medium": 7, "hard": 5},
    "hole": {"easy": 22, "medium": 16, "hard": 11},
}
# Births and deaths: which question, by level (at random, these often).
LIFE_FORMS: dict[Fixed, dict[str, float]] = {
    "easy": {"born": 0.4, "died": 0.4, "who": 0.2},
    "medium": {"born": 0.35, "died": 0.35, "who": 0.3},
    "hard": {"born": 0.25, "died": 0.25, "who": 0.5},
}
# A band's first names: so many of them.
FIRST_NAMES = (3, 5)
# An artist's albums' years: so many of them.
ALBUM_YEARS = (3, 4)
# The longest track: how much shorter the others are, by level (seconds).
LONGER: dict[Fixed, int] = {"easy": 120, "medium": 60, "hard": 20}
# The player's scrobbles: the right choice has this many times the others', and was first
# scrobbled so many days before them.
MORE: dict[Fixed, float] = {"easy": 3, "medium": 1.7, "hard": 1.2}
BEFORE: dict[Fixed, int] = {"easy": 700, "medium": 240, "hard": 45}
# Who plays what: how each instrument is asked about.
PLAYS = {
    "drums": "the drums",
    "bass": "the bass",
    "guitar": "the guitar",
    "keyboards": "the keyboards",
    "saxophone": "the saxophone",
    "trumpet": "the trumpet",
    "violin": "the violin",
}
# Number ones: wrong choices this many years from the right one, by level (any, if too few).
NUMBER_ONE_YEARS: dict[Fixed, tuple[int, int]] = {
    "easy": (8, 99),
    "medium": (3, 12),
    "hard": (0, 3),
}
# How often a question is asked the other way round.
REVERSED = 0.4
# Wrong choices are about as well known as the right one: from the nearest so many.
ALIKE = 24
# Which charts a track topped: a chart's list must go on this long after it did, and a gap in
# the list has to be this far from it.
CHART_ROOM = dt.timedelta(days=365)
# Countries that take a "the".
WITH_THE = {"AE", "BS", "DO", "GB", "GM", "MV", "NL", "PH", "US"}
# The charts as questions name them.
CHART_NAMES = {
    "billboard": "the Billboard Hot 100",
    "uk": "the UK singles chart",
    "se": "Sverigetopplistan",
}
CHART_SHORT = {"billboard": "Billboard", "uk": "the UK", "se": "Sweden"}

# The adaptive level: where a player starts (0 to 1), and how it moves. A wrong answer takes
# it down ADAPTIVE_DOWN; a right one up a quarter of that, so it settles where four in five
# are right. A right answer within QUICK of the time counts more, so quick players go higher.
ADAPTIVE_START = 0.4
ADAPTIVE_TARGET = 0.8
ADAPTIVE_DOWN = 0.2
ADAPTIVE_UP = ADAPTIVE_DOWN * (1 - ADAPTIVE_TARGET) / ADAPTIVE_TARGET
QUICK = 0.4
QUICK_UP = ADAPTIVE_UP * 1.6
# An adaptive game's bank: up to this many questions of each kind, spread over how familiar.
BANK_EACH = 16
# Choosing the next one: a kind asked already counts as this much further from the level.
KIND_ASKED = 0.08


def tier(hardness: float) -> Fixed:
    """The fixed level a hardness (0 to 1) falls in."""
    return "easy" if hardness < 1 / 3 else "medium" if hardness < 2 / 3 else "hard"


# A lyric line asked about: this many words.
LINE_WORDS = (4, 14)
# How many lines are shown, by level: this many, or (where a track has no such run) at least so.
LINES: dict[Fixed, tuple[int, int]] = {"easy": (4, 2), "medium": (2, 1), "hard": (1, 1)}
# Lyrics are only asked about for hits: the library's most popular artists (this share of them,
# and never more than so many), and this share of its tracks. Each level reaches so far into
# both, and takes over where the one before ends.
TOP_SHARE = 0.1
TOP_ARTISTS = 100
REACH: dict[Fixed, float] = {"easy": 0.25, "medium": 0.5, "hard": 1.0}
# A level goes on until it has this many tracks (a third of them all, in a small library).
HITS_LEAST = 24
# A track's first line is often its best known: it's asked about for this share of a level's
# tracks, the most popular (at least so many of them, but never more than half).
OPENING_SHARE = 0.05
OPENINGS_LEAST = 12
# Well-known artists to ask about: at least this many, however few a tenth is.
STARS_LEAST = 24


@dataclass(frozen=True)
class Familiar:
    """How well the player knows something: their scrobbles of it and its popularity."""

    scrobbles: int = 0
    popularity: float = 0  # (its score: humpback.sync.places)


@dataclass(frozen=True)
class ArtistFacts:
    key: int
    title: str
    thumb: str | None
    familiar: Familiar = Familiar()
    country: str | None = None  # ISO code
    started: int | None = None  # the first year of their first active period
    # A band's members as MusicBrainz lists them: (mbid, name, photo address or None).
    members: tuple[tuple[str, str, str | None], ...] = ()
    # A band (MusicBrainz: a group, orchestra, or choir), True; one person, False; None: not
    # known. It only changes how questions about them are worded.
    group: bool | None = None
    # The names of the members it has now (empty: it's split up, or it isn't known).
    now: tuple[str, ...] = ()
    # What its members play, as MusicBrainz lists it, by their MBID (missing: not known).
    plays: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    born: dt.date | None = None  # one person's
    died: dt.date | None = None


@dataclass(frozen=True)
class AlbumFacts:
    key: int
    title: str
    thumb: str | None
    artist: int
    year: int | None
    familiar: Familiar = Familiar()
    # Its cover with the words on it hidden (a path too), when there are any and it's known where.
    covered: str | None = None

    @property
    def asked(self) -> str | None:
        """Its cover as a question about it shows it."""
        return self.covered or self.thumb

    @property
    def whole(self) -> str | None:
        """Its cover once that's answered (None: the same)."""
        return self.thumb if self.covered else None


@dataclass(frozen=True)
class NumberOneFacts:
    """A chart's number one, from the week it got there until the next one's."""

    chart: str  # "billboard", "uk", "se"
    starts: dt.date
    ends: dt.date
    title: str
    artist: str  # as the chart credits it
    names: frozenset[str]  # each of its artists, normalised (to tell artists apart)
    familiar: Familiar = Familiar()
    # Asked about: not when its end isn't sure (the latest, or before a gap in the list, whose
    # `ends` is then later than it may be). Every run counts in telling wrong choices apart.
    asked: bool = True

    @property
    def song(self) -> tuple[str, str]:
        return folded(self.title), folded(self.artist)


@dataclass(frozen=True)
class TrackFacts:
    key: int
    title: str
    artist: int
    thumb: str | None
    lyrics: str  # plain text, one line each
    familiar: Familiar = Familiar()
    opening: bool = False  # ask about its first line, if that's one to ask about
    hardness: float | None = None  # its place among the hits (None: by how familiar it is)


@dataclass(frozen=True)
class SoundFacts:
    """A track with a file to play, among its level's hits."""

    key: int
    title: str
    artist: int
    level: Fixed
    familiar: Familiar = Familiar()
    ms: int = 0  # how long it is


@dataclass(frozen=True)
class OriginalFacts:
    """A cover of another artist's song."""

    key: int
    title: str
    artist: str  # who plays it here
    original: str  # whose song it is
    familiar: Familiar = Familiar()


@dataclass(frozen=True)
class Choice:
    label: str
    sub: str | None = None
    picture: str | None = None  # a library picture's path (thumb)
    whole: str | None = None  # the picture once answered, when it isn't the same
    photo: str | None = None  # an address of its own (a band member's photo)
    country: str | None = None  # ISO code: shown with its flag


@dataclass(frozen=True)
class Scrobbled:
    """Something the player has scrobbled: how many times, or the day of the first."""

    choice: Choice
    value: float


@dataclass(frozen=True)
class HistoryFacts:
    """One entry of a list of the player's scrobbles, to ask about: the right choice is
    `entries[at]`, and the wrong ones come after it (with fewer, or first scrobbled later)."""

    name: str  # the list's ("artists:2024")
    prompt: str
    entries: tuple[Scrobbled, ...]  # the right way round: the most, or the earliest, first
    at: int
    first: bool = False  # by the first scrobble's day, not by how many

    @property
    def familiar(self) -> Familiar:
        return Familiar(popularity=-self.at)


@dataclass
class QuizData:
    artists: dict[int, ArtistFacts] = field(default_factory=dict)
    albums: list[AlbumFacts] = field(default_factory=list)  # studio albums with a year
    covers: list[AlbumFacts] = field(default_factory=list)  # studio albums with a cover
    # Those whose cover is all but one colour: never asked about by it.
    plain: list[AlbumFacts] = field(default_factory=list)
    tracks: list[TrackFacts] = field(default_factory=list)
    number_ones: list[NumberOneFacts] = field(default_factory=list)
    sounds: list[SoundFacts] = field(default_factory=list)  # hits, the best known first
    # Well-known artists' studio albums with every track: (its title, its title without
    # "(Live)" and the like), by album.
    tracklists: dict[int, tuple[tuple[str, str], ...]] = field(default_factory=dict)
    originals: list[OriginalFacts] = field(default_factory=list)
    history: list[HistoryFacts] = field(default_factory=list)
    kinds: tuple[Kind, ...] = KINDS  # the ones the player's app can show
    this_year: int = field(default_factory=lambda: dt.datetime.now(dt.UTC).year)
    # Lyrics: a big library has too many to read for each game, so `tracks` can be some of
    # them: `lyrics_count` is then how many there are, and `lyric_subjects` the ones to ask
    # about (already chosen for the level); the rest are there for wrong choices.
    lyrics_count: int | None = None
    lyric_subjects: set[int] | None = None

    def bands(self) -> list[ArtistFacts]:
        return [a for a in self.artists.values() if len(a.members) >= 2]

    def with_country(self) -> list[ArtistFacts]:
        return [a for a in self.artists.values() if a.country]

    def with_start(self) -> list[ArtistFacts]:
        return [a for a in self.artists.values() if a.started]

    def stars(self, able: Callable[[ArtistFacts], bool]) -> list[ArtistFacts]:
        """The well-known artists there's something to ask about: those among the library's
        most popular (as for lyrics, `hits`), or its first few when that's hardly any."""
        ranked = sorted(
            self.artists.values(), key=lambda a: (-a.familiar.popularity, -a.familiar.scrobbles)
        )
        top = min(TOP_ARTISTS, TOP_SHARE * len(ranked))
        found = [(place, a) for place, a in enumerate(ranked, start=1) if able(a)]
        return [a for i, (place, a) in enumerate(found) if place <= top or i < STARS_LEAST]

    def named_bands(self) -> list[ArtistFacts]:
        return self.stars(lambda a: bool(first_names(a)))

    def lives(self) -> list[ArtistFacts]:
        return self.stars(lambda a: a.born is not None and a.group is not True)

    def years_of(self) -> dict[int, list[int]]:
        """The years of each artist's studio albums, in order."""
        years: dict[int, set[int]] = {}
        for album in self.albums:
            if album.year is not None:
                years.setdefault(album.artist, set()).add(album.year)
        return {artist: sorted(theirs) for artist, theirs in years.items()}

    def releasing(self) -> list[ArtistFacts]:
        years = self.years_of()
        return self.stars(lambda a: len(years.get(a.key, ())) >= ALBUM_YEARS[0])

    def listed(self) -> list[AlbumFacts]:
        """The albums whose tracks can be asked about."""
        return [a for a in self.covers_and_albums() if a.key in self.tracklists]

    def covers_and_albums(self) -> list[AlbumFacts]:
        return list({a.key: a for a in [*self.covers, *self.plain, *self.albums]}.values())

    def have(self, kind: Kind) -> int:
        """How much there is to ask this kind of question about (see NEEDS)."""
        if kind == "members":
            return len(self.bands())
        if kind == "album_year":
            return len(self.albums)
        if kind in ("lyrics", "next_line"):
            return len(self.tracks) if self.lyrics_count is None else self.lyrics_count
        if kind == "country":
            return len({a.country for a in self.with_country()})
        if kind in ("cover", "covers"):
            return len(self.covers)
        if kind == "tracklist":
            return len(self.listed())
        if kind == "originals":
            return len(self.originals)
        if kind == "history":
            return len(self.history)
        if kind == "number_one":
            return len(self.charted())
        if kind == "names":
            return len(self.named_bands())
        if kind == "life":
            return len(self.lives())
        if kind == "released":
            return len(self.releasing())
        if kind in ("backwards", "longest"):
            return len(self.sounds)
        return len(self.with_start())

    def charted(self) -> list[NumberOneFacts]:
        """The number ones to ask about."""
        return [n for n in self.number_ones if n.asked]

    def ready(self) -> list[Kind]:
        return [k for k in self.kinds if self.have(k) >= NEEDS[k]]


@dataclass(frozen=True)
class Question:
    kind: Kind
    prompt: str
    choices: list[Choice]
    answer: int
    subject: str  # what it's about ("artist:12", "album:7"): not asked about twice in a game
    quote: str | None = None
    picture: str | None = None
    whole: str | None = None  # the picture once answered, when it isn't the same
    hardness: float = 0.5  # 0 (the easiest) to 1: for the adaptive level
    mask: dict[str, Any] | None = None  # how the picture is hidden (see MASKS)
    sound: bool = False  # it has a sound to play (the subject's)

    def public(self) -> dict[str, Any]:
        """What the player sees: everything but the answer."""
        return {
            "kind": self.kind,
            "prompt": self.prompt,
            "quote": self.quote,
            "picture": self.picture,
            "whole": self.whole,
            "choices": [c.__dict__ for c in self.choices],
            "mask": self.mask,
            "sound": self.sound,
        }


def points(right: bool, ms: int) -> int:
    """A question's points: right, and how quickly (`ms` of the SECONDS it had)."""
    if not right:
        return 0
    left = max(0.0, 1 - max(0, ms) / (SECONDS * 1000))
    return RIGHT + round(SPEED * left)


# --- how familiar ------------------------------------------------------------------------------


def _percentiles(values: Sequence[float]) -> list[float]:
    """Each value's place among them, 0 (the least) to 1 (the most); ties share a place."""
    if not values:
        return []
    ordered = sorted(values)
    n = len(ordered)
    if n == 1:
        return [1.0]
    first: dict[float, int] = {}
    last: dict[float, int] = {}
    for i, v in enumerate(ordered):
        first.setdefault(v, i)
        last[v] = i
    return [((first[v] + last[v]) / 2) / (n - 1) for v in values]


def by_level[T](
    items: Sequence[T], familiar: Callable[[T], Familiar], level: Fixed
) -> tuple[list[T], list[T]]:
    """The items for a level, and the rest: the most familiar third for easy, the middle
    third for medium, the least familiar for hard (by scrobbles and popularity, as
    percentiles)."""
    items = list(items)
    if len(items) < 3:
        return items, []
    known = [familiar(i) for i in items]
    plays = _percentiles([k.scrobbles for k in known])
    popular = _percentiles([k.popularity for k in known])
    score = [
        SCROBBLE_SHARE * p + (1 - SCROBBLE_SHARE) * q for p, q in zip(plays, popular, strict=True)
    ]
    ranked = sorted(range(len(items)), key=lambda i: -score[i])
    third = len(items) / 3
    start, end = {
        "easy": (0, third),
        "medium": (third, 2 * third),
        "hard": (2 * third, len(items)),
    }[level]
    chosen = set(ranked[round(start) : round(end)])
    return [items[i] for i in ranked if i in chosen], [
        items[i] for i in range(len(items)) if i not in chosen
    ]


def unfamiliarity[T](items: Sequence[T], familiar: Callable[[T], Familiar]) -> list[float]:
    """Each item's place from the most familiar (0) to the least (1), as `by_level` ranks them."""
    n = len(items)
    if n < 2:
        return [0.5] * n
    known = [familiar(i) for i in items]
    plays = _percentiles([k.scrobbles for k in known])
    popular = _percentiles([k.popularity for k in known])
    score = [
        SCROBBLE_SHARE * p + (1 - SCROBBLE_SHARE) * q for p, q in zip(plays, popular, strict=True)
    ]
    out = [0.0] * n
    for place, i in enumerate(sorted(range(n), key=lambda i: -score[i])):
        out[i] = place / (n - 1)
    return out


def hits[T](
    tracks: Sequence[T],
    familiar: Callable[[T], Familiar],
    song: Callable[[T], tuple[int, str]],
    artists: Mapping[int, Familiar],
) -> dict[Fixed, list[T]]:
    """The tracks whose lyrics each level asks about, the best known first. How well known one
    is comes from its popularity and its artist's, whichever is the lesser: a hit by an artist
    few know is no easier than an obscure track by a famous one. The player's scrobbles only
    decide between equals. `song`: a track's artist and title (a song that's on several
    albums counts once)."""

    def known(f: Familiar) -> tuple[float, int]:
        return -f.popularity, -f.scrobbles

    top = max(1.0, min(TOP_ARTISTS, TOP_SHARE * len(artists)))
    artist_place = {
        key: place / top
        for place, key in enumerate(sorted(artists, key=lambda k: known(artists[k])), start=1)
    }
    # How far down each is, 1 being as far as the hardest level reaches.
    down: dict[tuple[int, str], tuple[float, T]] = {}
    share = max(1.0, TOP_SHARE * len(tracks))
    for place, track in enumerate(sorted(tracks, key=lambda t: known(familiar(t))), start=1):
        by = song(track)
        if by[0] in artist_place:
            down.setdefault(by, (max(artist_place[by[0]], place / share), track))
    ranked = sorted(down.values(), key=lambda d: d[0])
    least = min(HITS_LEAST, math.ceil(len(ranked) / 3))
    out: dict[Fixed, list[T]] = {}
    start = 0
    for level, reach in REACH.items():
        end = max(start + least, sum(1 for far, _ in ranked if far <= reach))
        out[level] = [track for _, track in ranked[start:end]]
        start = min(end, len(ranked))
    return out


def openings[T](level: Sequence[T]) -> Sequence[T]:
    """The tracks of a level (the best known first) whose first line can be asked about."""
    n = max(OPENINGS_LEAST, math.ceil(OPENING_SHARE * len(level)))
    return level[: min(n, math.ceil(len(level) / 2))]


# --- the questions ---------------------------------------------------------------------------


def _years(year: int, hard: float, rng: random.Random, latest: int) -> tuple[list[int], int]:
    """Four years, one of them `year`, evenly apart (wider when easier), none after `latest`."""
    low, high = YEAR_STEPS[tier(hard)]
    step = rng.randint(low, high)
    # Its place among the four: late enough that none comes after `latest`.
    room_after = max(0, (latest - year) // step)
    place = max(rng.randrange(CHOICES), CHOICES - 1 - room_after)
    return [year + step * (i - place) for i in range(CHOICES)], place


def _shuffled(right: Choice, wrong: list[Choice], rng: random.Random) -> tuple[list[Choice], int]:
    choices = [right, *wrong]
    rng.shuffle(choices)
    return choices, choices.index(right)


def _alike[T: (ArtistFacts, AlbumFacts)](
    pool: list[T], to: Familiar, rng: random.Random
) -> list[T]:
    """The pool's most like something in how popular they are, in any order: a well-known name
    among three nobody's heard of would give itself away."""
    near = sorted(pool, key=lambda x: abs(x.familiar.popularity - to.popularity))[:ALIKE]
    rng.shuffle(near)
    return near


def _which_artist(
    kind: Kind,
    prompt: str,
    artist: ArtistFacts,
    others: list[ArtistFacts],
    rng: random.Random,
    subject: str | None = None,
) -> Question | None:
    """A question whose answer is the artist: with three others, each proven wrong already."""
    wrong: list[ArtistFacts] = []
    for a in _alike(others, artist.familiar, rng):
        if all(not _same_artist(a.title, x.title) for x in [artist, *wrong]):
            wrong.append(a)
    if len(wrong) < CHOICES - 1:
        return None
    choices, answer = _shuffled(
        Choice(label=artist.title, picture=artist.thumb),
        [Choice(label=a.title, picture=a.thumb) for a in wrong[: CHOICES - 1]],
        rng,
    )
    return Question(
        kind=kind,
        prompt=prompt,
        choices=choices,
        answer=answer,
        subject=subject or f"artist:{artist.key}",
    )


def member_of_question(
    data: QuizData, band: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which band has X been a member of?": the band, and three whose lists of members don't
    have them (by MusicBrainz ID or by name). Not someone the band is named after."""
    title = set(folded(band.title).split())
    members = [m for m in band.members if folded(m[1]) and not set(folded(m[1]).split()) & title]
    if not members:
        return None
    mbid, name, _ = rng.choice(members)

    def has(other: ArtistFacts) -> bool:
        return any(m[0] == mbid or folded(m[1]) == folded(name) for m in other.members)

    # (Nor one with their name in its own: it's likely theirs, whatever its list says.)
    others = [
        b
        for b in data.bands()
        if b.key != band.key
        and not has(b)
        and not set(folded(name).split()) & {*folded(b.title).split()}
    ]
    return _which_artist("members", f"Which band has {name} been a member of?", band, others, rng)


def members_question(
    data: QuizData, band: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Who has been a member of X?": one of its listed members, and three people listed in
    other bands who aren't in its list (by MusicBrainz ID or by name)."""
    ids = {m[0] for m in band.members}
    names = {m[1].casefold() for m in band.members}
    others: dict[str, tuple[str, str | None, str]] = {}
    for other in data.bands():
        if other.key == band.key:
            continue
        for mbid, name, photo in other.members:
            if mbid not in ids and name.casefold() not in names:
                others.setdefault(mbid, (name, photo, other.title))
    pool = sorted(others.items())
    if len(pool) < CHOICES - 1:
        return None
    rng.shuffle(pool)
    wrong: list[Choice] = []
    seen: set[str] = set()
    for _, (name, photo, _band) in pool:
        if name.casefold() in seen:
            continue
        seen.add(name.casefold())
        wrong.append(Choice(label=name, photo=photo))
        if len(wrong) == CHOICES - 1:
            break
    if len(wrong) < CHOICES - 1:
        return None
    _, name, photo = rng.choice(band.members)
    choices, answer = _shuffled(Choice(label=name, photo=photo), wrong, rng)
    return Question(
        kind="members",
        prompt=f"Who has been a member of {band.title}?",
        choices=choices,
        answer=answer,
        subject=f"artist:{band.key}",
        picture=band.thumb,
    )


def instruments_of(listed: Sequence[str]) -> set[str]:
    """Which of PLAYS a member's listed instruments come to ("drums (drum set)": the drums)."""
    found: set[str] = set()
    for name in (n.casefold() for n in listed):
        if name in ("bass", "double bass", "upright bass") or "bass guitar" in name:
            found.add("bass")
        elif "guitar" in name:
            found.add("guitar")
        elif ("drum" in name and "machine" not in name) or "percussion" in name:
            found.add("drums")
        elif any(x in name for x in ("keyboard", "synth", "piano", "organ", "mellotron")):
            found.add("keyboards")
        else:
            found |= {x for x in ("saxophone", "trumpet", "violin") if x in name}
    return found


def plays_question(
    data: QuizData, band: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Who plays the drums in X?": the one member listed with them, and three of the others,
    each listed with something else. A singer with nothing else listed may well play the guitar
    or the keyboards too, so isn't a wrong choice for those."""
    listed = [(m, instruments_of(band.plays[m[0]])) for m in band.members if band.plays.get(m[0])]
    able: list[tuple[str, tuple[str, str, str | None], list[tuple[str, str, str | None]]]] = []
    for what in PLAYS:
        who = [m for m, theirs in listed if what in theirs]
        others = [
            m
            for m, theirs in listed
            if what not in theirs and (theirs or what not in ("guitar", "keyboards"))
        ]
        if len(who) == 1 and len({folded(m[1]) for m in others}) >= CHOICES - 1:
            able.append((what, who[0], others))
    if not able:
        return None
    what, right, others = rng.choice(able)
    rng.shuffle(others)
    wrong = {folded(m[1]): m for m in others if folded(m[1]) != folded(right[1])}
    if len(wrong) < CHOICES - 1:
        return None
    choices, answer = _shuffled(
        Choice(label=right[1], photo=right[2]),
        [Choice(label=m[1], photo=m[2]) for m in list(wrong.values())[: CHOICES - 1]],
        rng,
    )
    verb = "plays" if right[1] in band.now else "has played"
    return Question(
        kind="members",
        prompt=f"Who {verb} {PLAYS[what]} in {band.title}?",
        choices=choices,
        answer=answer,
        subject=f"artist:{band.key}",
        picture=band.thumb,
    )


def both_bands_question(
    data: QuizData, band: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Who has been in both X and Y?": someone in both lists of members, and three who are in
    one of them and not the other (by MusicBrainz ID or by name)."""
    ids = {m[0]: m for m in band.members}
    shared = [
        (other, m)
        for other in data.bands()
        if other.key != band.key and not _same_artist(other.title, band.title)
        for m in other.members
        if m[0] in ids
    ]
    if not shared:
        return None
    other, right = rng.choice(shared)
    in_one = {folded(m[1]) for m in band.members}
    in_other = {folded(m[1]) for m in other.members}
    other_ids = {m[0] for m in other.members}
    wrong = {
        folded(m[1]): m
        for m in (*band.members, *other.members)
        if (m[0] in ids) != (m[0] in other_ids)
        and (folded(m[1]) in in_one) != (folded(m[1]) in in_other)
    }
    if len(wrong) < CHOICES - 1:
        return None
    # (Some from each band, where there are.)
    pool = list(wrong.values())
    rng.shuffle(pool)
    pool.sort(key=lambda m: m[0] in ids)
    mixed = [pool[0], pool[-1], *pool[1:-1]][: CHOICES - 1]
    choices, answer = _shuffled(
        Choice(label=right[1], photo=right[2]),
        [Choice(label=m[1], photo=m[2]) for m in mixed],
        rng,
    )
    return Question(
        kind="members",
        prompt=f"Who has been in both {band.title} and {other.title}?",
        choices=choices,
        answer=answer,
        subject=f"artist:{band.key}",
    )


def first_names(band: ArtistFacts) -> tuple[str, ...]:
    """What a band's members are called, those it has now (else all of them): none when there
    are too few to go by, or one of them is in the band's own name."""
    names = band.now if len(band.now) >= FIRST_NAMES[0] else tuple(m[1] for m in band.members)
    firsts = tuple(n.split()[0] for n in names if n.strip())
    title = set(folded(band.title).split())
    if len(firsts) < FIRST_NAMES[0] or any(set(folded(n).split()) & title for n in names):
        return ()
    return firsts


def _listed(names: Sequence[str]) -> str:
    return f"{', '.join(names[:-1])}, and {names[-1]}"


def names_question(
    data: QuizData, band: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which band's members are called James, Kirk, Robert, and Lars?": the band, and three
    whose listed members, past ones too, have at most half of those names between them."""
    firsts = list(first_names(band))
    if not firsts:
        return None
    if len(firsts) > FIRST_NAMES[1]:
        firsts = [firsts[i] for i in sorted(rng.sample(range(len(firsts)), FIRST_NAMES[1]))]
    asked = {folded(n) for n in firsts}

    def shares(other: ArtistFacts) -> int:
        return len(asked & {folded(m[1].split()[0]) for m in other.members if m[1].strip()})

    others = [
        b
        for b in data.named_bands()
        if b.key != band.key
        and not _same_artist(b.title, band.title)
        and shares(b) * 2 <= len(asked)
    ]
    if len(others) < CHOICES - 1:
        return None
    choices, answer = _shuffled(
        Choice(label=band.title, picture=band.thumb),
        [Choice(label=b.title, picture=b.thumb) for b in rng.sample(others, CHOICES - 1)],
        rng,
    )
    now = len(band.now) >= FIRST_NAMES[0]
    return Question(
        kind="names",
        prompt=f"Which band's members are called {_listed(firsts)}?"
        if now
        else f"Which band had members called {_listed(firsts)}?",
        choices=choices,
        answer=answer,
        subject=f"names:{band.key}",
    )


def called_question(
    data: QuizData, band: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "What are the members of Metallica called?": their first names, and those of three other
    bands. At most half of a wrong choice's names are any member's, past ones too."""
    firsts = list(first_names(band))
    if not firsts:
        return None
    theirs = {folded(m[1].split()[0]) for m in band.members if m[1].strip()}
    theirs |= {folded(n) for n in firsts}
    count = min(len(firsts), FIRST_NAMES[1])

    def some(names: Sequence[str]) -> list[str]:
        few = min(len(names), count)
        return [names[i] for i in sorted(rng.sample(range(len(names)), few))]

    wrong: list[list[str]] = []
    others = _alike([b for b in data.named_bands() if b.key != band.key], band.familiar, rng)
    # (As many names as the right one has, where there are: the length mustn't tell.)
    others.sort(key=lambda b: len(first_names(b)) < count)
    for b in others:
        names = some(first_names(b))
        asked = {folded(n) for n in names}
        if len(asked & theirs) * 2 <= len(asked) and all(
            asked != {folded(n) for n in w} for w in wrong
        ):
            wrong.append(names)
        if len(wrong) == CHOICES - 1:
            break
    if len(wrong) < CHOICES - 1:
        return None
    choices, answer = _shuffled(
        Choice(label=_listed(some(firsts))), [Choice(label=_listed(w)) for w in wrong], rng
    )
    now = len(band.now) >= FIRST_NAMES[0]
    return Question(
        kind="names",
        prompt=f"What {'are' if now else 'were'} the members of {band.title} called?",
        choices=choices,
        answer=answer,
        subject=f"names:{band.key}",
        picture=band.thumb,
    )


def life_question(
    data: QuizData, person: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """When a well-known musician was born or died, or who was born on a day (the wrong
    choices' birthdays are known, and other days)."""
    if person.born is None:
        return None
    forms = dict(LIFE_FORMS[tier(hard)])
    if person.died is None:
        del forms["died"]
    others = [
        p
        for p in data.lives()
        if p.born and p.born != person.born and not _same_artist(p.title, person.title)
    ]
    if len(others) < CHOICES - 1:
        del forms["who"]
    form = rng.choices(list(forms), weights=list(forms.values()))[0]
    if form == "who":
        choices, answer = _shuffled(
            Choice(label=person.title, picture=person.thumb),
            [Choice(label=p.title, picture=p.thumb) for p in rng.sample(others, CHOICES - 1)],
            rng,
        )
        prompt = f"Who was born on {_date(person.born)}?"
    else:
        day = person.died if form == "died" and person.died else person.born
        years, answer = _years(day.year, hard, rng, data.this_year)
        choices = [Choice(label=str(y)) for y in years]
        prompt = (
            f"When did {person.title} die?"
            if form == "died"
            else (f"When was {person.title} born?")
        )
    return Question(
        kind="life",
        prompt=prompt,
        choices=choices,
        answer=answer,
        subject=f"life:{person.key}",
        picture=None if form == "who" else person.thumb,
    )


def released_question(
    data: QuizData, artist: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Who released albums in 1970, 1971, 1973, and 1975?": the artist, and three who hadn't
    started out by the first of those years. (An album that isn't in the library can't be ruled
    out, so having none from a year here proves nothing.) The nearer their start, the harder."""
    all_years = data.years_of()
    years = all_years.get(artist.key, [])
    if len(years) < ALBUM_YEARS[0]:
        return None
    count = min(len(years), ALBUM_YEARS[1])
    start = rng.randrange(len(years) - count + 1)
    asked = years[start : start + count]
    others = [
        a
        for a in data.artists.values()
        if a.started is not None
        and a.started > asked[0]
        and a.key != artist.key
        and min(all_years.get(a.key, [a.started])) > asked[0]
        and not _same_artist(a.title, artist.title)
    ]
    if len(others) < CHOICES - 1:
        return None
    # From the nearest to the furthest: a third of them for each level.
    others.sort(key=lambda a: a.started or 0)
    third = max(CHOICES - 1, math.ceil(len(others) / 3))
    from_ = {"hard": 0, "medium": third, "easy": len(others) - third}[tier(hard)]
    near = others[min(from_, len(others) - third) :][:third]
    choices, answer = _shuffled(
        Choice(label=artist.title, picture=artist.thumb),
        [
            Choice(label=a.title, picture=a.thumb)
            for a in _alike(near, artist.familiar, rng)[: CHOICES - 1]
        ],
        rng,
    )
    return Question(
        kind="released",
        prompt=f"Who released albums in {_listed([str(y) for y in asked])}?",
        choices=choices,
        answer=answer,
        subject=f"released:{artist.key}",
    )


def backwards_question(
    data: QuizData, track: SoundFacts, rng: random.Random, hard: float
) -> Question | None:
    """A hit's intro, played backwards: which track it is, of four hits by different artists."""
    by = {track.artist}
    titles = {folded(track.title)}
    wrong: list[SoundFacts] = []
    others = [s for s in data.sounds if s.key != track.key]
    rng.shuffle(others)
    others.sort(key=lambda s: s.level != track.level)
    for s in others:
        if s.artist in by or folded(s.title) in titles or s.artist not in data.artists:
            continue
        by.add(s.artist)
        titles.add(folded(s.title))
        wrong.append(s)
        if len(wrong) == CHOICES - 1:
            break
    if len(wrong) < CHOICES - 1 or track.artist not in data.artists:
        return None

    def choice(s: SoundFacts) -> Choice:
        return Choice(label=s.title, sub=data.artists[s.artist].title)

    choices, answer = _shuffled(choice(track), [choice(s) for s in wrong], rng)
    return Question(
        kind="backwards",
        prompt="Which track is this, played backwards?",
        choices=choices,
        answer=answer,
        subject=f"sound:{track.key}",
        sound=True,
    )


def album_year_question(
    data: QuizData, album: AlbumFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "When did X come out?": four years, the album's among them."""
    artist = data.artists.get(album.artist)
    assert album.year is not None
    years, answer = _years(album.year, hard, rng, data.this_year)
    by = f" by {artist.title}" if artist else ""
    return Question(
        kind="album_year",
        prompt=f"When did {album.title}{by} come out?",
        choices=[Choice(label=str(y)) for y in years],
        answer=answer,
        subject=f"album:{album.key}",
        picture=album.thumb,
    )


def _years_apart[T](pool: list[T], year: Callable[[T], int], asked: int, hard: float) -> list[T]:
    """Those the level's number of years from the one asked about, or any other year when
    that's too few to choose from."""
    low, high = YEAR_STEPS[tier(hard)]
    other = [x for x in pool if year(x) != asked]
    near = [x for x in other if low <= abs(year(x) - asked) <= high * 2]
    return near if len(near) >= CHOICES * 2 else other


def album_of_year_question(
    data: QuizData, album: AlbumFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which album came out in 1991?": the album, and three from other years."""
    assert album.year is not None
    pool = [a for a in data.albums if a.artist in data.artists]
    others = _years_apart(pool, lambda a: a.year or 0, album.year, hard)
    wrong: list[AlbumFacts] = []
    for a in _alike(others, album.familiar, rng):
        if all(not _same_title(a.title, x.title) for x in [album, *wrong]):
            wrong.append(a)
    if len(wrong) < CHOICES - 1 or album.artist not in data.artists:
        return None

    def choice(a: AlbumFacts) -> Choice:
        return Choice(label=a.title, sub=data.artists[a.artist].title, picture=a.thumb)

    choices, answer = _shuffled(choice(album), [choice(a) for a in wrong[: CHOICES - 1]], rng)
    return Question(
        kind="album_year",
        prompt=f"Which album came out in {album.year}?",
        choices=choices,
        answer=answer,
        subject=f"album:{album.key}",
    )


def first_album_question(
    data: QuizData, album: AlbumFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which of these albums came out first?": the album, and three from later years (the
    harder, the sooner after it)."""
    assert album.year is not None
    year = album.year
    if album.artist not in data.artists:
        return None
    low, high = YEAR_STEPS[tier(hard)]
    later = [a for a in data.albums if a.artist in data.artists and a.year and a.year >= year + low]
    near = [a for a in later if a.year and a.year <= year + high * CHOICES]
    pool = near if len(near) >= CHOICES * 2 else later
    wrong: list[AlbumFacts] = []
    for a in _alike(pool, album.familiar, rng):
        if all(not _same_title(a.title, x.title) for x in [album, *wrong]):
            wrong.append(a)
    if len(wrong) < CHOICES - 1:
        return None

    def choice(a: AlbumFacts) -> Choice:
        return Choice(label=a.title, sub=data.artists[a.artist].title, picture=a.thumb)

    choices, answer = _shuffled(choice(album), [choice(a) for a in wrong[: CHOICES - 1]], rng)
    return Question(
        kind="album_year",
        prompt="Which of these albums came out first?",
        choices=choices,
        answer=answer,
        subject=f"album:{album.key}",
    )


def started_in_question(
    data: QuizData, artist: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Who started out in 1981?": the artist, and three who started in other years."""
    assert artist.started is not None
    others = _years_apart(data.with_start(), lambda a: a.started or 0, artist.started, hard)
    return _which_artist("started", f"Who started out in {artist.started}?", artist, others, rng)


def started_question(
    data: QuizData, artist: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "When did X start out?": four years, the start of their first active period among them."""
    assert artist.started is not None
    years, answer = _years(artist.started, hard, rng, data.this_year)
    return Question(
        kind="started",
        prompt=f"When did {artist.title} start out?",
        choices=[Choice(label=str(y)) for y in years],
        answer=answer,
        subject=f"artist:{artist.key}",
        picture=artist.thumb,
    )


def _where_from(artist: ArtistFacts) -> str:
    """The country question, worded for a band or a person (agreeing either way when not known)."""
    if artist.group is None:
        return f"Where did {artist.title} start out?"
    return f"Where {'are' if artist.group else 'is'} {artist.title} from?"


def country_question(
    data: QuizData, artist: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Where are X from?" (a person: "is"; not known: "Where did X start out?"): their country
    and the three others closest to it in how many of the library's artists are from there
    (ties at random), so a country many are from comes with others many are from too."""
    assert artist.country is not None
    counts = Counter(a.country for a in data.with_country() if a.country)
    mine = counts.pop(artist.country, 0)
    if len(counts) < CHOICES - 1:
        return None
    countries = sorted(counts)
    rng.shuffle(countries)
    closest = sorted(countries, key=lambda c: abs(counts[c] - mine))[: CHOICES - 1]
    wrong = [Choice(label=c, country=c) for c in closest]
    choices, answer = _shuffled(Choice(label=artist.country, country=artist.country), wrong, rng)
    return Question(
        kind="country",
        prompt=_where_from(artist),
        choices=choices,
        answer=answer,
        subject=f"artist:{artist.key}",
        picture=artist.thumb,
    )


def from_country_question(
    data: QuizData, artist: ArtistFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which of these is from Sweden?": the artist, and three known to be from elsewhere."""
    name = COUNTRY_NAMES.get(artist.country or "")
    if name is None:
        return None
    others = [a for a in data.with_country() if a.country != artist.country]
    the = "the " if artist.country in WITH_THE else ""
    return _which_artist("country", f"Which of these is from {the}{name}?", artist, others, rng)


_NOT_WORDS = re.compile(r"[^\w\s]")


def folded(text: str) -> str:
    """A line as it's compared: lower case, no punctuation, single spaces."""
    return " ".join(_NOT_WORDS.sub(" ", text.casefold()).split())


def _gives_away(track: TrackFacts, line: str) -> bool:
    """A line that has the track's title in it, or isn't sung ("[Chorus]")."""
    title = folded(track.title)
    return line.startswith(("[", "(")) or bool(title and title in folded(line))


def _words(line: str) -> int:
    return len(folded(line).split())


def lyric_lines(track: TrackFacts, count: int = 1) -> list[str]:
    """The track's lines worth asking about, `count` in a row at a time: long enough to tell
    apart, not too long to read, all different, and without the track's title in them (that
    would give it away)."""
    lines = [line.strip() for line in track.lyrics.splitlines()]
    low, high = LINE_WORDS
    out: list[str] = []
    for start in range(len(lines) - count + 1):
        run = lines[start : start + count]
        words = [_words(line) for line in run]
        # (A short line is fine among others, but not all of them short; and none is empty.)
        if min(words) < 1 or max(words) > high or sum(words) < low * min(count, 2):
            continue
        if any(_gives_away(track, line) for line in run) or len({*map(folded, run)}) < count:
            continue
        if (text := "\n".join(run)) not in out:
            out.append(text)
    return out


def opening_line(track: TrackFacts, artist: str | None) -> str | None:
    """The very first line, if it's one to ask about (some files start with a credit)."""
    first = next((line for x in track.lyrics.splitlines() if (line := x.strip())), "")
    if not (LINE_WORDS[0] <= _words(first) <= LINE_WORDS[1]) or _gives_away(track, first):
        return None
    if ":" in first or (artist and folded(artist) and folded(artist) in folded(first)):
        return None
    return first


def lyrics_question(
    data: QuizData, track: TrackFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which track has these lines?": more of them the easier it is, or a well-known track's
    first line. The choices are the track, and three whose lyrics are known and have none of
    the lines (the same artist's first, so the artist doesn't give it away)."""
    by = data.artists.get(track.artist)
    quote = opening_line(track, by.title if by else None) if track.opening else None
    prompt = "Which track starts with this line?"
    if quote is None:
        most, least = LINES[tier(hard)]
        runs: list[str] = []
        for count in range(most, least - 1, -1):
            if runs := lyric_lines(track, count):
                break
        if not runs:
            return None
        quote = rng.choice(runs)
        prompt = "Which track has these lines?" if "\n" in quote else "Which track has this line?"
    wanted = [folded(line) for line in quote.splitlines()]
    title = folded(track.title)

    def has_none(t: TrackFacts) -> bool:
        lyrics = folded(t.lyrics)
        return not any(line in lyrics for line in wanted)

    others = [
        t for t in data.tracks if t.key != track.key and folded(t.title) != title and has_none(t)
    ]
    same = [t for t in others if t.artist == track.artist]
    rest = [t for t in others if t.artist != track.artist]
    rng.shuffle(same)
    rng.shuffle(rest)
    wrong: list[TrackFacts] = []
    titles = {title}
    for t in same + rest:
        if folded(t.title) in titles:
            continue
        titles.add(folded(t.title))
        wrong.append(t)
        if len(wrong) == CHOICES - 1:
            break
    if len(wrong) < CHOICES - 1:
        return None

    def choice(t: TrackFacts) -> Choice:
        artist = data.artists.get(t.artist)
        return Choice(label=t.title, sub=artist.title if artist else None, picture=t.thumb)

    choices, answer = _shuffled(choice(track), [choice(t) for t in wrong], rng)
    return Question(
        kind="lyrics",
        prompt=prompt,
        quote=quote,
        choices=choices,
        answer=answer,
        subject=f"track:{track.key}",
    )


def next_line_question(
    data: QuizData, track: TrackFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "What comes next in X?": a line and the one after it, and three others of the track's
    that never follow it."""
    lines = [line.strip() for line in track.lyrics.splitlines()]
    sung = [line for line in lines if line]
    after: dict[str, set[str]] = {}
    for line, following in itertools.pairwise(sung):
        after.setdefault(folded(line), set()).add(folded(following))
    low, high = LINE_WORDS

    def fair(line: str) -> bool:
        return low <= _words(line) <= high and not line.startswith(("[", "("))

    # (Only lines with nothing between them: a gap may be a verse left out.)
    pairs = [
        (a, b)
        for a, b in itertools.pairwise(lines)
        if fair(a) and fair(b) and folded(a) != folded(b)
    ]
    rng.shuffle(pairs)
    for line, right in pairs[:12]:
        never = {
            folded(x): x
            for x in sung
            if fair(x) and folded(x) not in after[folded(line)] and folded(x) != folded(line)
        }
        if len(never) < CHOICES - 1:
            continue
        artist = data.artists.get(track.artist)
        choices, answer = _shuffled(
            Choice(label=right),
            [Choice(label=x) for x in rng.sample(list(never.values()), CHOICES - 1)],
            rng,
        )
        return Question(
            kind="next_line",
            prompt=f"What comes next in {track.title}{f' by {artist.title}' if artist else ''}?",
            quote=line,
            choices=choices,
            answer=answer,
            subject=f"next:{track.key}",
        )
    return None


def _titled(title: str, name: str) -> bool:
    """Whether one of them has the other in it ("Aladdin Sane" says which album it's on)."""
    a, b = f" {folded(title)} ", f" {folded(name)} "
    return a in b or b in a


def album_of_track_question(
    data: QuizData, album: AlbumFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which album is X on?": the album, and three others of the artist's without the track
    (nor another version of it)."""
    artist = data.artists.get(album.artist)
    if artist is None:
        return None
    theirs = [a for a in data.listed() if a.artist == album.artist and a.key != album.key]
    tracks = [t for t in data.tracklists[album.key] if not _titled(t[0], album.title)]
    rng.shuffle(tracks)
    rng.shuffle(theirs)
    for title, core in tracks[:8]:
        on = [a for a in theirs if core in {c for _, c in data.tracklists[a.key]}]
        wrong: list[AlbumFacts] = []
        for a in theirs:
            if a in on or _titled(title, a.title):
                continue
            if all(not _same_title(a.title, x.title) for x in [album, *on, *wrong]):
                wrong.append(a)
        if len(wrong) < CHOICES - 1:
            continue
        choices, answer = _shuffled(
            Choice(label=album.title, picture=album.thumb),
            [Choice(label=a.title, picture=a.thumb) for a in wrong[: CHOICES - 1]],
            rng,
        )
        return Question(
            kind="tracklist",
            prompt=f"Which album is {title} by {artist.title} on?",
            choices=choices,
            answer=answer,
            subject=f"tracks:{album.key}",
        )
    return None


def not_on_album_question(
    data: QuizData, album: AlbumFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which of these isn't on X?": a track from another of the artist's albums, that isn't on
    this one (nor on another edition of it), and three that are."""
    artist = data.artists.get(album.artist)
    if artist is None:
        return None
    theirs = [a for a in data.listed() if a.artist == album.artist]
    same = [a for a in theirs if _same_title(a.title, album.title)]
    here = {core for a in same for _, core in data.tracklists[a.key]}
    odd = {
        core: title
        for a in theirs
        if a not in same
        for title, core in data.tracklists[a.key]
        if core not in here and not _titled(title, album.title) and not _titled(title, a.title)
    }
    on = {
        core: title for title, core in data.tracklists[album.key] if not _titled(title, album.title)
    }
    if not odd or len(on) < CHOICES - 1:
        return None
    choices, answer = _shuffled(
        Choice(label=rng.choice(list(odd.values()))),
        [Choice(label=t) for t in rng.sample(list(on.values()), CHOICES - 1)],
        rng,
    )
    return Question(
        kind="tracklist",
        prompt=f"Which of these isn't on {album.title} by {artist.title}?",
        choices=choices,
        answer=answer,
        subject=f"tracks:{album.key}",
        picture=album.thumb,
    )


def original_question(
    data: QuizData, track: OriginalFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "X by Y is a cover. Whose song is it?": the original artist, and three other artists
    with songs that have been covered (never one some other cover of it is credited to)."""
    title = _song_title(track.title)
    named = [o.original for o in data.originals if _song_title(o.title) == title]
    if any(not _same_artist(n, track.original) for n in named):
        return None  # (the covers don't agree)
    if _titled(track.title, track.original):
        return None
    pool = [
        o
        for o in data.originals
        if not _same_artist(o.original, track.original)
        and not _same_artist(o.original, track.artist)
    ]
    pool.sort(key=lambda o: abs(o.familiar.popularity - track.familiar.popularity))
    near = pool[: ALIKE * 2]
    rng.shuffle(near)
    wrong: list[str] = []
    for o in near:
        if all(not _same_artist(o.original, w) for w in wrong):
            wrong.append(o.original)
        if len(wrong) == CHOICES - 1:
            break
    if len(wrong) < CHOICES - 1:
        return None
    choices, answer = _shuffled(Choice(label=track.original), [Choice(label=w) for w in wrong], rng)
    return Question(
        kind="originals",
        prompt=f"{track.title} by {track.artist} is a cover. Whose song is it?",
        choices=choices,
        answer=answer,
        subject=f"original:{track.key}",
    )


def longest_question(
    data: QuizData, track: SoundFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which of these is the longest?": a hit, and three that are shorter by a good deal. (As
    long as the player's own files of them are.)"""
    if track.artist not in data.artists:
        return None
    gap = LONGER[tier(hard)] * 1000
    pool = [
        s
        for s in data.sounds
        if s.key != track.key and s.artist in data.artists and s.ms <= track.ms - gap
    ]
    pool.sort(key=lambda s: -s.ms)
    # (The nearest in length, but some to choose from.)
    near = pool[:ALIKE]
    rng.shuffle(near)
    wrong: list[SoundFacts] = []
    for s in near:
        if all(folded(s.title) != folded(x.title) for x in [track, *wrong]):
            wrong.append(s)
    if len(wrong) < CHOICES - 1:
        return None

    def choice(s: SoundFacts) -> Choice:
        return Choice(label=s.title, sub=data.artists[s.artist].title)

    choices, answer = _shuffled(choice(track), [choice(s) for s in wrong[: CHOICES - 1]], rng)
    return Question(
        kind="longest",
        prompt="Which of these tracks is the longest?",
        choices=choices,
        answer=answer,
        subject=f"long:{track.key}",
    )


def history_question(
    data: QuizData, asked: HistoryFacts, rng: random.Random, hard: float
) -> Question | None:
    """What the player has scrobbled the most (in a year, or ever), or first: with three they've
    clearly scrobbled less, or that came clearly later."""
    level = tier(hard)
    right = asked.entries[asked.at]

    def clear(other: Scrobbled) -> bool:
        if asked.first:
            return other.value >= right.value + BEFORE[level]
        return right.value >= other.value * MORE[level] and right.value >= other.value + 3

    after = [e for e in asked.entries[asked.at + 1 :] if clear(e)]
    if len(after) < CHOICES - 1:
        return None
    # (The nearest: the easier levels' gaps have made those far enough already.)
    wrong = [e.choice for e in rng.sample(after[:10], min(len(after), CHOICES - 1))]
    choices, answer = _shuffled(right.choice, wrong, rng)
    return Question(
        kind="history",
        prompt=asked.prompt,
        choices=choices,
        answer=answer,
        subject=f"history:{asked.name}:{asked.at}",
    )


def _same_title(a: str, b: str) -> bool:
    """The same title, or one an edition of the other ("Ten" and "Ten (Deluxe)")."""
    fa, fb = folded(a), folded(b)
    return fa == fb or fa.startswith(f"{fb} ") or fb.startswith(f"{fa} ")


def _same_artist(a: str, b: str) -> bool:
    fa, fb = folded(a), folded(b)
    return fa == fb or fa in fb or fb in fa


def cover_mask(rng: random.Random, hard: float) -> dict[str, Any]:
    """How a cover is hidden, one of the ways at random. `order`: the pieces' places (piece n
    starts where order[n] belongs, never at home), or the order squares are lifted in."""
    way = rng.choice(list(MASKS))
    amount = MASKS[way][tier(hard)]
    order: list[int] = []
    if way in ("tiles", "squares"):
        order = list(range(int(amount) ** 2))
        rng.shuffle(order)
        if way == "tiles":
            # (One step along a random round: every piece moves.)
            along = dict(zip(order, order[1:] + order[:1], strict=True))
            order = [along[i] for i in range(len(order))]
    return {
        "way": way,
        "amount": amount,
        "order": order,
        "x": round(rng.uniform(0.25, 0.75), 3),
        "y": round(rng.uniform(0.25, 0.75), 3),
    }


def cover_question(
    data: QuizData, album: AlbumFacts, rng: random.Random, hard: float
) -> Question | None:
    """An album's cover, hidden at first (`cover_mask`): whose album it is, which album (by
    different artists), or which of the artist's albums (by level, at random). The wrong choices are
    other albums in the library, not by this artist (or by them but with another title)."""
    artist = data.artists.get(album.artist)
    if artist is None or not album.thumb:
        return None
    forms = COVER_FORMS[tier(hard)]
    form = rng.choices(list(forms), weights=list(forms.values()))[0]
    choices: list[Choice] = []
    if form == "same_artist":
        theirs = [
            a
            for a in data.covers
            if a.artist == album.artist
            and a.key != album.key
            and not _same_title(a.title, album.title)
        ]
        rng.shuffle(theirs)
        wrong: list[AlbumFacts] = []
        for a in theirs:
            if all(not _same_title(a.title, w.title) for w in wrong):
                wrong.append(a)
            if len(wrong) == CHOICES - 1:
                break
        if len(wrong) == CHOICES - 1:
            choices, answer = _shuffled(
                Choice(label=album.title), [Choice(label=a.title) for a in wrong], rng
            )
            prompt = f"Which album by {artist.title} is this?"
        else:
            form = "album"
    if form == "album":
        others = [
            a
            for a in data.covers
            if a.artist != album.artist
            and a.artist in data.artists
            and not _same_artist(data.artists[a.artist].title, artist.title)
            and not _same_title(a.title, album.title)
        ]
        rng.shuffle(others)
        picked: list[AlbumFacts] = []
        for a in others:
            if all(not _same_title(a.title, w.title) for w in picked):
                picked.append(a)
            if len(picked) == CHOICES - 1:
                break
        if len(picked) < CHOICES - 1:
            return None
        choices, answer = _shuffled(
            Choice(label=album.title, sub=artist.title),
            [Choice(label=a.title, sub=data.artists[a.artist].title) for a in picked],
            rng,
        )
        prompt = "Which album is this?"
    elif form == "artist":
        names = sorted(
            {
                data.artists[a.artist].title
                for a in data.covers
                if a.artist in data.artists
                and not _same_artist(data.artists[a.artist].title, artist.title)
            }
        )
        if len(names) < CHOICES - 1:
            return None
        choices, answer = _shuffled(
            Choice(label=artist.title),
            [Choice(label=n) for n in rng.sample(names, CHOICES - 1)],
            rng,
        )
        prompt = "Whose album is this?"
    return Question(
        kind="cover",
        prompt=prompt,
        choices=choices,
        answer=answer,
        subject=f"album:{album.key}",
        picture=album.asked,
        whole=album.whole,
        mask=cover_mask(rng, hard),
    )


def which_cover_question(
    data: QuizData, album: AlbumFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "Which is the cover of X?": four covers, hidden at first in the same way, and named only
    by their number. The harder, the likelier they're all by the same artist."""
    artist = data.artists.get(album.artist)
    if artist is None or not album.thumb:
        return None
    pool = [
        a
        for a in data.covers
        if a.thumb and a.thumb != album.thumb and not _same_title(a.title, album.title)
    ]
    same = [a for a in pool if a.artist == album.artist]
    others = [a for a in pool if a.artist != album.artist]
    rng.shuffle(same)
    ordered = _alike(others, album.familiar, rng)
    ordered = same + ordered if rng.random() < hard else ordered + same
    wrong: list[AlbumFacts] = []
    for a in ordered:
        if all(a.thumb != w.thumb and not _same_title(a.title, w.title) for w in wrong):
            wrong.append(a)
    if len(wrong) < CHOICES - 1:
        return None
    shown = [album, *wrong[: CHOICES - 1]]
    rng.shuffle(shown)
    return Question(
        kind="covers",
        prompt=f"Which is the cover of {album.title} by {artist.title}?",
        choices=[
            Choice(label=f"Cover {n}", picture=a.asked, whole=a.whole)
            for n, a in enumerate(shown, start=1)
        ],
        answer=shown.index(album),
        subject=f"album:{album.key}",
        mask=cover_mask(rng, hard),
    )


def _date(day: dt.date) -> str:
    return f"{day.day} {calendar.month_name[day.month]} {day.year}"


def _month(day: dt.date) -> str:
    return f"{calendar.month_name[day.month]} {day.year}"


def _add_months(day: dt.date, months: int) -> dt.date:
    """The first of the month `months` after `day`'s."""
    n = day.year * 12 + day.month - 1 + months
    return dt.date(n // 12, n % 12 + 1, 1)


def _near_first(
    candidates: list[NumberOneFacts], around: dt.date, hard: float, rng: random.Random
) -> list[NumberOneFacts]:
    """The candidates the level's number of years from `around` first (shuffled), then the
    rest (shuffled)."""
    low, high = NUMBER_ONE_YEARS[tier(hard)]
    near = [c for c in candidates if low <= abs(c.starts.year - around.year) <= high]
    rest = [c for c in candidates if c not in near]
    rng.shuffle(near)
    rng.shuffle(rest)
    return near + rest


def number_one_question(
    data: QuizData, no1: NumberOneFacts, rng: random.Random, hard: float
) -> Question | None:
    """A chart's number one: which track was number one on a day in its run (a chart has one
    number one at a time, so any other track wasn't), or who had a number one in a few
    months around it (the wrong artists had none on that chart in those months)."""
    chart = CHART_NAMES.get(no1.chart, no1.chart)
    same_chart = [n for n in data.number_ones if n.chart == no1.chart]
    if rng.random() < 0.5:
        months = rng.randint(3, 5)
        anchor = no1.starts + dt.timedelta(days=rng.randrange((no1.ends - no1.starts).days))
        first = _add_months(anchor, -rng.randrange(months))
        after = _add_months(first, months)
        names = set().union(*(n.names for n in same_chart if n.starts < after and n.ends > first))
        artists: list[NumberOneFacts] = []
        for n in _near_first([n for n in same_chart if not (n.names & names)], first, hard, rng):
            if all(not (n.names & a.names) for a in artists):
                artists.append(n)
            if len(artists) == CHOICES - 1:
                break
        if len(artists) == CHOICES - 1:
            choices, answer = _shuffled(
                Choice(label=no1.artist), [Choice(label=a.artist) for a in artists], rng
            )
            last = _add_months(first, months - 1)
            return Question(
                kind="number_one",
                prompt=(
                    f"Who had a number one on {chart} between {_month(first)} and {_month(last)}?"
                ),
                choices=choices,
                answer=answer,
                subject=f"no1:{no1.chart}:{no1.starts.isoformat()}",
            )
    day = no1.starts + dt.timedelta(days=rng.randrange((no1.ends - no1.starts).days))
    tracks: list[NumberOneFacts] = []
    songs = {no1.song}
    for n in _near_first([n for n in same_chart if n.song != no1.song], day, hard, rng):
        if n.song not in songs and folded(n.title) != folded(no1.title):
            songs.add(n.song)
            tracks.append(n)
        if len(tracks) == CHOICES - 1:
            break
    if len(tracks) < CHOICES - 1:
        return None
    choices, answer = _shuffled(
        Choice(label=no1.title, sub=no1.artist),
        [Choice(label=t.title, sub=t.artist) for t in tracks],
        rng,
    )
    return Question(
        kind="number_one",
        prompt=f"Which track was number one on {chart} on {_date(day)}?",
        choices=choices,
        answer=answer,
        subject=f"no1:{no1.chart}:{no1.starts.isoformat()}",
    )


_BRACKETED = re.compile(r"\([^)]*\)|\[[^]]*\]")


def _song_title(title: str) -> str:
    return folded(_BRACKETED.sub(" ", title)) or folded(title)


def _is_song(a: NumberOneFacts, b: NumberOneFacts) -> bool:
    """Surely the same track: its title, and one of its artists."""
    return _song_title(a.title) == _song_title(b.title) and bool(a.names & b.names)


def _may_be_song(a: NumberOneFacts, b: NumberOneFacts) -> bool:
    """Perhaps the same track, spelled or credited another way (each chart has its own): too
    alike to say that it isn't."""
    ta, tb = _song_title(a.title), _song_title(b.title)
    return _same_title(ta, tb) or bool(a.names & b.names and set(ta.split()) & set(tb.split()))


def number_one_when_question(
    data: QuizData, no1: NumberOneFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "When was X number one on the UK singles chart?": the year it got there, and three in
    which it wasn't there at any time (nor may have been: a gap in the list)."""
    chart = CHART_NAMES.get(no1.chart, no1.chart)
    years, answer = _years(no1.starts.year, hard, rng, data.this_year)
    for n in data.number_ones:
        if n.chart != no1.chart or not (not n.asked or _may_be_song(no1, n)):
            continue
        if any(n.starts.year <= y <= n.ends.year for y in years if y != no1.starts.year):
            return None
    return Question(
        kind="number_one",
        prompt=f"When was {no1.title} by {no1.artist} number one on {chart}?",
        choices=[Choice(label=str(y)) for y in years],
        answer=answer,
        subject=f"no1:{no1.chart}:{no1.starts.isoformat()}",
    )


def topped(data: QuizData, no1: NumberOneFacts) -> frozenset[str] | None:
    """The charts a track has been number one on, or None when that isn't sure for each: it's
    too recent, close to a gap in a chart's list, or like a number one it may be."""
    on = {no1.chart}
    for chart in {n.chart for n in data.number_ones} - on:
        runs = [n for n in data.number_ones if n.chart == chart]
        if any(_is_song(no1, n) for n in runs):
            on.add(chart)
            continue
        last = max(runs, key=lambda n: n.starts)
        if last.starts < no1.ends + CHART_ROOM or any(_may_be_song(no1, n) for n in runs):
            return None
        for n in runs:
            gap = not n.asked and n is not last
            if gap and n.starts < no1.ends + CHART_ROOM and n.ends > no1.starts - CHART_ROOM:
                return None
    return frozenset(on)


def number_one_where_question(
    data: QuizData, no1: NumberOneFacts, rng: random.Random, hard: float
) -> Question | None:
    """ "On which charts has X been number one on?": one of the player's charts, two, or all of
    them. Only with three charts (two make too few choices)."""
    charts = [c for c in CHART_NAMES if any(n.chart == c for n in data.number_ones)]
    if len(charts) < 3 or no1.chart not in charts or (on := topped(data, no1)) is None:
        return None

    def label(some: frozenset[str]) -> str:
        names = [CHART_NAMES[c] for c in charts if c in some]
        text = f"Only {names[0]}" if len(names) == 1 else " and ".join(names)
        if len(names) == len(charts):
            return f"All three: {_listed([CHART_SHORT[c] for c in charts])}"
        return text[0].upper() + text[1:]

    every = [
        frozenset(c for i, c in enumerate(charts) if bits >> i & 1)
        for bits in range(1, 1 << len(charts))
    ]
    wrong = rng.sample([e for e in every if e != on], CHOICES - 1)
    choices, answer = _shuffled(
        Choice(label=label(on)), [Choice(label=label(w)) for w in wrong], rng
    )
    return Question(
        kind="number_one",
        prompt=f"On which charts has {no1.title} by {no1.artist} been number one?",
        choices=choices,
        answer=answer,
        subject=f"no1:{no1.chart}:{no1.starts.isoformat()}",
    )


def _all_subjects(data: QuizData, kind: Kind) -> list[Any]:
    """Everything a kind of question can be about (lyrics: the tracks chosen to ask about)."""
    if kind == "members":
        return data.bands()
    if kind == "album_year":
        return data.albums
    if kind in ("lyrics", "next_line"):
        if data.lyric_subjects is not None:
            return [t for t in data.tracks if t.key in data.lyric_subjects]
        return data.tracks
    if kind == "country":
        return data.with_country()
    if kind in ("cover", "covers"):
        return data.covers
    if kind == "tracklist":
        return data.listed()
    if kind == "originals":
        return data.originals
    if kind == "history":
        return data.history
    if kind == "number_one":
        return data.charted()
    if kind == "names":
        return data.named_bands()
    if kind == "life":
        return data.lives()
    if kind == "released":
        return data.releasing()
    if kind in ("backwards", "longest"):
        return data.sounds
    return data.with_start()


def _subjects(data: QuizData, kind: Kind, level: Fixed) -> tuple[list[Any], list[Any]]:
    """What to ask about: the level's subjects first, then the rest (when those run out)."""
    if kind in ("lyrics", "next_line") and data.lyric_subjects is not None:
        chosen = [t for t in data.tracks if t.key in data.lyric_subjects]
        return chosen, [t for t in data.tracks if t.key not in data.lyric_subjects]
    if kind == "history":
        return list(data.history), []  # (the levels are in how clear the difference is)
    if kind in ("backwards", "longest"):
        return [s for s in data.sounds if s.level == level], [
            s for s in data.sounds if s.level != level
        ]
    return by_level(_all_subjects(data, kind), lambda s: s.familiar, level)


type Builder = Callable[[QuizData, Any, random.Random, float], Question | None]


def _ways(*ways: tuple[Builder, float]) -> Builder:
    """One of several ways to ask about something, at random (this often each); another when
    that one can't be asked."""

    def build(data: QuizData, subject: Any, rng: random.Random, hard: float) -> Question | None:
        left = dict(ways)
        while left:
            way = rng.choices(list(left), weights=list(left.values()))[0]
            if (question := way(data, subject, rng, hard)) is not None:
                return question
            del left[way]
        return None

    return build


def _either(way: Builder, reverse: Builder) -> Builder:
    return _ways((way, 1 - REVERSED), (reverse, REVERSED))


BUILDERS: dict[Kind, Builder] = {
    "members": _ways(
        (members_question, 0.3),
        (member_of_question, 0.25),
        (plays_question, 0.25),
        (both_bands_question, 0.2),
    ),
    "album_year": _ways(
        (album_year_question, 0.45),
        (album_of_year_question, 0.3),
        (first_album_question, 0.25),
    ),
    "lyrics": lyrics_question,
    "country": _either(country_question, from_country_question),
    "started": _either(started_question, started_in_question),
    "cover": cover_question,
    "number_one": _ways(
        (number_one_question, 0.5),
        (number_one_when_question, 0.3),
        (number_one_where_question, 0.2),
    ),
    "names": _either(names_question, called_question),
    "life": life_question,
    "released": released_question,
    "backwards": backwards_question,
    "tracklist": _either(album_of_track_question, not_on_album_question),
    "covers": which_cover_question,
    "originals": original_question,
    "next_line": next_line_question,
    "longest": longest_question,
    "history": history_question,
}


def make_quiz(
    data: QuizData, level: Fixed, rng: random.Random | None = None, count: int = QUESTIONS
) -> list[Question]:
    """A game's questions: the kinds there's enough for, taken in turn, each subject once,
    from the level's subjects (the whole list when the level's run out)."""
    rng = rng or random.Random()  # noqa: S311 - a game, not a secret
    kinds = data.ready()
    if not kinds:
        return []
    rng.shuffle(kinds)
    pools: dict[Kind, list[Any]] = {}
    for kind in kinds:
        levelled, rest = _subjects(data, kind, level)
        rng.shuffle(levelled)
        rng.shuffle(rest)
        pools[kind] = levelled + rest
    out: list[Question] = []
    used: set[str] = set()
    turn = 0
    while len(out) < count and any(pools.values()):
        kind = kinds[turn % len(kinds)]
        turn += 1
        pool = pools[kind]
        while pool:
            subject = pool.pop(0)
            question = BUILDERS[kind](data, subject, rng, HARDNESS[level])
            if question is not None and question.subject not in used:
                used.add(question.subject)
                out.append(question)
                break
    return out


# --- the adaptive level ---------------------------------------------------------------------


def make_bank(data: QuizData, rng: random.Random | None = None) -> list[Question]:
    """An adaptive game's questions to choose from: of each kind, up to BANK_EACH, spread
    from the most familiar subjects to the least, each as hard as its subject is unfamiliar."""
    rng = rng or random.Random()  # noqa: S311 - a game, not a secret
    out: list[Question] = []
    used: set[str] = set()
    for kind in data.ready():
        subjects = _all_subjects(data, kind)
        hardness = unfamiliarity(subjects, lambda s: s.familiar)
        if kind in ("lyrics", "next_line"):
            hardness = [
                h if t.hardness is None else t.hardness
                for t, h in zip(subjects, hardness, strict=True)
            ]
        ranked = sorted(range(len(subjects)), key=lambda i: hardness[i])
        # BANK_EACH slices from the most familiar to the least: a question from each.
        slices = min(BANK_EACH, len(ranked))
        for n in range(slices):
            part = ranked[n * len(ranked) // slices : (n + 1) * len(ranked) // slices]
            rng.shuffle(part)
            for i in part[:3]:
                question = BUILDERS[kind](data, subjects[i], rng, hardness[i])
                if question is not None and question.subject not in used:
                    used.add(question.subject)
                    out.append(Question(**{**question.__dict__, "hardness": round(hardness[i], 3)}))
                    break
    return out


def pick_next(bank: Sequence[dict[str, Any]], level: float, asked: Sequence[str]) -> int | None:
    """Which of the bank's questions to ask next: the nearest to the player's level, a kind
    asked less in this game first (a kind asked counts as KIND_ASKED further for each time),
    and not the same kind twice in a row while there's another."""
    if not bank:
        return None
    counts = {k: asked.count(k) for k in set(asked)}
    last = asked[-1] if asked else None
    others = any(b["kind"] != last for b in bank)

    def distance(i: int) -> float:
        b = bank[i]
        again = 1.0 if others and b["kind"] == last else 0.0
        return abs(float(b["hardness"]) - level) + KIND_ASKED * counts.get(b["kind"], 0) + again

    return min(range(len(bank)), key=distance)


def next_level(level: float, right: bool, ms: int) -> float:
    """The player's adaptive level after an answer (0 to 1)."""
    if not right:
        level -= ADAPTIVE_DOWN
    elif ms <= QUICK * SECONDS * 1000:
        level += QUICK_UP
    else:
        level += ADAPTIVE_UP
    return round(min(1.0, max(0.0, level)), 4)
