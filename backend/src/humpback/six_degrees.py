"""Six degrees (Play → Games): get from one artist to another in as few clicks as possible,
going only by the artists each one sounds like (the artist page's "Sounds like", from
`sonic_neighbours`).

A round is a start and a goal that can be reached in a few clicks: the level says how many,
and how well known the two are. Each step shows a few of the artist's "Sounds like" artists
(three, four, or six, by level), always one of them a click nearer the goal and none a dead
end, the ones not shown yet in the game first; the colour says whether a click brought the
goal nearer. Going back (a backsy) is free, but each round has only so many.

Reaching the goal in the fewest clicks there are earns the level's most points; each click
more earns less. Harder levels earn more. Points are in step with the quiz's (up to 250, 375,
or 500 a round).

What sounds like what goes one way: B can be in A's list without A in B's. So every
round's shortest way is worked out before it's offered, and how far each artist is from
the goal (for the colours and the choices) with it.
"""

from __future__ import annotations

import random
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

# A game's rounds, and the time for each click (s).
ROUNDS = 5
SECONDS = 30
# The "Sounds like" artists the ways go through: as many as the artist page shows. (With 20,
# nearly every pair is six clicks apart or fewer; with ten, only two in three.) Each step
# shows a few of them (the level's `choices`).
SHOWN = 20
# A round ends, unreached, after this many clicks.
MOST_CLICKS = 12
# Points: each click more than the shortest way takes this share off reaching the goal, down
# to the least share; quick clicks add up to a quarter more.
CLICK_SHARE = 0.2
LEAST_SHARE = 0.2
SPEED_SHARE = 0.25
# Enough to play: artists with "Sounds like" artists of their own.
NEEDS = 50

Graph = Mapping[int, Sequence[int]]
Rating = Literal["amazing", "great", "decent", "there"]
Direction = Literal["closer", "same", "further"]
Level = Literal["easy", "medium", "hard"]


@dataclass(frozen=True)
class Rules:
    choices: int  # artists shown at each step
    backsies: int  # goes back a round (free, but no more)
    shortest: tuple[tuple[int, int], ...]  # the rounds' shortest ways (clicks), preferred first
    known: float  # the rounds' ends: from the most familiar (0) to this far towards the least (1)
    top: int  # points for reaching the goal the shortest way


RULES: dict[Level, Rules] = {
    "easy": Rules(choices=3, backsies=3, shortest=((2, 3), (2, 4)), known=0.35, top=200),
    "medium": Rules(choices=4, backsies=2, shortest=((3, 4), (3, 5), (2, 5)), known=0.5, top=300),
    "hard": Rules(choices=6, backsies=1, shortest=((4, 6), (3, 6), (3, 5)), known=0.7, top=400),
}


def from_rows(
    rows: Iterable[tuple[int, int]], allowed: set[int], most: int = SHOWN
) -> dict[int, list[int]]:
    """The graph from (artist, neighbour) rows, nearest first: only artists in `allowed`
    (those the player can see), at most `most` each."""
    graph: dict[int, list[int]] = {}
    for artist, neighbour in rows:
        if artist == neighbour or artist not in allowed or neighbour not in allowed:
            continue
        mine = graph.setdefault(artist, [])
        if len(mine) < most and neighbour not in mine:
            mine.append(neighbour)
    return graph


def distances_from(graph: Graph, start: int) -> dict[int, int]:
    """Clicks from `start` to every artist it can reach."""
    dist = {start: 0}
    queue = deque([start])
    while queue:
        at = queue.popleft()
        for nxt in graph.get(at, ()):
            if nxt not in dist:
                dist[nxt] = dist[at] + 1
                queue.append(nxt)
    return dist


def distances_to(graph: Graph, goal: int) -> dict[int, int]:
    """Clicks from every artist that can reach `goal` to it (the lists followed backwards)."""
    back: dict[int, list[int]] = {}
    for artist, neighbours in graph.items():
        for n in neighbours:
            back.setdefault(n, []).append(artist)
    return distances_from(back, goal)


