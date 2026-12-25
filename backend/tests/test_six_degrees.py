"""Six degrees: rounds as long as the level says, a few choices at each step (one always
nearer the goal), the colours from how far each artist is from the goal, backsies, and points
by level and by the clicks more than the shortest way."""

from __future__ import annotations

import datetime as dt
import random

import pytest
from fastapi import FastAPI
from sqlalchemy import delete

from humpback import six_degrees
from humpback.db import get_sessionmaker
from humpback.db.models import SixDegreesGame, SonicNeighbour
from tests.fakes import CSRF
from tests.own import owner_with_own_library, signed_in

# One way only: 1 sounds like 2, but 2 doesn't sound like 1.
LINE = {1: [2], 2: [3], 3: [4], 4: [5], 5: [6], 6: [7], 7: [1]}


def test_the_graph_keeps_what_the_player_sees_nearest_first() -> None:
    rows = [(1, 2), (1, 1), (1, 3), (1, 2), (1, 9), (1, 4), (1, 5), (9, 1)]
    graph = six_degrees.from_rows(rows, allowed={1, 2, 3, 4, 5}, most=3)
    # Not itself, not twice, not an artist they can't see, and at most three.
    assert graph == {1: [2, 3, 4]}


def test_ways_go_one_way() -> None:
    assert six_degrees.shortest_way(LINE, 1, 4) == [1, 2, 3, 4]
    assert six_degrees.shortest_way(LINE, 4, 1) == [4, 5, 6, 7, 1]
    assert six_degrees.shortest_way(LINE, 1, 99) == []
    assert six_degrees.distances_to(LINE, 4) == {4: 0, 3: 1, 2: 2, 1: 3, 7: 4, 6: 5, 5: 6}


def test_rounds_are_as_long_as_the_level_says_and_never_share_an_artist() -> None:
    # A ring of 60, each sounding like the next and the tenth after it.
    ring = {i: [(i + 1) % 60, (i + 10) % 60] for i in range(60)}
    for level, (low, high) in (("easy", (2, 3)), ("medium", (3, 4)), ("hard", (4, 6))):
        for seed in range(20):
            rng = random.Random(seed)  # noqa: S311
            shortest = six_degrees.RULES[level].shortest
            pairs = six_degrees.pick_pairs(ring, list(range(60)), rng, shortest=shortest)
            assert len(pairs) == six_degrees.ROUNDS
            ends = [a for p in pairs for a in (p.start, p.goal)]
            assert len(set(ends)) == len(ends)
            for p in pairs:
                assert low <= p.shortest <= high
                assert len(six_degrees.shortest_way(ring, p.start, p.goal)) == p.shortest + 1
    # Too few to choose from: no game.
    assert six_degrees.pick_pairs(ring, [1, 2, 3], random.Random(1)) == []  # noqa: S311


def test_the_colours_say_whether_the_goal_came_nearer() -> None:
    to_goal = six_degrees.distances_to(LINE, 4)
    assert six_degrees.direction(to_goal, 1, 2) == "closer"
    assert six_degrees.direction(to_goal, 2, 1) == "further"
    assert six_degrees.direction({1: 3, 2: 3}, 1, 2) == "same"
    assert six_degrees.direction(to_goal, 1, 99) == "further"  # (can't reach it from there)


def test_points() -> None:
    quick = [0, 0, 0]
    # The shortest way, quickly: the level's most, harder levels more.
    got = six_degrees.points("hard", 5, 5, quick)
    assert (got.clicks, got.speed, got.total) == (400, 100, 500)
    assert six_degrees.points("medium", 4, 4, quick).total == 375
    assert six_degrees.points("easy", 2, 2, quick).total == 250
    # Each click more, a fifth less, down to a fifth.
    assert [six_degrees.points("medium", n, 3, quick).clicks for n in (3, 4, 5, 7, 12)] == [
        300,
        240,
        180,
        60,
        60,
    ]
    assert [six_degrees.rating(n, 3) for n in (3, 4, 6, 7)] == [
        "amazing",
        "great",
        "decent",
        "there",
    ]
    # Half the time left on average: half the speed points.
    assert six_degrees.points("hard", 5, 5, [15_000, 15_000]).speed == 50
    assert six_degrees.points("hard", 5, 5, [30_000, 60_000]).speed == 0


