"""The two listening tests that decide whether our own sonic analysis is good enough to build
on (with humpback.sonic_compare's overlap, the three measurements of the gate).

**Which follows better?** A track, then two that could come next: one Plex's analysis picked,
one ours did, in an order the listener can't tell them by. Both picks are from the same place
in each one's list of nearest tracks, never by the first track's own artist (anyone's nearest
are full of those, and they'd say nothing), and never the same track. The first track is
drawn with a lean towards ones the listener has played and rated: easier to judge.

**Which is heavier?** Two tracks, both rock of some kind, and the listener says which is
heavier (or that they're about the same). The answers teach a dial: a weight for each of the
analysis's numbers, so that any track gets a place between soft and heavy. How good the dial
is, is how often it agrees with answers it wasn't taught with. Several sets of numbers are
tried, and the best is the dial."""

from __future__ import annotations

import asyncio
import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import and_, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from humpback import sonic_file, sonic_words, work_pool
from humpback.db.models import (
    ItemTag,
    PlexSonicTrack,
    PlexTrackNeighbour,
    SonicFollowRound,
    SonicHeavierRound,
    SonicOwnDial,
    Tag,
    Track,
    TrackAnalysis,
    UserItemState,
)
from humpback.library.queries import long_enough

# --- which follows better? -------------------------------------------------------------

# The picks are each list's nth nearest, n drawn from the first few.
PLACES = 3
SEEDS_TRIED = 12
# A genre needs this many answers before it's shown on its own.
GENRE_LEAST = 10
# The latest picks flagged as odd that are listed.
ODD_SHOWN = 30


def _known() -> Any:
    """How much likelier a track is to be the one a round is about, for being one this
    listener knows: what follows a track well is easier to say of one that's familiar. One
    never played or rated counts 1; twenty plays and five stars, about 6."""
    plays = func.greatest(
        func.coalesce(UserItemState.view_count, 0), func.coalesce(UserItemState.listens, 0)
    )
    return 1 + func.ln(1 + plays) + func.coalesce(UserItemState.user_rating, 0) / 5


async def _plex_nearest(db: AsyncSession, library_id: int, item_key: int) -> list[int]:
    other = aliased(PlexSonicTrack)
    rows = await db.scalars(
        select(other.item_key)
        .select_from(PlexSonicTrack)
        .join(PlexTrackNeighbour, PlexTrackNeighbour.track_id == PlexSonicTrack.id)
        .join(other, other.id == PlexTrackNeighbour.neighbour_id)
        .where(PlexSonicTrack.library_id == library_id, PlexSonicTrack.item_key == item_key)
        .order_by(PlexTrackNeighbour.position)
    )
    return list(rows)


async def _genres(db: AsyncSession, library_id: int, artist_key: int | None) -> list[str]:
    if artist_key is None:
        return []
    rows = await db.scalars(
        select(Tag.name)
        .join(ItemTag, ItemTag.tag_id == Tag.id)
        .where(
            ItemTag.library_id == library_id,
            ItemTag.item_key == artist_key,
            Tag.kind == "genre",
        )
        .order_by(Tag.name)
    )
    return list(rows)


def _fair(
    keys: list[int], about: dict[int, tuple[int | None, str]], artist: int | None, audio: str
) -> list[int]:
    """The tracks of a list that can be a pick: analysed (so the other side could have named
    it too), by someone other than the first track's artist, and each recording once."""
    seen = {audio}
    out = []
    for key in keys:
        found = about.get(key)
        if found is None or found[0] == artist or found[1] in seen:
            continue
        seen.add(found[1])
        out.append(key)
    return out