def shortest_way(graph: Graph, start: int, goal: int) -> list[int]:
    """One of the shortest ways from `start` to `goal`, both included ([] when there's none)."""
    came: dict[int, int | None] = {start: None}
    queue = deque([start])
    while queue:
        at = queue.popleft()
        if at == goal:
            break
        for nxt in graph.get(at, ()):
            if nxt not in came:
                came[nxt] = at
                queue.append(nxt)
    if goal not in came:
        return []
    way = [goal]
    while (before := came[way[-1]]) is not None:
        way.append(before)
    return way[::-1]


@dataclass(frozen=True)
class Pair:
    start: int
    goal: int
    shortest: int  # clicks


def pick_pairs(
    graph: Graph,
    ends: Sequence[int],
    rng: random.Random,
    rounds: int = ROUNDS,
    shortest: Sequence[tuple[int, int]] = RULES["medium"].shortest,
) -> list[Pair]:
    """`rounds` pairs, each artist in one only, with a shortest way within one of `shortest`'s
    ranges (the first that gives enough). `ends`: the artists that may start or end a round
    (the player's better-known ones)."""
    usable = [a for a in ends if graph.get(a)]
    if len(usable) < 2 * rounds:
        return []
    starts = list(usable)
    rng.shuffle(starts)
    reach = {s: distances_from(graph, s) for s in starts[: max(4 * rounds, 40)]}
    for low, high in shortest:
        used: set[int] = set()
        pairs: list[Pair] = []
        for start, dist in reach.items():
            if start in used:
                continue
            goals = [
                g for g in usable if g not in used and g != start and low <= dist.get(g, 99) <= high
            ]
            if not goals:
                continue
            goal = rng.choice(goals)
            pairs.append(Pair(start, goal, dist[goal]))
            used |= {start, goal}
            if len(pairs) == rounds:
                return pairs
    return []


def direction(to_goal: Mapping[int, int], before: int, after: int) -> Direction:
    """Whether a click brought the goal nearer (an artist that can't reach it: further)."""
    was, now = to_goal.get(before), to_goal.get(after)
    if now is None:
        return "further"
    if was is None or now < was:
        return "closer"
    return "same" if now == was else "further"


def offer(
    level: Level,
    neighbours: Sequence[int],
    to_goal: Mapping[int, int],
    path: Sequence[int],
    way: Sequence[int],
    seen: set[int],
    rng: random.Random,
) -> list[int]:
    """The choices at the path's end, from its Sounds like (`neighbours`), in no telling order.

    One brings the goal a click nearer: the shortest way's next artist when the path is at one
    of the way's, so the way shown at the end was there to take. The rest never lead nowhere
    (each can still reach the goal): any of them on Easy; on Medium, ones no nearer first; on
    Hard, ones just as near first, which look as good. Within each, the artists the game hasn't
    shown yet (`seen`) come first, and the ones the path has been through last."""
    rules = RULES[level]
    at = path[-1]
    here = to_goal.get(at)
    usable = [n for n in neighbours if n in to_goal and n != at]
    if here is None or not usable:
        return []
    passed = set(path)

    def fresh(pool: Iterable[int]) -> list[int]:
        return sorted(pool, key=lambda n: (n in passed, n in seen, rng.random()))

    nearer = [n for n in usable if to_goal[n] == here - 1]
    picked: list[int] = []
    if nearer:
        i = way.index(at) if at in way else -1
        following = way[i + 1] if 0 <= i < len(way) - 1 else None
        picked.append(following if following in nearer else fresh(nearer)[0])
    rest = [n for n in usable if n not in picked]
    if level == "easy":
        order = fresh(rest)
    else:
        same = [n for n in rest if to_goal[n] == here]
        further = [n for n in rest if to_goal[n] > here]
        also_nearer = [n for n in rest if to_goal[n] < here]
        if level == "medium":
            order = fresh(same + further) + fresh(also_nearer)
        else:
            order = fresh(same) + fresh(further) + fresh(also_nearer)
    picked += order[: rules.choices - len(picked)]
    rng.shuffle(picked)
    return picked