def test_each_step_offers_a_few_with_one_nearer_and_no_dead_ends() -> None:
    # From 1, three clicks from the goal: 2 and 3 are nearer (2 on the shortest way), 4, 5, and
    # 9 just as near, 6 and 7 further, and 8 leads nowhere.
    to_goal = {1: 3, 2: 2, 3: 2, 4: 3, 5: 3, 9: 3, 6: 4, 7: 5, 20: 1, 30: 0}
    neighbours = [2, 3, 4, 5, 6, 7, 8, 9]
    way = [1, 2, 20, 30]

    def offer(level: six_degrees.Level, seen: frozenset[int] = frozenset()) -> list[int]:
        rng = random.Random(7)  # noqa: S311
        return six_degrees.offer(level, neighbours, to_goal, [1], way, set(seen), rng)

    levels: tuple[tuple[six_degrees.Level, int], ...] = (("easy", 3), ("medium", 4), ("hard", 6))
    for level, many in levels:
        got = offer(level)
        assert len(got) == many and len(set(got)) == many
        assert 2 in got and 8 not in got  # the way's next, never the dead end
    # Medium and Hard: one nearer only; Hard shows the just-as-near first.
    assert 3 not in offer("medium") and 3 not in offer("hard")
    assert {4, 5, 9} <= set(offer("hard"))
    # The ones not shown yet come first.
    assert 7 in offer("medium", frozenset({4, 5, 9, 6}))
    # Off the shortest way: still one nearer.
    off = six_degrees.offer("easy", [20, 4], to_goal, [1, 3], way, set(), random.Random(1))  # noqa: S311
    assert sorted(off) == [4, 20]


# --- a game ------------------------------------------------------------------------------

ARTISTS = {f"Artist {i}": 5000 + i for i in range(60)}
RECORDS = {f"Record {i}": 5500 + i for i in range(60)}


def _more() -> dict[int, dict[str, object]]:
    """Sixty artists, each with a record of one track."""
    return {
        6000 + i: {
            "title": f"Track {i}",
            "artist": f"Artist {i}",
            "albumartist": f"Artist {i}",
            "album": f"Record {i}",
            "date": "2001",
            "track": 1,
            "disc": 1,
        }
        for i in range(60)
    }


async def _sounds_like(sid: int) -> None:
    """A ring: each artist sounds like the next one most, then the tenth after it, then the
    25th."""
    async with get_sessionmaker()() as db:
        await db.execute(delete(SonicNeighbour).where(SonicNeighbour.library_id == sid))
        for i in range(60):
            for rank, step in enumerate((1, 10, 25)):
                db.add(
                    SonicNeighbour(
                        library_id=sid,
                        artist_item_key=5000 + i,
                        neighbour_item_key=5000 + (i + step) % 60,
                        rank=rank,
                    )
                )
        await db.commit()


async def _ways(game_id: int) -> list[list[int]]:
    async with get_sessionmaker()() as db:
        game = await db.get(SixDegreesGame, game_id)
        assert game is not None
        return [list(r["way"]) for r in game.rounds]


@pytest.mark.db
async def test_no_game_without_sounds_like(app: FastAPI) -> None:
    owner, sid = await owner_with_own_library(app)
    ready = (await owner.get(f"/api/libraries/{sid}/six-degrees")).json()
    assert ready == {"have": 0, "need": six_degrees.NEEDS}
    resp = await owner.post(f"/api/libraries/{sid}/six-degrees", headers=CSRF)
    assert resp.status_code == 409
    assert (await owner.get("/api/six-degrees/leaderboard")).json() == []