async def next_follow(
    db: AsyncSession,
    data_dir: Path,
    user_id: int,
    library_id: int,
    kind: str,
    rng: random.Random | None = None,
) -> SonicFollowRound | None:
    """A new round for this listener (any they left unanswered is dropped); None when there's
    nothing to ask about: no track has both Plex's nearest and ours, differing."""
    rng = rng or random.Random()  # noqa: S311 (a game's draw)
    await db.execute(
        delete(SonicFollowRound).where(
            SonicFollowRound.user_id == user_id,
            SonicFollowRound.library_id == library_id,
            SonicFollowRound.choice.is_(None),
        )
    )
    # Tracks Plex was asked about that are analysed too; those this listener hasn't had first.
    had = (
        select(SonicFollowRound.item_key)
        .where(SonicFollowRound.user_id == user_id, SonicFollowRound.library_id == library_id)
        .scalar_subquery()
    )
    seeds = list(
        await db.scalars(
            select(PlexSonicTrack.item_key)
            .join(
                TrackAnalysis,
                and_(
                    TrackAnalysis.library_id == PlexSonicTrack.library_id,
                    TrackAnalysis.item_key == PlexSonicTrack.item_key,
                ),
            )
            .outerjoin(
                UserItemState,
                and_(
                    UserItemState.user_id == user_id,
                    UserItemState.library_id == PlexSonicTrack.library_id,
                    UserItemState.item_key == PlexSonicTrack.item_key,
                    UserItemState.item_type == "track",
                ),
            )
            .join(
                Track,
                and_(
                    Track.library_id == PlexSonicTrack.library_id,
                    Track.item_key == PlexSonicTrack.item_key,
                ),
            )
            .where(
                PlexSonicTrack.library_id == library_id,
                PlexSonicTrack.asked_at.is_not(None),
                long_enough(),
            )
            # (A draw where each track's chance goes with its weight: the smallest of
            # -ln(random) / weight.)
            .order_by(PlexSonicTrack.item_key.in_(had), -func.ln(1 - func.random()) / _known())
            .limit(SEEDS_TRIED)
        )
    )
    for seed in seeds:
        theirs = await _plex_nearest(db, library_id, seed)
        ours = [
            key for key, _ in await sonic_file.sounds_like(db, data_dir, library_id, seed, kind, 60)
        ]
        about = {
            key: (artist, audio)
            for key, artist, audio in await db.execute(
                select(Track.item_key, Track.artist_item_key, TrackAnalysis.audio_id)
                .join(
                    TrackAnalysis,
                    and_(
                        TrackAnalysis.library_id == Track.library_id,
                        TrackAnalysis.item_key == Track.item_key,
                    ),
                )
                .where(Track.library_id == library_id, Track.item_key.in_([seed, *theirs, *ours]))
            )
        }
        if seed not in about:
            continue
        artist, audio = about[seed]

        theirs = _fair(theirs, about, artist, audio)
        ours = _fair(ours, about, artist, audio)
        start = rng.randrange(PLACES)
        for place in [*range(start, PLACES), *range(start)]:
            if place >= len(theirs) or place >= len(ours):
                continue
            if about[theirs[place]][1] == about[ours[place]][1]:
                continue  # (they agree here: nothing to choose between)
            found = SonicFollowRound(
                user_id=user_id,
                library_id=library_id,
                kind=kind,
                item_key=seed,
                plex_key=theirs[place],
                ours_key=ours[place],
                plex_first=rng.random() < 0.5,
                genres=await _genres(db, library_id, artist),
            )
            db.add(found)
            await db.commit()
            return found
    await db.commit()
    return None


@dataclass
class Tally:
    ours: int = 0
    plex: int = 0
    both: int = 0  # equally good
    neither: int = 0

    def add(self, choice: str) -> None:
        setattr(self, choice, getattr(self, choice) + 1)

    @property
    def answers(self) -> int:
        return self.ours + self.plex + self.both + self.neither


@dataclass
class FollowResult:
    kind: str
    overall: Tally = field(default_factory=Tally)
    # (genre, tally), the genres with the most answers first.
    genres: list[tuple[str, Tally]] = field(default_factory=list)
    # Picks the listener flagged as odd: how many of each side's, and the latest of them as
    # (whose: "ours" or "plex", the first track, the pick), the newest first.
    ours_odd: int = 0
    plex_odd: int = 0
    odd: list[tuple[str, int, int]] = field(default_factory=list)


