"""The rules for spreading in rounds (humpback.federation.rounds), tried on a network of
made-up servers: honest ones, ones that never answer, slow ones and greedy ones.

Run it for the figures: `uv run python tests/test_rounds.py 1000`.
"""

from __future__ import annotations

import random
import sys
from dataclasses import dataclass, field

from humpback.federation import rounds

DEAD, SLOW, GREEDY = "dead", "slow", "greedy"


@dataclass
class Server:
    id: int
    kind: str = ""
    neighbours: list[int] = field(default_factory=list)
    holds: set[int] = field(default_factory=set)
    held: set[int] = field(default_factory=set)  # at the start of the round
    busy_until: dict[int, float] = field(default_factory=dict)
    silent: dict[int, int] = field(default_factory=dict)
    places: rounds.Places = field(default_factory=rounds.Places)
    known: rounds.Known = field(default_factory=rounds.Known)
    answered: int = 0  # exchanges answered, in all
    most: int = 0  # the most answered in one round
    this_round: int = 0
    refused: int = 0
    asked: int = 0  # times it asked a living server
    told_busy: int = 0  # times it was told to come back later
    wants_at: float | None = None  # when it will ask the source, if it still has to


@dataclass
class Network:
    servers: list[Server]
    rng: random.Random
    now: float = 0.0
    asked_source: int = 0

    @property
    def honest(self) -> list[Server]:
        return [one for one in self.servers if one.kind not in (DEAD, GREEDY)]

    def share(self, pack: int) -> float:
        honest = self.honest
        return sum(1 for one in honest if pack in one.holds) / len(honest)


def network(
    size: int,
    seed: int = 1,
    *,
    dead: float = 0.0,
    slow: float = 0.0,
    greedy: float = 0.0,
) -> Network:
    rng = random.Random(seed)  # noqa: S311
    servers = [Server(i) for i in range(size)]
    kinds = [DEAD] * int(size * dead) + [SLOW] * int(size * slow) + [GREEDY] * int(size * greedy)
    for one, kind in zip(rng.sample(servers, len(kinds)), kinds, strict=True):
        one.kind = kind
    for one in servers:
        others = [i for i in rng.sample(range(size), rounds.NEIGHBOURS + 1) if i != one.id]
        one.neighbours = others[: rounds.NEIGHBOURS]
    return Network(servers, rng)


def _exchange(net: Network, asker: Server, asked: Server) -> None:
    """One server asks another to compare notes, by the rules."""
    rng, now = net.rng, net.now
    if asked.kind == DEAD:
        times = asker.silent[asked.id] = asker.silent.get(asked.id, 0) + 1
        asker.busy_until[asked.id] = now + rounds.give_up_for(times, rng)
        if times >= rounds.SILENT and asked.id in asker.neighbours:
            asker.neighbours.remove(asked.id)
        return
    mine = asker.id in asked.neighbours or asker.id in asked.known
    room = asked.places.take(asker.id, mine, now)
    if room and asked.kind == SLOW and asked.this_round >= 1:
        room = False
    asker.asked += 1
    if not room:
        asked.refused += 1
        asker.told_busy += 1
        asker.busy_until[asked.id] = now + rounds.wait(asked.places.again_in(now), rng)
        return
    asker.silent.pop(asked.id, None)
    asked.answered += 1
    asked.this_round += 1
    asked.most = max(asked.most, asked.this_round)
    if asker.kind == GREEDY:  # takes, and brings nothing
        return
    if asker.held - asked.holds:
        asked.known.brought(asker.id, now)
    if asked.held - asker.holds:
        asker.known.brought(asked.id, now)
    asker.holds |= asked.held
    asked.holds |= asker.held
    told = rounds.pass_on(asked.neighbours, rng)
    asker.neighbours = rounds.mix(asker.neighbours, told, asker.id, rng)


