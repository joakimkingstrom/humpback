"""Spreading in rounds: how news gets round a big network without any server doing much.

Every few minutes a server picks two of the servers it knows and the two compare what they
hold; each takes what it's missing. The number of servers holding something roughly doubles
a round, so a thousand servers have it in about ten rounds, and what one server does in a
round is the same however many servers there are.

That only spreads the work evenly if every server also looks after itself, whatever the
others do. So each one:

- answers a set number of exchanges a round (`ANSWERS`) and says "busy, try again in N
  seconds" to the rest, keeping half of those places for its own (its neighbours, and
  servers that have been of use to it), so a crowd it has never heard of can't push them
  out (`Places`);
- answers any one server once a round;
- learns of new servers only from the ones it chose to ask, never from the ones asking,
  so a crowd of servers can't ask its way into the list of neighbours;
- remembers which servers brought it something it lacked (`Known`), and counts those as
  its own when they ask, so servers that only ever take are the ones left waiting;
- waits as long as it was told, and a little more, before asking a busy server again
  (`wait`), and longer each time one doesn't answer at all (`give_up_for`);
- waits before asking a source for something new, most servers long and a few hardly at
  all (`source_wait`), so a big release doesn't send every server to MusicBrainz in the
  same minute: the few ask, and the rest have it from them before their wait is over.

Nothing here talks to anything: these are the rules, as plain functions, so the same ones
run between real servers and in the simulation that tests them (tests/test_rounds.py).
"""

from __future__ import annotations

import math
import random
from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

ROUND = 300  # seconds between a server's rounds
FANOUT = 2  # servers asked a round
NEIGHBOURS = 8  # servers kept to pick from
ANSWERS = 6  # exchanges answered a round
FOR_OTHERS = 3  # of those, how many may go to servers that aren't this one's own
PASSED_ON = 3  # neighbours told of in an exchange
CHANGE = 0.1  # how often an exchange swaps a neighbour for a new one, when the list is full
REMEMBERED = 64  # servers remembered for having brought something
SILENT = 3  # unanswered asks before a neighbour is let go
SOURCE_WAIT = 12 * ROUND  # the longest a server waits before asking a source


def pick[T: Hashable](
    neighbours: Sequence[T],
    busy_until: Mapping[T, float],
    now: float,
    rng: random.Random,
    count: int = FANOUT,
) -> list[T]:
    """The neighbours to ask this round: `count` at random, of those not asked to wait."""
    free = [one for one in neighbours if busy_until.get(one, 0.0) <= now]
    return rng.sample(free, min(count, len(free)))


def wait(retry_after: float, rng: random.Random) -> float:
    """How long to leave a server that said "busy, try again in `retry_after` seconds": that
    long and up to half as much again, so those it turned away don't all come back at once."""
    return max(0.0, retry_after) * (1.0 + rng.random() / 2)


def give_up_for(times: int, rng: random.Random) -> float:
    """How long to leave a server that hasn't answered `times` in a row: a round, then two,
    then four (eight at most), and up to half as much again."""
    return ROUND * float(2 ** min(max(times, 1) - 1, 3)) * (1.0 + rng.random() / 2)


def source_wait(rng: random.Random, servers: int, most: float = SOURCE_WAIT) -> float:
    """How long to wait before asking a source for something new, hoping a neighbour has it
    by then. `servers` is roughly how many servers there are. The waits are spread so that
    about one server in all goes straight away and most go late: by the time the many would
    ask, the few who went first have passed it round. (With any wait as likely as another, a
    tenth of a thousand servers would ask in the first rounds, before it has spread.)"""
    if servers <= 1 or most <= 0:
        return 0.0
    chance = max(rng.random(), 1e-12)
    return most * max(0.0, 1.0 + math.log(chance) / math.log(servers))


@dataclass
class Places:
    """The exchanges a server answers in one round. `take` says whether there's a place for
    the asker; when there isn't, `again_in` is what to tell it."""

    began: float = 0.0
    answered: set[Hashable] = field(default_factory=set)
    others: int = 0
    followed: dict[tuple[Hashable, str], int] = field(default_factory=dict)

    def _turn(self, now: float) -> None:
        if now - self.began >= ROUND:
            self.began = now - (now - self.began) % ROUND if self.began else now
            self.answered = set()
            self.others = 0
            self.followed = {}

    def take(self, asker: Hashable, mine: bool, now: float) -> bool:
        """`mine`: the asker is one of this server's neighbours, or known to it."""
        self._turn(now)
        if asker in self.answered or len(self.answered) >= ANSWERS:
            return False
        if not mine:
            if self.others >= FOR_OTHERS:
                return False
            self.others += 1
        self.answered.add(asker)
        return True

    def follow(self, asker: Hashable, most: int, now: float, what: str = "") -> bool:
        """Whether a server answered this round may ask what follows from it (the pages of
        what it came for), `most` times for each kind of thing (`what`): that's part of the
        same exchange, not a new place."""
        self._turn(now)
        if asker not in self.answered or self.followed.get((asker, what), 0) >= most:
            return False
        self.followed[(asker, what)] = self.followed.get((asker, what), 0) + 1
        return True

    def again_in(self, now: float) -> float:
        self._turn(now)
        return max(1.0, self.began + ROUND - now)


@dataclass
class Known:
    """The servers that lately brought this one something it lacked: the latest
    `REMEMBERED` of them."""

    since: dict[Hashable, float] = field(default_factory=dict)

    def brought(self, server: Hashable, now: float) -> None:
        self.since.pop(server, None)
        self.since[server] = now
        while len(self.since) > REMEMBERED:
            del self.since[next(iter(self.since))]

    def __contains__(self, server: Hashable) -> bool:
        return server in self.since


def pass_on[T: Hashable](neighbours: Sequence[T], rng: random.Random) -> list[T]:
    """The neighbours a server tells the other of in an exchange."""
    return rng.sample(list(neighbours), min(PASSED_ON, len(neighbours)))


def mix[T: Hashable](
    mine: Sequence[T],
    heard_of: Iterable[T],
    me: T,
    rng: random.Random,
    keep: int = NEIGHBOURS,
) -> list[T]:
    """This server's neighbours after an exchange: room is filled with the servers it just
    heard of, and when there's none, now and then one it heard of takes the place of one it
    had. So the list changes a little all the time and the network doesn't settle into
    islands, yet two servers keep each other long enough to count as each other's own."""
    out = list(mine)
    new = [one for one in dict.fromkeys(heard_of) if one != me and one not in out]
    rng.shuffle(new)
    while new and len(out) < keep:
        out.append(new.pop())
    if new and out and rng.random() < CHANGE:
        out[rng.randrange(len(out))] = new.pop()
    return out