@pytest.mark.db
async def test_a_game_of_six_degrees(app: FastAPI) -> None:
    owner, sid = await owner_with_own_library(app, _more(), ARTISTS | RECORDS)
    await _sounds_like(sid)
    assert (await owner.get(f"/api/libraries/{sid}/six-degrees")).json()["have"] == 60

    resp = await owner.post(f"/api/libraries/{sid}/six-degrees", headers=CSRF)
    assert resp.status_code == 201, resp.text
    game = resp.json()
    assert game["rounds"] == 5 and game["seconds"] == 30 and game["level"] == "medium"
    assert game["backsies"] == 2 and "undo_cost" not in game
    first = game["round"]
    assert first["number"] == 0 and first["clicks"] == 0
    assert [a["key"] for a in first["path"]] == [first["start"]["key"]]
    start = first["start"]["key"] - 5000
    ways = await _ways(game["id"])
    assert all(3 <= len(w) - 1 <= 4 for w in ways)
    # A few of the start's Sounds like (it has three), the shortest way's next among them.
    near = {5000 + (start + step) % 60: f"Artist {(start + step) % 60}" for step in (1, 10, 25)}
    assert {c["key"]: c["title"] for c in first["choices"]}.items() <= near.items()
    assert ways[0][1] in [c["key"] for c in first["choices"]]
    assert "way" not in first  # kept on the server
    moves = f"/api/six-degrees/{game['id']}/moves"
    score = 0

    async def follow(n: int, way: list[int]) -> dict[str, object]:
        out: dict[str, object] = {}
        for key in way[1:]:
            resp = await owner.post(moves, json={"round": n, "artist": key, "ms": 0}, headers=CSRF)
            assert resp.status_code == 200, resp.text
            out = resp.json()
            assert out["direction"] == "closer"
        return out

    # Round 1: the shortest way, quickly.
    out = await follow(0, ways[0])
    end = out["end"]
    assert isinstance(end, dict)
    clicks = len(ways[0]) - 1
    assert end["outcome"] == "reached" and end["clicks"] == clicks == end["shortest"]
    assert end["rating"] == "amazing"
    assert end["points"]["clicks"] == 300 and end["points"]["speed"] == 75
    score += end["points"]["total"]
    assert out["score"] == score and not out["finished"]
    following = out["next"]
    assert isinstance(following, dict) and following["number"] == 1

    # Someone else can't play it; only this round's clicks, and only its choices.
    friend = await signed_in(app, "friend", admin=owner)
    assert (
        await friend.post(moves, json={"round": 1, "artist": None, "ms": 1}, headers=CSRF)
    ).status_code == 404
    assert (
        await owner.post(moves, json={"round": 0, "artist": None, "ms": 1}, headers=CSRF)
    ).status_code == 409
    assert (
        await owner.post(moves, json={"round": 1, "artist": 5000 + 999, "ms": 1}, headers=CSRF)
    ).status_code == 422

    # Round 2: a wrong turn taken back twice (the backsies, free), then no more; then the
    # shortest way.
    undo = f"/api/six-degrees/{game['id']}/undo"
    assert (await owner.post(undo, json={"round": 1}, headers=CSRF)).status_code == 409
    for n in range(3):
        at = following["path"][-1]["key"]  # type: ignore[index]
        wrong = next(c["key"] for c in following["choices"] if c["key"] != ways[1][1])  # type: ignore[union-attr]
        resp = await owner.post(moves, json={"round": 1, "artist": wrong, "ms": 0}, headers=CSRF)
        moved = resp.json()
        assert moved["round"]["clicks"] == 1
        resp = await owner.post(undo, json={"round": 1}, headers=CSRF)
        if n == 2:
            assert resp.status_code == 409 and "No backsies left" in resp.text
            break
        assert resp.status_code == 200, resp.text
        back = resp.json()
        assert back["direction"] is None and back["round"]["clicks"] == 0
        assert back["round"]["undos"] == n + 1 and back["round"]["path"][-1]["key"] == at
        assert back["round"]["choices"] == following["choices"]  # the same ones as before
    # No backsies left: on from the wrong turn, always to the nearer choice there is.
    async with get_sessionmaker()() as db:
        saved = await db.get(SixDegreesGame, game["id"])
        assert saved is not None
        to_goal = {int(k): d for k, d in saved.rounds[1]["to_goal"].items()}
    out = moved
    while out["end"] is None:
        here = out["round"]["path"][-1]["key"]
        nearer = next(
            c["key"] for c in out["round"]["choices"] if to_goal[c["key"]] < to_goal[here]
        )
        resp = await owner.post(moves, json={"round": 1, "artist": nearer, "ms": 0}, headers=CSRF)
        assert resp.status_code == 200, resp.text
        out = resp.json()
    end = out["end"]
    assert end["outcome"] == "reached" and set(end["points"]) == {"clicks", "speed", "total"}
    assert end["clicks"] == 1 + to_goal[wrong]
    score += end["points"]["total"]

    # Round 3: out of time once (it counts, and stays put), then giving up.
    resp = await owner.post(moves, json={"round": 2, "artist": None, "ms": 30_000}, headers=CSRF)
    out = resp.json()
    assert out["direction"] is None and out["round"]["clicks"] == 1 and out["end"] is None
    resp = await owner.post(
        f"/api/six-degrees/{game['id']}/give-up", json={"round": 2}, headers=CSRF
    )
    end = resp.json()["end"]
    assert end["outcome"] == "gave_up" and end["points"] is None and end["rating"] is None
    assert [a["key"] for a in end["way"]] == ways[2]

    # Round 4: out of clicks.
    for n in range(six_degrees.MOST_CLICKS):
        resp = await owner.post(moves, json={"round": 3, "artist": None, "ms": 1}, headers=CSRF)
        assert (resp.json()["end"] is None) == (n < six_degrees.MOST_CLICKS - 1)
    assert resp.json()["end"]["outcome"] == "out_of_clicks"

    # Round 5, the last.
    out = await follow(4, ways[4])
    end = out["end"]
    assert isinstance(end, dict)
    score += end["points"]["total"]
    assert out["finished"] and out["next"] is None and out["score"] == score

    board = (await owner.get("/api/six-degrees/leaderboard")).json()
    assert len(board) == 1
    row = board[0]
    assert row["you"] and row["games"] == 1 and row["points"] == score == row["best_score"]
    assert row["reached"] == 3 and row["rounds"] == 5