async def follow_results(
    db: AsyncSession, user_id: int, library_id: int, *, genre_least: int = GENRE_LEAST
) -> list[FollowResult]:
    """This listener's answers so far, for each of our sets of numbers they were asked about."""
    by_kind: dict[str, FollowResult] = {}
    genres: dict[str, dict[str, Tally]] = defaultdict(lambda: defaultdict(Tally))
    for found in await db.scalars(
        select(SonicFollowRound)
        .where(
            SonicFollowRound.user_id == user_id,
            SonicFollowRound.library_id == library_id,
            SonicFollowRound.choice.is_not(None),
        )
        .order_by(SonicFollowRound.id.desc())
    ):
        kind = found.kind
        result = by_kind.setdefault(kind, FollowResult(kind))
        result.overall.add(found.choice or "")
        for name in found.genres:
            genres[kind][name].add(found.choice or "")
        result.ours_odd += found.ours_odd
        result.plex_odd += found.plex_odd
        for whose, flagged, pick in (
            ("ours", found.ours_odd, found.ours_key),
            ("plex", found.plex_odd, found.plex_key),
        ):
            if flagged and len(result.odd) < ODD_SHOWN:
                result.odd.append((whose, found.item_key, pick))
    for kind, result in by_kind.items():
        result.genres = sorted(
            ((g, t) for g, t in genres[kind].items() if t.answers >= genre_least),
            key=lambda item: (-item[1].answers, item[0]),
        )
    return [by_kind[kind] for kind in sonic_file.KINDS if kind in by_kind]


# --- which is heavier? -----------------------------------------------------------------

# The dials, each taught by its own rounds: soft to heavy ("which is heavier?", asked of rock
# of every kind) and calm to energetic ("which is more energetic?", asked of everything).
DIALS = ("heavy", "energy")

# The analysis's measurements a dial may lean on (analyser/FORMAT.md). (Frequencies and
# rates are taken as logarithms: an octave is the same step anywhere.)
MEASURES = (
    "aggressive",
    "relaxed",
    "happy",
    "sad",
    "party",
    "danceable",
    "acoustic",
    "electronic",
    "voice",
    "loudness_lufs",
    "loudness_range_lu",
    "crest_db",
    "sub_bass_share",
    "bass_share",
    "flatness",
    "stereo_width",
    "centroid_hz",
    "tempo_bpm",
    "onsets_per_s",
)
LOGS = {"centroid_hz", "tempo_bpm", "onsets_per_s"}
# The sets of numbers tried, and what each is made of.
SETS: dict[str, tuple[str, ...]] = {
    "measures": ("measures",),
    "clap": ("clap",),
    "effnet": ("effnet_track",),
    "all": ("measures", "clap", "effnet_track"),
}
# ...and two that aren't taught here: the dial's direction from the words at its ends, and
# the one servers of humpback.network agree their listeners taught it
# (humpback.federation.open_dials).
WORDS = "words"
NETWORK = "network"
# How strongly the weights are held back from fitting the answers too closely; the best of
# these is used.
HOLDS = (0.03, 0.3, 3.0)
FOLDS = 5
# Answers (other than "the same") before the dial says anything, and before rounds start
# asking where it's least sure.
LEAST = 20
CANDIDATES = 60
SHOWN = 8
SCORED = 3000
# How long teaching a dial may take (s), in the slow work's process: every answer and
# example is gone through a few times over.
TEACH_S = 120.0


def _measures(found: dict[str, Any]) -> list[float]:
    out = []
    for name in MEASURES:
        value = found.get(name)
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            out.append(math.nan)
        else:
            out.append(math.log(max(float(value), 1e-3)) if name in LOGS else float(value))
    return out


@dataclass
class Shape:
    """How a set's numbers are put on one scale: the measurements' middles and spreads (taken
    from the tracks the answers are about), and which kinds follow."""

    parts: tuple[str, ...]
    middle: Any = None
    spread: Any = None