def turn(net: Network, pack: int | None = None) -> None:
    """One round for every server. With `pack`, servers whose wait is over and who still
    don't hold it ask the source."""
    for one in net.servers:
        one.this_round = 0
    order = [one for one in net.servers if one.kind != DEAD]
    net.rng.shuffle(order)
    for one in order:  # everyone whose wait is over asks the source at the same moment
        if pack is not None and one.wants_at is not None and one.wants_at <= net.now:
            if pack not in one.holds:
                one.holds.add(pack)
                net.asked_source += 1
            one.wants_at = None
    for one in net.servers:  # what's exchanged this round is what was held when it began
        one.held = set(one.holds)
    for one in order:
        if one.kind == GREEDY:  # asks fifty servers a round and never waits when told to
            for other in net.rng.sample(range(len(net.servers)), 50):
                if other != one.id:
                    _exchange(net, one, net.servers[other])
            continue
        for other in rounds.pick(one.neighbours, one.busy_until, net.now, net.rng):
            _exchange(net, one, net.servers[other])
    net.now += rounds.ROUND


NEWS = 20  # other new packs a round, each starting at one honest server
WARM = 40  # rounds of that before the pack that's followed


def _news(net: Network, counter: list[int]) -> None:
    honest = net.honest
    for _ in range(NEWS):
        counter[0] += 1
        net.rng.choice(honest).holds.add(counter[0])


def spread(net: Network, most_rounds: int = 80, *, busy: bool = True) -> dict[str, float]:
    """One pack, starting at one honest server: the rounds until half, 99% and all of the
    honest servers hold it, and the work it took. `busy`: on a network that already has
    other news going round all the time, as a real one has."""
    counter = [0]
    for _ in range(WARM if busy else 0):
        _news(net, counter)
        turn(net)
    for one in net.servers:
        one.answered = one.refused = one.asked = one.told_busy = one.most = 0
    began = net.now
    net.honest[0].holds.add(0)
    reached: dict[str, float] = {}
    for done in range(1, most_rounds + 1):
        if busy:
            _news(net, counter)
        turn(net)
        share = net.share(0)
        for name, level in (("half", 0.5), ("nearly all", 0.99), ("all", 1.0)):
            if name not in reached and share >= level:
                reached[name] = done
        if share >= 1.0:
            break
    honest = net.honest
    rounds_run = (net.now - began) / rounds.ROUND
    reached["answered a round"] = sum(one.answered for one in honest) / len(honest) / rounds_run
    reached["most in a round"] = max(one.most for one in honest)
    asks = sum(one.asked for one in honest)
    reached["honest servers told busy"] = sum(one.told_busy for one in honest) / max(asks, 1)
    reached["neighbours"] = sum(len(one.neighbours) for one in honest) / len(honest)
    return reached


def rush(size: int, longest: float, seed: int = 1, *, even: bool = False) -> int:
    """Every server wants the same new thing at once. How many end up asking the source,
    when each first waits up to `longest` seconds (`even`: any wait as likely as another,
    for comparison)."""
    net = network(size, seed)
    for one in net.servers:
        if even:
            one.wants_at = net.rng.random() * longest
        else:
            one.wants_at = rounds.source_wait(net.rng, size, longest) if longest else 0.0
    for _ in range(int(longest / rounds.ROUND) + 40):
        turn(net, pack=0)
        if net.share(0) >= 1.0:
            break
    return net.asked_source


# --- the rules themselves -------------------------------------------------------------------


def test_pick_leaves_out_servers_that_asked_for_time() -> None:
    rng = random.Random(1)  # noqa: S311
    assert set(rounds.pick([1, 2, 3], {1: 50.0, 2: 5.0}, 10.0, rng)) == {2, 3}
    assert rounds.pick([1], {1: 50.0}, 10.0, rng) == []


