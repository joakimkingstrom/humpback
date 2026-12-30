"""The quiz (Play → Games): ten questions with four choices each, about the player's library.

Only what the data proves is asked. The right choice is a fact the data has, and each wrong
choice is proven wrong by the data too, not just missing from it: a wrong band member is a
listed member of another band and not in this band's list, a wrong track's lyrics are known
and don't have the line. Nothing is asked that missing data could make wrong ("the only…",
"the first…", "just two…").

The questions are made from `QuizData`, loaded by the route (`api.routes.quiz`): this module
reads nothing itself, so it's tested on plain data. Difficulty comes from how familiar each
subject is: the player's scrobbles of it and its popularity, as percentiles. A fixed level
asks about its third of them; the adaptive level picks each next question by how the player
is doing, from a bank of questions spread over all of them. Lyrics are the exception: only
well-known tracks by well-known artists are asked about, at every level (`hits`)."""

from __future__ import annotations

import calendar
import datetime as dt
import math
import random
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

Fixed = Literal["easy", "medium", "hard"]
Level = Literal["easy", "medium", "hard", "adaptive"]
Kind = Literal["members", "album_year", "lyrics", "country", "started", "cover", "number_one"]
KINDS: tuple[Kind, ...] = (
    "members",
    "album_year",
    "lyrics",
    "country",
    "started",
    "cover",
    "number_one",
)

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
# Number ones: wrong choices this many years from the right one, by level (any, if too few).
NUMBER_ONE_YEARS: dict[Fixed, tuple[int, int]] = {
    "easy": (8, 99),
    "medium": (3, 12),
    "hard": (0, 3),
}
# The charts as questions name them.
CHART_NAMES = {
    "billboard": "the Billboard Hot 100",
    "uk": "the UK singles chart",
    "se": "Sverigetopplistan",
}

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


@dataclass(frozen=True)
class AlbumFacts:
    key: int
    title: str
    thumb: str | None
    artist: int
    year: int | None
    familiar: Familiar = Familiar()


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


@dataclass
class QuizData:
    artists: dict[int, ArtistFacts] = field(default_factory=dict)
    albums: list[AlbumFacts] = field(default_factory=list)  # studio albums with a year
    covers: list[AlbumFacts] = field(default_factory=list)  # studio albums with a cover
    tracks: list[TrackFacts] = field(default_factory=list)
    number_ones: list[NumberOneFacts] = field(default_factory=list)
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

    def have(self, kind: Kind) -> int:
        """How much there is to ask this kind of question about (see NEEDS)."""
        if kind == "members":
            return len(self.bands())
        if kind == "album_year":
            return len(self.albums)
        if kind == "lyrics":
            return len(self.tracks) if self.lyrics_count is None else self.lyrics_count
        if kind == "country":
            return len({a.country for a in self.with_country()})
        if kind == "cover":
            return len(self.covers)
        if kind == "number_one":
            return len(self.charted())
        return len(self.with_start())

    def charted(self) -> list[NumberOneFacts]:
        """The number ones to ask about."""
        return [n for n in self.number_ones if n.asked]

    def ready(self) -> list[Kind]:
        return [k for k in KINDS if self.have(k) >= NEEDS[k]]


@dataclass(frozen=True)
class Choice:
    label: str
    sub: str | None = None
    picture: str | None = None  # a library picture's path (thumb)
    photo: str | None = None  # an address of its own (a band member's photo)
    country: str | None = None  # ISO code: shown with its flag


@dataclass(frozen=True)
class Question:
    kind: Kind
    prompt: str
    choices: list[Choice]
    answer: int
    subject: str  # what it's about ("artist:12", "album:7"): not asked about twice in a game
    quote: str | None = None
    picture: str | None = None
    hardness: float = 0.5  # 0 (the easiest) to 1: for the adaptive level

    def public(self) -> dict[str, Any]:
        """What the player sees: everything but the answer."""
        return {
            "kind": self.kind,
            "prompt": self.prompt,
            "quote": self.quote,
            "picture": self.picture,
            "choices": [c.__dict__ for c in self.choices],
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


def _same_title(a: str, b: str) -> bool:
    """The same title, or one an edition of the other ("Ten" and "Ten (Deluxe)")."""
    fa, fb = folded(a), folded(b)
    return fa == fb or fa.startswith(f"{fb} ") or fb.startswith(f"{fa} ")


def _same_artist(a: str, b: str) -> bool:
    fa, fb = folded(a), folded(b)
    return fa == fb or fa in fb or fb in fa


def cover_question(
    data: QuizData, album: AlbumFacts, rng: random.Random, hard: float
) -> Question | None:
    """An album's cover, blurred at first: whose album it is, which album (by different
    artists), or which of the artist's albums (by level, at random). The wrong choices are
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
        picture=album.thumb,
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


def _all_subjects(data: QuizData, kind: Kind) -> list[Any]:
    """Everything a kind of question can be about (lyrics: the tracks chosen to ask about)."""
    if kind == "members":
        return data.bands()
    if kind == "album_year":
        return data.albums
    if kind == "lyrics":
        if data.lyric_subjects is not None:
            return [t for t in data.tracks if t.key in data.lyric_subjects]
        return data.tracks
    if kind == "country":
        return data.with_country()
    if kind == "cover":
        return data.covers
    if kind == "number_one":
        return data.charted()
    return data.with_start()


def _subjects(data: QuizData, kind: Kind, level: Fixed) -> tuple[list[Any], list[Any]]:
    """What to ask about: the level's subjects first, then the rest (when those run out)."""
    if kind == "lyrics" and data.lyric_subjects is not None:
        chosen = [t for t in data.tracks if t.key in data.lyric_subjects]
        return chosen, [t for t in data.tracks if t.key not in data.lyric_subjects]
    return by_level(_all_subjects(data, kind), lambda s: s.familiar, level)


BUILDERS: dict[Kind, Callable[[QuizData, Any, random.Random, float], Question | None]] = {
    "members": members_question,
    "album_year": album_year_question,
    "lyrics": lyrics_question,
    "country": country_question,
    "started": started_question,
    "cover": cover_question,
    "number_one": number_one_question,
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
        if kind == "lyrics":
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