def _features(
    shape: Shape,
    measures: dict[str, list[float]],
    vectors: dict[str, dict[str, Any]],
    ids: list[str],
) -> Any:
    """One row a track. A measurement a track lacks counts as the middle; a kind of numbers
    it lacks, as nothing. Each part weighs about the same whatever its size."""
    blocks = []
    for part in shape.parts:
        if part == "measures":
            block = np.array([measures.get(a, [math.nan] * len(MEASURES)) for a in ids], np.float64)
            if shape.middle is None:
                have = np.maximum((~np.isnan(block)).sum(axis=0), 1)
                shape.middle = np.nansum(block, axis=0) / have
                apart = np.nansum((block - shape.middle) ** 2, axis=0) / have
                shape.spread = np.maximum(np.sqrt(apart), 1e-6)
            block = np.nan_to_num((block - shape.middle) / shape.spread) / math.sqrt(len(MEASURES))
        else:
            have = vectors.get(part, {})
            dims = next((len(v) for v in have.values()), 1)
            block = np.array([have.get(a, np.zeros(dims)) for a in ids], np.float64)
        blocks.append(block)
    return np.hstack(blocks)


def _fit(kernel: Any, wanted: Any, hold: float) -> Any:
    """Ridge regression, by pairs: how much each taught answer counts."""
    return np.linalg.solve(kernel + hold * np.eye(len(wanted)), wanted)


def _groups(first: Any, second: Any) -> list[list[int]]:
    """The answers in groups that share no track with each other (usually one answer each:
    pairs are drawn from the whole library)."""
    parent = list(range(int(max(first.max(), second.max())) + 1))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in zip(first, second, strict=True):
        parent[root(int(a))] = root(int(b))
    groups: dict[int, list[int]] = defaultdict(list)
    for n, a in enumerate(first):
        groups[root(int(a))].append(n)
    return list(groups.values())


def _agreement(
    kernel: Any, wanted: Any, hold: float, groups: list[list[int]], always: Any = ()
) -> float:
    """Of the answers that named one track, the share the dial gets right when it's taught
    without them, a fifth at a time. An answer is never held back from another about the
    same track: the dial could then go by the track instead of its sound. (So answers that
    are all about the same few tracks can't be scored: 0.) `always`: what it's taught with
    every time and never scored by (a dial's examples)."""
    folds: list[list[int]] = [[] for _ in range(FOLDS)]
    for group in sorted(groups, key=len, reverse=True):
        min(folds, key=len).extend(group)
    right = asked = 0
    for fold in folds:
        test = np.array(fold, dtype=np.int64)
        train = np.array(
            [i for other in folds if other is not fold for i in other] + [int(i) for i in always],
            np.int64,
        )
        if not len(test) or not len(train):
            continue
        weights = _fit(kernel[np.ix_(train, train)], wanted[train], hold)
        said = kernel[np.ix_(test, train)] @ weights
        decided = wanted[test] != 0
        right += int(np.sum(np.sign(said[decided]) == wanted[test][decided]))
        asked += int(np.sum(decided))
    return right / asked if asked else 0.0


@dataclass
class Dial:
    """A dial as taught so far: `scores(tracks)` are higher the heavier (or the more
    energetic)."""

    answers: int = 0  # all of them
    decided: int = 0  # ...that named one track
    # (set, agreement 0-1 with held-back answers), in SETS' order.
    sets: list[tuple[str, float]] = field(default_factory=list)
    best: str | None = None
    shape: Shape | None = None
    weights: Any = None
    # The dial by CLAP's numbers alone (its agreement, and a weight for each of its numbers):
    # those are kept for every ten seconds of a track, so this one can be read along it.
    clap: tuple[float, Any] | None = None
    # Taught from its examples alone so far, or going by the words at its ends or by what the
    # network taught it, with too few answers to say how good it is: a first guess, and what
    # it's from (artists | words | network).
    guess: bool = False
    guess_from: str | None = None

    @property
    def taught(self) -> bool:
        return self.weights is not None

    def scores(
        self, measures: dict[str, list[float]], vectors: dict[str, dict[str, Any]], ids: list[str]
    ) -> Any:
        assert self.shape is not None
        return _features(self.shape, measures, vectors, ids) @ self.weights