@pytest.mark.db
async def test_taking_turns_at_six_degrees(app: FastAPI) -> None:
    """Players take turns, a round each in order, with a score each; it counts as a party."""
    owner, sid = await owner_with_own_library(app, _more(), ARTISTS | RECORDS)
    await _sounds_like(sid)
    resp = await owner.post(
        f"/api/libraries/{sid}/six-degrees",
        json={"players": ["Sam", "Alex", "Jo"], "each": 2},
        headers=CSRF,
    )
    assert resp.status_code == 201, resp.text
    game = resp.json()
    assert game["players"] == ["Sam", "Alex", "Jo"] and game["rounds"] == 6
    ways = await _ways(game["id"])
    moves = f"/api/six-degrees/{game['id']}/moves"
    give_up = f"/api/six-degrees/{game['id']}/give-up"
    alex = 0
    for n in range(6):
        if n % 3 == 1:  # Alex takes the shortest way; the others give up
            for key in ways[n][1:]:
                out = (
                    await owner.post(moves, json={"round": n, "artist": key, "ms": 0}, headers=CSRF)
                ).json()
            alex += out["end"]["points"]["total"]
        else:
            out = (await owner.post(give_up, json={"round": n}, headers=CSRF)).json()
        assert out["scores"] == [0, alex, 0]
    assert out["finished"]

    assert (await owner.get("/api/six-degrees/leaderboard")).json() == []
    [party] = (await owner.get("/api/parties")).json()
    assert party["game"] == "six_degrees" and party["level"] == "medium"
    assert party["players"] == ["Sam", "Alex", "Jo"] and party["scores"] == [0, alex, 0]


def test_a_round_played_offline_is_played_again_here() -> None:
    # The line 1 → 2 → ... → 7 → 1, the goal 4: 1 is three clicks from it.
    to_goal = six_degrees.distances_to(LINE, 4)
    step = six_degrees.Step
    quick = [step(2), step(3), step(4)]
    done = six_degrees.replay("medium", 1, 4, 3, to_goal, quick, gave_up=False)
    assert done.outcome == "reached" and done.path == [1, 2, 3, 4] and done.clicks == 3
    assert done.points == six_degrees.points("medium", 3, 3, [0, 0, 0])
    # A backsy takes a click back; the time running out counts as one.
    slow = [step(2, 30_000), step(back=True), step(None, 30_000), step(2), step(3), step(4)]
    done = six_degrees.replay("medium", 1, 4, 3, to_goal, slow, gave_up=False)
    assert done.undos == 1 and done.wasted == 1 and done.clicks == 4
    assert done.ms == [30_000, 30_000, 0, 0, 0]
    assert done.points == six_degrees.points("medium", 4, 3, done.ms)
    # Given up: no points.
    done = six_degrees.replay("medium", 1, 4, 3, to_goal, [step(2)], gave_up=True)
    assert done.outcome == "gave_up" and done.points is None
    # Out of clicks.
    out = [step(None)] * six_degrees.MOST_CLICKS
    assert six_degrees.replay("medium", 1, 4, 3, to_goal, out, gave_up=False).outcome == (
        "out_of_clicks"
    )
    # What couldn't have been played so.
    for steps, gave_up in (
        ([step(4)], False),  # straight to the goal, three clicks away
        ([step(99)], False),  # an artist that can't reach it
        ([step(back=True)], False),  # nothing to go back to
        ([step(2), step(back=True)] * 3 + [step(2), step(3), step(4)], False),  # 3 backsies
        ([step(2)], False),  # it didn't end
        (quick, True),  # given up after it ended
        ([*quick, step(None)], False),  # a step after the end
    ):
        with pytest.raises(ValueError):
            six_degrees.replay("medium", 1, 4, 3, to_goal, steps, gave_up=gave_up)