def rating(clicks: int, shortest: int) -> Rating:
    """How a reached round went, by the clicks more than the shortest way there is."""
    more = clicks - shortest
    if more <= 0:
        return "amazing"
    if more == 1:
        return "great"
    if more <= 3:
        return "decent"
    return "there"


@dataclass(frozen=True)
class Points:
    clicks: int  # for reaching the goal, by the clicks it took
    speed: int  # for quick clicks

    @property
    def total(self) -> int:
        return self.clicks + self.speed


def points(level: Level, clicks: int, shortest: int, ms: Sequence[int]) -> Points:
    """A round's points once the goal is reached: the level's most for the shortest way there
    is, a share less for each click more (down to the least share), and up to a quarter more
    for quick clicks (each's time left, on average)."""
    top = RULES[level].top
    more = max(0, clicks - shortest)
    limit = SECONDS * 1000
    left = [max(0.0, 1 - min(max(0, m), limit) / limit) for m in ms]
    quick = round(top * SPEED_SHARE * sum(left) / len(left)) if left else 0
    return Points(clicks=round(top * max(LEAST_SHARE, 1 - CLICK_SHARE * more)), speed=quick)


@dataclass(frozen=True)
class Step:
    """A step of a round played offline: a click (`artist`), the time running out (neither),
    or a backsy (`back`)."""

    artist: int | None = None
    ms: int = 0
    back: bool = False


@dataclass(frozen=True)
class Played:
    """A round played offline, as it ended."""

    path: list[int]
    wasted: int
    undos: int
    ms: list[int]
    outcome: Literal["reached", "gave_up", "out_of_clicks"]
    points: Points | None

    @property
    def clicks(self) -> int:
        return len(self.path) - 1 + self.wasted


def replay(
    level: Level,
    start: int,
    goal: int,
    shortest: int,
    to_goal: Mapping[int, int],
    steps: Sequence[Step],
    gave_up: bool,
) -> Played:
    """A round played offline (the iPhone app), step by step, as it would have gone here.

    The phone offered the choices itself, so they aren't known here; but a click can only ever
    bring the goal one nearer, and only to an artist that can still reach it, so a click that
    doesn't (straight to the goal from far away, say) couldn't have been offered. Raises
    ValueError, saying why, for a round that couldn't have been played so: a click like that,
    a backsy with nothing to go back to or none left, steps after the round ended, or a round
    that didn't end."""
    rules = RULES[level]
    path = [start]
    wasted = undos = 0
    ms: list[int] = []
    outcome: Literal["reached", "gave_up", "out_of_clicks"] | None = None
    for step in steps:
        if outcome is not None:
            raise ValueError("There are steps after the round ended.")
        if step.back:
            if len(path) < 2:
                raise ValueError("A backsy with nothing to go back to.")
            if undos >= rules.backsies:
                raise ValueError("More backsies than the level has.")
            path.pop()
            undos += 1
            continue
        if step.artist is None:
            wasted += 1
        else:
            here = to_goal.get(path[-1])
            there = to_goal.get(step.artist)
            if here is None or there is None or step.artist == path[-1] or there < here - 1:
                raise ValueError("A click to an artist that couldn't have been one of the choices.")
            path.append(step.artist)
        ms.append(min(max(0, step.ms), SECONDS * 1000))
        if step.artist == goal:
            outcome = "reached"
        elif len(path) - 1 + wasted >= MOST_CLICKS:
            outcome = "out_of_clicks"
    if outcome is None:
        if not gave_up:
            raise ValueError("A round that didn't end.")
        outcome = "gave_up"
    elif gave_up:
        raise ValueError("A round given up after it ended.")
    clicks = len(path) - 1 + wasted
    got = points(level, clicks, shortest, ms) if outcome == "reached" else None
    return Played(path=path, wasted=wasted, undos=undos, ms=ms, outcome=outcome, points=got)