def teach(
    pairs: list[tuple[str, str, str]],
    measures: dict[str, list[float]],
    vectors: dict[str, dict[str, Any]],
    given: list[tuple[str, str, str]] | None = None,
    start: Any = None,
    network: Any = None,
) -> Dial:
    """The dial from these answers: (one track, the other, which was heavier: a, b or same),
    with the tracks' measurements and numbers.

    `given`: pairs the dial is taught with besides, and never scored by (a dial's examples).
    With those and too few answers, it's a first guess: taught, but with nothing to say how
    good it is.

    `start`: the dial's direction from the words at its ends (CLAP's numbers;
    humpback.sonic_words). With too few answers and no examples, that is the first guess.
    With answers it's one more thing tried ("words"), scored by all of them (it was taught
    with none), and used while nothing taught does better.

    `network`: likewise, the direction servers of humpback.network agree on (CLAP's numbers
    as well). With too few answers it comes before the words as the first guess: it was
    taught by listeners. Neither is ever part of `clap`, the dial as taught here alone."""
    real = len(pairs)
    every = [*pairs, *(given or [])]
    wanted = np.array([{"a": 1.0, "b": -1.0}.get(choice, 0.0) for _, _, choice in every])
    dial = Dial(answers=real, decided=int(np.sum(wanted[:real] != 0)))
    if dial.decided < LEAST:
        if not given:
            dims = next((len(v) for v in (vectors.get("clap") or {}).values()), None)
            for name, found in ((NETWORK, network), (WORDS, start)):
                if found is not None and dims in (None, len(found)):
                    dial.guess, dial.guess_from, dial.best = True, name, name
                    dial.shape, dial.weights = Shape(("clap",)), np.asarray(found, np.float64)
                    break
            return dial
        dial.guess, dial.guess_from = True, "artists"
    ids = sorted({a for a, _, _ in every} | {b for _, b, _ in every})
    place = {a: i for i, a in enumerate(ids)}
    first = np.array([place[a] for a, _, _ in every])
    second = np.array([place[b] for _, b, _ in every])
    groups = [] if dial.guess else _groups(first[:real], second[:real])
    always = np.arange(real, len(every))
    random.Random(0).shuffle(groups)  # noqa: S311 (the same fifths each time)
    best: tuple[float, Shape, Any] | None = None
    for name, parts in SETS.items():
        if any(part != "measures" and not vectors.get(part) for part in parts):
            continue  # (the analysis has no such numbers)
        shape = Shape(parts)
        tracks = _features(shape, measures, vectors, ids)
        apart = tracks[first] - tracks[second]
        kernel = apart @ apart.T
        if dial.guess:
            # Nothing to choose a set by: the last one there is (all the numbers together).
            best = (0.0, shape, apart.T @ _fit(kernel, wanted, HOLDS[1]))
            dial.best = name
            continue
        tried = [(_agreement(kernel, wanted, hold, groups, always), hold) for hold in HOLDS]
        agreement, hold = max(tried)
        dial.sets.append((name, round(agreement, 4)))
        if name == "clap":
            dial.clap = (agreement, apart.T @ _fit(kernel, wanted, hold))
        if best is None or agreement > best[0]:
            best = (agreement, shape, apart.T @ _fit(kernel, wanted, hold))
            dial.best = name
    for name, found in ((WORDS, start), (NETWORK, network)):
        if found is None or dial.guess or not vectors.get("clap"):
            continue
        shape = Shape(("clap",))
        tracks = _features(shape, measures, vectors, ids)
        if tracks.shape[1] != len(found):
            continue  # (numbers of another size: not the same model)
        said = (tracks[first[:real]] - tracks[second[:real]]) @ np.asarray(found, np.float64)
        decided = wanted[:real] != 0
        agreement = float(np.mean(np.sign(said[decided]) == wanted[:real][decided]))
        dial.sets.append((name, round(agreement, 4)))
        if best is None or agreement > best[0]:
            best = (agreement, shape, np.asarray(found, np.float64))
            dial.best = name
    if best is not None:
        _, dial.shape, dial.weights = best
    return dial