def test_waits_are_at_least_what_was_asked() -> None:
    rng = random.Random(1)  # noqa: S311
    assert all(60 <= rounds.wait(60, rng) <= 90 for _ in range(50))
    assert all(rounds.ROUND <= rounds.give_up_for(1, rng) <= rounds.ROUND * 1.5 for _ in range(50))
    assert rounds.give_up_for(9, rng) <= rounds.ROUND * 8 * 1.5
    assert all(0 <= rounds.source_wait(rng, 1000) <= rounds.SOURCE_WAIT for _ in range(50))
    assert rounds.source_wait(rng, 1) == 0.0
    late = sum(rounds.source_wait(rng, 1000) > rounds.SOURCE_WAIT / 2 for _ in range(1000))
    assert late > 900  # most wait long; a few go early


def test_places_run_out_and_come_back_next_round() -> None:
    places = rounds.Places()
    assert places.take("a", True, 0.0)
    assert not places.take("a", True, 1.0)  # once a round each
    assert places.take("x", False, 2.0)
    assert places.take("y", False, 3.0)
    assert places.take("z", False, 3.5)
    assert not places.take("w", False, 4.0)  # no more for servers it doesn't pick itself
    assert places.take("b", True, 5.0)
    assert places.take("d", True, 5.5)
    assert not places.take("c", True, 6.0)  # full
    assert 1.0 <= places.again_in(6.0) <= rounds.ROUND
    assert places.take("c", True, rounds.ROUND + 1.0)


def test_mix_keeps_the_list_short_and_never_oneself() -> None:
    rng = random.Random(1)  # noqa: S311
    mine = list(range(1, 9))
    swapped = 0
    for _ in range(200):
        after = rounds.mix(mine, [0, 20, 21, 3], 0, rng)
        assert len(after) == rounds.NEIGHBOURS and 0 not in after
        assert len(set(after)) == len(after) and len(set(after) - set(mine)) <= 1
        swapped += len(set(after) - set(mine))
    assert 5 <= swapped <= 45  # now and then, one new server takes a place
    assert rounds.mix([1], [2, 3], 0, rng, keep=3) in ([1, 2, 3], [1, 3, 2])


def test_known_keeps_the_latest() -> None:
    known = rounds.Known()
    for i in range(rounds.REMEMBERED + 5):
        known.brought(i, float(i))
    known.brought(10, 999.0)
    assert 0 not in known and 10 in known and rounds.REMEMBERED + 4 in known
    assert len(known.since) == rounds.REMEMBERED


# --- the network ----------------------------------------------------------------------------


def test_a_pack_reaches_everyone_and_nobody_does_much() -> None:
    got = spread(network(400))
    assert got["all"] <= 16
    assert spread(network(400), busy=False)["all"] <= 16
    assert got["most in a round"] <= rounds.ANSWERS
    assert got["answered a round"] <= rounds.FANOUT + 0.01


def test_it_still_spreads_among_dead_slow_and_greedy_servers() -> None:
    got = spread(network(400, dead=0.2, slow=0.2, greedy=0.2))
    assert got["all"] <= 20
    assert got["most in a round"] <= rounds.ANSWERS
    assert got["neighbours"] >= rounds.NEIGHBOURS - 2  # the dead were replaced


def test_waiting_first_spares_the_source() -> None:
    assert rush(300, 0.0) == 300
    assert rush(300, rounds.SOURCE_WAIT) <= 40
    assert rush(300, rounds.SOURCE_WAIT, even=True) > rush(300, rounds.SOURCE_WAIT)


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    for label, mixed in (
        ("all honest", {}),
        ("a fifth dead", {"dead": 0.2}),
        ("a fifth dead, a fifth slow, a fifth greedy", {"dead": 0.2, "slow": 0.2, "greedy": 0.2}),
        ("a fifth greedy", {"greedy": 0.2}),
    ):
        print(f"{n} servers, {label}:")
        for key, value in spread(network(n, **mixed)).items():
            print(f"   {key}: {value:.2f}")
    for longest in (0, 6, 12, 24):
        hits = rush(n, longest * rounds.ROUND)
        plain = rush(n, longest * rounds.ROUND, even=True)
        print(f"{n} want one thing, up to {longest} rounds' wait: {hits} ask the source")
        print(f"   (with any wait as likely as another: {plain})")
