"""The quiz (Play → Games): ten questions with four choices each, about the player's library.

Only what the data proves is asked. The right choice is a fact the data has, and each wrong
choice is proven wrong by the data too, not just missing from it: a wrong band member is a
listed member of another band and not in this band's list, a wrong track's lyrics are known
and don't have the line. Nothing is asked that missing data could make wrong ("the only…",
"the first…", "just two…").

The questions are made from `QuizData`, loaded by the route (`api.routes.quiz`): this module
reads nothing itself, so it's tested on plain data. Difficulty comes from how familiar each
subject is: the player's scrobbles of it and its popularity, as percentiles."""

from __future__ import annotations

import datetime as dt
import random
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

Level = Literal["easy", "medium", "hard"]
Kind = Literal["members", "album_year", "lyrics", "country", "started"]
KINDS: tuple[Kind, ...] = ("members", "album_year", "lyrics", "country", "started")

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
}
# How much the player's scrobbles count beside popularity in how familiar something is.
SCROBBLE_SHARE = 0.6
# Year choices: how far apart, by level.
YEAR_STEPS: dict[Level, tuple[int, int]] = {"easy": (4, 8), "medium": (2, 4), "hard": (1, 2)}
# A lyric line asked about: this many words.
LINE_WORDS = (4, 14)


@dataclass(frozen=True)
class Familiar:
    """How well the player knows something: their scrobbles of it and its popularity."""

    scrobbles: int = 0
    popularity: int = 0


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


@dataclass(frozen=True)
class AlbumFacts:
    key: int
    title: str
    thumb: str | None
    artist: int
    year: int
    familiar: Familiar = Familiar()


@dataclass(frozen=True)
class TrackFacts:
    key: int
    title: str
    artist: int
    thumb: str | None
    lyrics: str  # plain text, one line each
    familiar: Familiar = Familiar()


@dataclass
class QuizData:
    artists: dict[int, ArtistFacts] = field(default_factory=dict)
    albums: list[AlbumFacts] = field(default_factory=list)
    tracks: list[TrackFacts] = field(default_factory=list)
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
        return len(self.with_start())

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


def _percentiles(values: Sequence[int]) -> list[float]:
    """Each value's place among them, 0 (the least) to 1 (the most); ties share a place."""
    if not values:
        return []
    ordered = sorted(values)
    n = len(ordered)
    if n == 1:
        return [1.0]
    first: dict[int, int] = {}
    last: dict[int, int] = {}
    for i, v in enumerate(ordered):
        first.setdefault(v, i)
        last[v] = i
    return [((first[v] + last[v]) / 2) / (n - 1) for v in values]


def by_level[T](
    items: Sequence[T], familiar: Callable[[T], Familiar], level: Level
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


# --- the questions ---------------------------------------------------------------------------


def _years(year: int, level: Level, rng: random.Random, latest: int) -> tuple[list[int], int]:
    """Four years, one of them `year`, evenly apart (wider on easy), none after `latest`."""
    low, high = YEAR_STEPS[level]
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
    data: QuizData, band: ArtistFacts, rng: random.Random, level: Level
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
    data: QuizData, album: AlbumFacts, rng: random.Random, level: Level
) -> Question | None:
    """ "When did X come out?": four years, the album's among them."""
    artist = data.artists.get(album.artist)
    years, answer = _years(album.year, level, rng, data.this_year)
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
    data: QuizData, artist: ArtistFacts, rng: random.Random, level: Level
) -> Question | None:
    """ "When did X start out?": four years, the start of their first active period among them."""
    assert artist.started is not None
    years, answer = _years(artist.started, level, rng, data.this_year)
    return Question(
        kind="started",
        prompt=f"When did {artist.title} start out?",
        choices=[Choice(label=str(y)) for y in years],
        answer=answer,
        subject=f"artist:{artist.key}",
        picture=artist.thumb,
    )


def country_question(
    data: QuizData, artist: ArtistFacts, rng: random.Random, level: Level
) -> Question | None:
    """ "Where are X from?": their country and three others the library's artists are from."""
    assert artist.country is not None
    countries = sorted(
        {a.country for a in data.with_country() if a.country and a.country != artist.country}
    )
    if len(countries) < CHOICES - 1:
        return None
    wrong = [Choice(label=c, country=c) for c in rng.sample(countries, CHOICES - 1)]
    choices, answer = _shuffled(Choice(label=artist.country, country=artist.country), wrong, rng)
    return Question(
        kind="country",
        prompt=f"Where are {artist.title} from?",
        choices=choices,
        answer=answer,
        subject=f"artist:{artist.key}",
        picture=artist.thumb,
    )


_NOT_WORDS = re.compile(r"[^\w\s]")


def folded(text: str) -> str:
    """A line as it's compared: lower case, no punctuation, single spaces."""
    return " ".join(_NOT_WORDS.sub(" ", text.casefold()).split())


def lyric_lines(track: TrackFacts) -> list[str]:
    """The track's lines worth asking about: long enough to tell apart, not too long to read,
    and without the track's title in them (that would give it away)."""
    title = folded(track.title)
    out: list[str] = []
    for line in track.lyrics.splitlines():
        line = line.strip()
        words = len(folded(line).split())
        if not (LINE_WORDS[0] <= words <= LINE_WORDS[1]):
            continue
        if line.startswith(("[", "(")) or (title and title in folded(line)):
            continue
        if line not in out:
            out.append(line)
    return out


def lyrics_question(
    data: QuizData, track: TrackFacts, rng: random.Random, level: Level
) -> Question | None:
    """ "Which track has this line?": the track, and three whose lyrics are known and don't
    have it (the same artist's first, so the artist doesn't give it away)."""
    lines = lyric_lines(track)
    if not lines:
        return None
    line = rng.choice(lines)
    wanted = folded(line)
    title = folded(track.title)
    others = [
        t
        for t in data.tracks
        if t.key != track.key and folded(t.title) != title and wanted not in folded(t.lyrics)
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
        prompt="Which track has this line?",
        quote=line,
        choices=choices,
        answer=answer,
        subject=f"track:{track.key}",
    )


def _subjects(data: QuizData, kind: Kind, level: Level) -> tuple[list[Any], list[Any]]:
    """What to ask about: the level's subjects first, then the rest (when those run out)."""
    subjects: list[Any]
    if kind == "lyrics" and data.lyric_subjects is not None:
        chosen = [t for t in data.tracks if t.key in data.lyric_subjects]
        return chosen, [t for t in data.tracks if t.key not in data.lyric_subjects]
    if kind == "members":
        subjects = data.bands()
    elif kind == "album_year":
        subjects = data.albums
    elif kind == "lyrics":
        subjects = data.tracks
    elif kind == "country":
        subjects = data.with_country()
    else:
        subjects = data.with_start()
    return by_level(subjects, lambda s: s.familiar, level)


BUILDERS: dict[Kind, Callable[[QuizData, Any, random.Random, Level], Question | None]] = {
    "members": members_question,
    "album_year": album_year_question,
    "lyrics": lyrics_question,
    "country": country_question,
    "started": started_question,
}


def make_quiz(
    data: QuizData, level: Level, rng: random.Random | None = None, count: int = QUESTIONS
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
            question = BUILDERS[kind](data, subject, rng, level)
            if question is not None and question.subject not in used:
                used.add(question.subject)
                out.append(question)
                break
    return out