async def taught(
    db: AsyncSession, data_dir: Path, user_id: int | None, library_id: int, dial: str = "heavy"
) -> Dial:
    """A dial as this listener's answers have taught it (no listener: everyone's answers on
    the server)."""
    query = (
        select(SonicHeavierRound.a_audio, SonicHeavierRound.b_audio, SonicHeavierRound.choice)
        .where(
            SonicHeavierRound.library_id == library_id,
            SonicHeavierRound.dial == dial,
            SonicHeavierRound.choice.is_not(None),
        )
        .order_by(SonicHeavierRound.id)
    )
    if user_id is not None:
        query = query.where(SonicHeavierRound.user_id == user_id)
    pairs = [(a, b, choice or "same") for a, b, choice in await db.execute(query)]
    given = await examples(db, library_id, dial)
    ids = sorted({x for a, b, _ in [*pairs, *given] for x in (a, b)})
    measures = await measures_of(db, library_id, ids)
    start = await asyncio.to_thread(sonic_words.start, data_dir, dial)
    from humpback.federation import open_dials  # (built on this)

    network = await open_dials.direction(db, data_dir, dial)
    return await work_pool.slow(
        _taught_from, pairs, measures, data_dir, ids, given, start, network, limit_s=TEACH_S
    )


async def examples(db: AsyncSession, library_id: int, dial: str) -> list[tuple[str, str, str]]:
    """What one of the server's own dials starts from, as answers nobody gave: each of its
    high end's example tracks is more so than each of its low end's. None for the two dials
    everyone has, or a dial made without examples."""
    if dial in DIALS:
        return []
    own = await db.scalar(
        select(SonicOwnDial).where(SonicOwnDial.library_id == library_id, SonicOwnDial.slug == dial)
    )
    if own is None:
        return []
    return [(high, low, "a") for high in own.high_examples for low in own.low_examples]


async def measures_of(
    db: AsyncSession, library_id: int, audio_ids: list[str]
) -> dict[str, list[float]]:
    measures: dict[str, list[float]] = {}
    for start in range(0, len(audio_ids), 5000):
        for audio_id, found in await db.execute(
            select(TrackAnalysis.audio_id, TrackAnalysis.measures).where(
                TrackAnalysis.library_id == library_id,
                TrackAnalysis.audio_id.in_(audio_ids[start : start + 5000]),
            )
        ):
            measures[audio_id] = _measures(found)
    return measures


KINDS = ("clap", "effnet_track")


def vectors_of(data_dir: Path, audio_ids: list[str]) -> dict[str, dict[str, Any]]:
    """These tracks' numbers of the kinds the dials go by."""
    return {kind: sonic_file.vectors(data_dir, kind, audio_ids) for kind in KINDS}


# Teaching and scoring run in the slow work's process (humpback.work_pool), and read the
# tracks' numbers there: only the answers and measures go to it, and only the dial or the
# scores come back.


def scored(dial: Dial, measures: dict[str, list[float]], data_dir: Path, ids: list[str]) -> Any:
    """`dial.scores` for these tracks."""
    return dial.scores(measures, vectors_of(data_dir, ids), ids)


def _taught_from(
    pairs: list[tuple[str, str, str]],
    measures: dict[str, list[float]],
    data_dir: Path,
    ids: list[str],
    given: list[tuple[str, str, str]],
    start: Any,
    network: Any,
) -> Dial:
    return teach(pairs, measures, vectors_of(data_dir, ids), given, start, network)


# The dial is for rock of every kind, soft to heavy. An artist's genres run wide (a pop
# artist has "Rock" among forty), so an artist counts when at least one in ROCK_SHARE of its
# genres has one of these words in it. ("Pop Rock" doesn't count: it's on most pop artists.)
ROCK = (
    r"\m(rock|krautrock|metal|punk|grunge|hardcore|emo|screamo|shoegaze|metalcore|deathcore"
    r"|grindcore|djent|heavy psych)\M"
)
NOT_ROCK = ("pop rock",)
ROCK_SHARE = 4


def _rock(library_id: int) -> Any:
    """The artists who play some kind of rock, by their genres: worked out once for the
    library, not track by track (which took a large library over a minute)."""
    rock = func.count().filter(
        Tag.name.op("~*", is_comparison=True)(ROCK), func.lower(Tag.name).not_in(NOT_ROCK)
    )
    return (
        select(ItemTag.item_key)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(ItemTag.library_id == library_id, Tag.kind == "genre")
        .group_by(ItemTag.item_key)
        .having(rock > 0, rock * ROCK_SHARE >= func.count())
    )