@pytest.mark.db
async def test_offline_packs_of_six_degrees(app: FastAPI) -> None:
    """Games for the iPhone app to play offline: the ways and distances go along, the steps
    come back and are played again here, and the game counts like one played here."""
    owner, sid = await owner_with_own_library(app, _more(), ARTISTS | RECORDS)
    await _sounds_like(sid)
    packs = f"/api/libraries/{sid}/six-degrees/packs"
    resp = await owner.post(packs, json={"level": "hard", "games": 2}, headers=CSRF)
    assert resp.status_code == 201, resp.text
    pack = resp.json()
    rules = pack["rules"]
    assert (rules["rounds"], rules["choices"], rules["backsies"], rules["top"]) == (5, 6, 1, 400)
    assert len(pack["games"]) == 2
    first, second = pack["games"]
    assert len(first["rounds"]) == 5
    names = {a["key"]: a["title"] for a in pack["artists"]}
    sounds_like = {int(k): v for k, v in pack["sounds_like"].items()}
    for r in first["rounds"]:
        to_goal = {int(k): d for k, d in r["to_goal"].items()}
        assert to_goal[r["start"]] == r["shortest"] == len(r["way"]) - 1
        assert to_goal[r["goal"]] == 0 and set(to_goal) <= set(names)
        # Each step of the way is one of the one before's Sounds like.
        assert all(b in sounds_like[a] for a, b in zip(r["way"], r["way"][1:], strict=False))

    # Not played here a click at a time, and it doesn't count until it's played.
    moves = f"/api/six-degrees/{first['id']}/moves"
    click = {"round": 0, "artist": None, "ms": 1}
    assert (await owner.post(moves, json=click, headers=CSRF)).status_code == 409
    assert (await owner.get("/api/six-degrees/leaderboard")).json() == []

    # Back online: the shortest way each round but the last, given up.
    played = f"/api/six-degrees/{first['id']}/played"
    rounds = [{"steps": [{"artist": k, "ms": 0} for k in r["way"][1:]]} for r in first["rounds"]]
    rounds[-1] = {"steps": [], "gave_up": True}
    when = dt.datetime.now(dt.UTC) - dt.timedelta(hours=1)
    body = {"rounds": rounds, "finished_at": when.isoformat()}
    short = {"rounds": rounds[:4], "finished_at": when.isoformat()}
    assert (await owner.post(played, json=short, headers=CSRF)).status_code == 422
    cheat = {
        "rounds": [{"steps": [{"artist": r["goal"]}]} for r in first["rounds"]],
        "finished_at": when.isoformat(),
    }
    assert (await owner.post(played, json=cheat, headers=CSRF)).status_code == 422
    friend = await signed_in(app, "friend", admin=owner)
    assert (await friend.post(played, json=body, headers=CSRF)).status_code == 404
    resp = await owner.post(played, json=body, headers=CSRF)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"score": 4 * 500, "reached": 4}
    assert (await owner.post(played, json=body, headers=CSRF)).status_code == 409
    [row] = (await owner.get("/api/six-degrees/leaderboard")).json()
    assert row["points"] == 2000 and row["reached"] == 4 and row["rounds"] == 5
    assert dt.datetime.fromisoformat(row["last_played_at"]) < dt.datetime.now(dt.UTC)

    # Unplayed ones are kept a while, and an online game started meanwhile leaves them be.
    assert (await owner.post(f"/api/libraries/{sid}/six-degrees", headers=CSRF)).status_code == 201
    async with get_sessionmaker()() as db:
        kept = await db.get(SixDegreesGame, second["id"])
        assert kept is not None and kept.finished_at is None and kept.kept_until is not None
    # Up to 30: more lets the oldest go.
    for _ in range(3):
        resp = await owner.post(packs, json={"level": "easy", "games": 10}, headers=CSRF)
        assert resp.status_code == 201, resp.text
    async with get_sessionmaker()() as db:
        assert await db.get(SixDegreesGame, second["id"]) is None
    gone = f"/api/six-degrees/{second['id']}/played"
    assert (await owner.post(gone, json=body, headers=CSRF)).status_code == 404
