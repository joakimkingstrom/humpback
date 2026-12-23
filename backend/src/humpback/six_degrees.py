"""Six degrees (Play → Games): get from one artist to another in as few clicks as possible,
going only by the artists each one sounds like (the artist page's "Sounds like", from
`sonic_neighbours`).

A round is a start and a goal that can be reached in six clicks or fewer. Each click goes to
one of the artist's "Sounds like" artists; the colour says whether it brought the goal
nearer. Reaching it in fewer than six clicks is amazing, in six great, and in seven or
eight decent. Points are in step with the quiz's (about 100 to 500 a round).

What sounds like what goes one way: B can be in A's list without A in B's. So every
round's shortest way is worked out before it's offered, and how far each artist is from
the goal (for the colours) with it.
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
# The "Sounds like" artists shown at each step: as many as the artist page shows. (With 20,
# nearly every pair is six clicks apart or fewer; with ten, only two in three.)
SHOWN = 20
# The shortest ways a round is picked from: the most first, fewer when there aren't enough.
SHORTEST = ((4, 6), (3, 6), (2, 6))
# A round ends, unreached, after this many clicks.
MOST_CLICKS = 12
# Undos: free ones a round, then each costs this many points.
FREE_UNDOS = 2
UNDO_COST = 25
# Points for reaching the goal, by clicks: fewer than six, six, seven or eight, more.
AMAZING = 300
GREAT = 200
DECENT = 100
THERE = 50
# Points for the shortest way there is, and at most for quick clicks.
SHORTEST_BONUS = 100
SPEED = 100
# Enough to play: artists with "Sounds like" artists of their own.
NEEDS = 50

Graph = Mapping[int, Sequence[int]]
Rating = Literal["amazing", "great", "decent", "there"]
Direction = Literal["closer", "same", "further"]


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
    graph: Graph, ends: Sequence[int], rng: random.Random, rounds: int = ROUNDS
) -> list[Pair]:
    """`rounds` pairs, each artist in one only, with a shortest way within SHORTEST (the
    longest range first). `ends`: the artists that may start or end a round (the player's
    better-known ones)."""
    usable = [a for a in ends if graph.get(a)]
    if len(usable) < 2 * rounds:
        return []
    starts = list(usable)
    rng.shuffle(starts)
    reach = {s: distances_from(graph, s) for s in starts[: max(4 * rounds, 40)]}
    for low, high in SHORTEST:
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


def rating(clicks: int) -> Rating:
    if clicks < 6:
        return "amazing"
    if clicks == 6:
        return "great"
    if clicks <= 8:
        return "decent"
    return "there"


@dataclass(frozen=True)
class Points:
    clicks: int  # for how many clicks it took
    shortest: int  # the shortest way there is
    speed: int
    undos: int  # what the undos cost (0 or less)

    @property
    def total(self) -> int:
        return max(0, self.clicks + self.shortest + self.speed + self.undos)


def points(clicks: int, shortest: int, ms: Sequence[int], undos: int) -> Points:
    """A round's points once the goal is reached: for the clicks it took, the shortest way
    if it was that, how quick the clicks were (each's time left, on average), and the undos
    after the free ones."""
    base = {"amazing": AMAZING, "great": GREAT, "decent": DECENT, "there": THERE}[rating(clicks)]
    limit = SECONDS * 1000
    left = [max(0.0, 1 - min(max(0, m), limit) / limit) for m in ms]
    quick = round(SPEED * sum(left) / len(left)) if left else 0
    return Points(
        clicks=base,
        shortest=SHORTEST_BONUS if clicks <= shortest else 0,
        speed=quick,
        undos=-UNDO_COST * max(0, undos - FREE_UNDOS),
    )