async def _sample(
    db: AsyncSession, library_id: int, count: int, *, rock: bool = True
) -> list[tuple[int, str]]:
    """Analysed tracks drawn at random: (rating key, audio), each audio once. With `rock`,
    rock of every kind only; a library with next to none of it gives any track."""
    for only in (_rock(library_id), None) if rock else (None,):
        query = (
            select(func.min(TrackAnalysis.item_key), TrackAnalysis.audio_id)
            .where(TrackAnalysis.library_id == library_id)
            .group_by(TrackAnalysis.audio_id)
            .order_by(func.random())
            .limit(count)
        )
        if only is not None:
            query = query.join(
                Track,
                and_(
                    Track.library_id == TrackAnalysis.library_id,
                    Track.item_key == TrackAnalysis.item_key,
                ),
            ).where(Track.artist_item_key.in_(only))
        found = [(key, audio) for key, audio in await db.execute(query)]
        if len(found) >= 2:
            return found
    return found


async def next_heavier(
    db: AsyncSession,
    data_dir: Path,
    user_id: int,
    library_id: int,
    rng: random.Random | None = None,
    *,
    dial: str = "heavy",
) -> SonicHeavierRound | None:
    """A new pair for this listener and dial (any left unanswered is dropped): drawn at
    random, and, once the dial has something to go by, every other time the pair it's least
    sure of out of a handful. None with fewer than two analysed tracks."""
    rng = rng or random.Random()  # noqa: S311 (a game's draw)
    await db.execute(
        delete(SonicHeavierRound).where(
            SonicHeavierRound.user_id == user_id,
            SonicHeavierRound.library_id == library_id,
            SonicHeavierRound.dial == dial,
            SonicHeavierRound.choice.is_(None),
        )
    )
    drawn = await _sample(db, library_id, CANDIDATES * 2, rock=dial == "heavy")
    if len(drawn) < 2:
        await db.commit()
        return None
    pairs = list(zip(drawn[::2], drawn[1::2], strict=False))
    chosen = pairs[0]
    known = await taught(db, data_dir, user_id, library_id, dial)
    if known.taught and known.answers % 2:
        ids = [audio for _, audio in drawn]
        measures = await measures_of(db, library_id, ids)
        found = await work_pool.slow(scored, known, measures, data_dir, ids)
        scores = dict(zip(ids, found, strict=True))
        chosen = min(pairs, key=lambda pair: abs(scores[pair[0][1]] - scores[pair[1][1]]))
    (a_key, a_audio), (b_key, b_audio) = chosen if rng.random() < 0.5 else chosen[::-1]
    found = SonicHeavierRound(
        user_id=user_id,
        library_id=library_id,
        a_key=a_key,
        b_key=b_key,
        a_audio=a_audio,
        b_audio=b_audio,
        dial=dial,
    )
    db.add(found)
    await db.commit()
    return found


@dataclass
class HeavierResult:
    dial: Dial
    # Out of a few thousand tracks drawn at random from the whole library (not only the rock
    # the pairs are of), the ones the dial puts at each end
    # (rating keys, the furthest out first): a look at whether it has the idea.
    heaviest: list[int] = field(default_factory=list)
    softest: list[int] = field(default_factory=list)


async def heavier_results(
    db: AsyncSession, data_dir: Path, user_id: int, library_id: int, dial_name: str = "heavy"
) -> HeavierResult:
    dial = await taught(db, data_dir, user_id, library_id, dial_name)
    result = HeavierResult(dial)
    if not dial.taught:
        return result
    # (The whole library, not only the rock it was taught with: what it calls heavy anywhere.)
    drawn = await _sample(db, library_id, SCORED, rock=False)
    ids = [audio for _, audio in drawn]
    measures = await measures_of(db, library_id, ids)
    scores = await work_pool.slow(scored, dial, measures, data_dir, ids)
    order = np.argsort(scores)
    result.softest = [drawn[i][0] for i in order[:SHOWN]]
    result.heaviest = [drawn[i][0] for i in order[::-1][:SHOWN]]
    return result
