"""Six degrees (Play → Games): whether it can be played here, a game of five rounds at a
level, each click, backsy (going back) and giving up, and everyone's scores. The rounds and
each step's choices are made by `humpback.six_degrees` from the artists' "Sounds like"; the
shortest ways stay on the server. Packs (for the iPhone app) are games to play offline: the
phone has the ways and plays by the same rules, and the steps come back once it's online."""

from __future__ import annotations

import datetime as dt
import random
from typing import Any

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import quiz, six_degrees
from humpback.api.deps import DbDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection
from humpback.api.schemas import (
    SixDegreesArtistOut,
    SixDegreesEndOut,
    SixDegreesIn,
    SixDegreesLeaderboardRow,
    SixDegreesMoveIn,
    SixDegreesOut,
    SixDegreesPackGameOut,
    SixDegreesPackIn,
    SixDegreesPackOut,
    SixDegreesPackRoundOut,
    SixDegreesPackRules,
    SixDegreesPlayedIn,
    SixDegreesPlayedOut,
    SixDegreesPointsOut,
    SixDegreesReadyOut,
    SixDegreesRoundIn,
    SixDegreesRoundOut,
    SixDegreesStepOut,
)
from humpback.db.models import (
    Artist,
    LibraryConnection,
    Listen,
    SixDegreesGame,
    SonicNeighbour,
    User,
)
from humpback.library.queries import visible

router = APIRouter(prefix="/api/libraries/{library_id}/six-degrees", tags=["six degrees"])
games_router = APIRouter(prefix="/api/six-degrees", tags=["six degrees"])

VARIOUS = {"various artists", "various", "va"}
# A game not finished in this long is let go (it never counts).
UNFINISHED = dt.timedelta(days=1)
# Taking turns: each player's rounds, unless asked otherwise.
EACH = 2
# Offline packs (the iPhone app): a game is kept unplayed this long, and a player keeps at most
# this many.
PACK_KEPT = dt.timedelta(days=30)
PACK_MOST = 30


class _Artists:
    """The artists the player can see: their names and pictures, and how well they know them."""

    def __init__(self, rows: list[Any]) -> None:
        self.rows = {r.item_key: r for r in rows}

    def out(self, key: int) -> SixDegreesArtistOut:
        row = self.rows.get(key)
        return SixDegreesArtistOut(
            key=key, title=row.title if row else "Unknown artist", thumb=row.thumb if row else None
        )


async def _artists(db: AsyncSession, user_id: int, conn: LibraryConnection) -> _Artists:
    state, cond, where = visible(Artist, user_id, conn, mine=True)
    rows = (
        await db.execute(
            select(Artist.item_key, Artist.title, Artist.thumb, Artist.name_key, Artist.popularity)
            .join(state, cond)
            .where(*where)
        )
    ).all()
    return _Artists([r for r in rows if r.title.strip().casefold() not in VARIOUS])


def _ordered(rows: list[Any], artists: _Artists) -> list[tuple[int, int]]:
    """(artist, neighbour) rows in the artist page's order: the nearest first (Plex's, kept
    unordered, by name)."""

    def order(r: Any) -> tuple[int, bool, int, str]:
        title = (
            artists.rows[r.neighbour_item_key].title if r.neighbour_item_key in artists.rows else ""
        )
        return (r.artist_item_key, r.rank is None, r.rank or 0, title)

    return [(r.artist_item_key, r.neighbour_item_key) for r in sorted(rows, key=order)]


async def _graph(
    db: AsyncSession, conn: LibraryConnection, artists: _Artists
) -> dict[int, list[int]]:
    """Each artist's Sounds like, as the player sees them (at most six_degrees.SHOWN)."""
    rows = (
        await db.execute(
            select(
                SonicNeighbour.artist_item_key,
                SonicNeighbour.neighbour_item_key,
                SonicNeighbour.rank,
            ).where(SonicNeighbour.library_id == conn.library_id)
        )
    ).all()
    return six_degrees.from_rows(_ordered(list(rows), artists), set(artists.rows))


async def _sounds_like(
    db: AsyncSession, conn: LibraryConnection, artists: _Artists, key: int
) -> list[int]:
    """One artist's Sounds like, as in the game's graph: what a step's choices come from."""
    rows = (
        await db.execute(
            select(
                SonicNeighbour.artist_item_key,
                SonicNeighbour.neighbour_item_key,
                SonicNeighbour.rank,
            ).where(
                SonicNeighbour.library_id == conn.library_id,
                SonicNeighbour.artist_item_key == key,
            )
        )
    ).all()
    return six_degrees.from_rows(_ordered(list(rows), artists), set(artists.rows)).get(key, [])


def _clicks(r: dict[str, Any]) -> int:
    return len(r["path"]) - 1 + int(r["wasted"])


def _level(game: SixDegreesGame) -> six_degrees.Level:
    return game.level if game.level in six_degrees.RULES else "medium"


async def _offer(
    db: AsyncSession,
    conn: LibraryConnection,
    artists: _Artists,
    level: six_degrees.Level,
    rounds: list[dict[str, Any]],
    number: int,
) -> None:
    """Pick the choices at the end of round `number`'s path, unless they're picked already (a
    backsy goes back to the ones shown before) or the round's over. The artists the game has
    shown already, in any round, come last."""
    r = rounds[number]
    path = r["path"]
    shown = [list(c) for c in r["shown"]][: len(path)]
    if len(shown) < len(path) and r["outcome"] is None:
        seen = {k for other in rounds for choices in other["shown"] for k in choices}
        to_goal = {int(k): d for k, d in r["to_goal"].items()}
        neighbours = await _sounds_like(db, conn, artists, path[-1])
        rng = random.Random()  # noqa: S311 - a game
        shown.append(six_degrees.offer(level, neighbours, to_goal, path, r["way"], seen, rng))
    rounds[number] = {**r, "shown": shown}


async def _round_out(
    db: AsyncSession, conn: LibraryConnection, artists: _Artists, number: int, r: dict[str, Any]
) -> SixDegreesRoundOut:
    playing = r["outcome"] is None
    return SixDegreesRoundOut(
        number=number,
        start=artists.out(r["start"]),
        goal=artists.out(r["goal"]),
        path=[artists.out(k) for k in r["path"]],
        choices=[artists.out(k) for k in r["shown"][-1]] if playing else [],
        clicks=_clicks(r),
        undos=r["undos"],
    )


NOT_ENOUGH = "There aren't enough artists with Sounds like artists in this library yet."


async def _ends(
    db: AsyncSession,
    user: User,
    artists: _Artists,
    graph: six_degrees.Graph,
    level: six_degrees.Level,
) -> list[int]:
    """The artists rounds may start and end at: the better-known ones, by the player's
    scrobbles and the artists' popularity (the level says how far into the less known)."""
    if len(graph) < six_degrees.NEEDS:
        return []
    scrobbles = dict(
        (
            await db.execute(
                select(Listen.artist_key, func.count())
                .where(Listen.user_id == user.id, Listen.duplicate_of.is_(None))
                .group_by(Listen.artist_key)
            )
        ).all()
    )
    keys = sorted(graph)
    hardness = quiz.unfamiliarity(
        keys,
        lambda k: quiz.Familiar(
            scrobbles.get(artists.rows[k].name_key, 0), artists.rows[k].popularity or 0
        ),
    )
    known = six_degrees.RULES[level].known
    return [k for k, h in zip(keys, hardness, strict=True) if h <= known]


def _pairs(
    graph: six_degrees.Graph,
    ends: list[int],
    rng: random.Random,
    count: int,
    level: six_degrees.Level,
) -> list[six_degrees.Pair]:
    """A game's rounds: between the better-known artists, or any, if too few."""
    if len(graph) < six_degrees.NEEDS:
        return []
    shortest = six_degrees.RULES[level].shortest
    return six_degrees.pick_pairs(graph, ends, rng, count, shortest) or (
        six_degrees.pick_pairs(graph, sorted(graph), rng, count, shortest)
    )


def _new_round(graph: six_degrees.Graph, p: six_degrees.Pair) -> dict[str, Any]:
    """A round, kept as a game keeps it, not started yet."""
    return {
        "start": p.start,
        "goal": p.goal,
        "shortest": p.shortest,
        "way": six_degrees.shortest_way(graph, p.start, p.goal),
        "path": [p.start],
        "shown": [],
        "wasted": 0,
        "undos": 0,
        "ms": [],
        "to_goal": {
            str(k): d
            for k, d in six_degrees.distances_to(graph, p.goal).items()
            if d <= six_degrees.MOST_CLICKS
        },
        "outcome": None,
        "points": None,
    }


async def _let_go(db: AsyncSession, user_id: int) -> None:
    """Games that never will count: unfinished here for a day, or a pack's unplayed in time."""
    await db.execute(
        delete(SixDegreesGame).where(
            SixDegreesGame.user_id == user_id,
            SixDegreesGame.finished_at.is_(None),
            or_(
                and_(
                    SixDegreesGame.kept_until.is_(None),
                    SixDegreesGame.started_at < func.now() - UNFINISHED,
                ),
                SixDegreesGame.kept_until < func.now(),
            ),
        )
    )


@router.get("", response_model=SixDegreesReadyOut)
async def ready(library_id: int, db: DbDep, user: UserDep) -> SixDegreesReadyOut:
    """Whether there's enough to play: artists with Sounds like artists of their own."""
    conn = await get_connection(db, user, library_id)
    artists = await _artists(db, user.id, conn)
    graph = await _graph(db, conn, artists)
    return SixDegreesReadyOut(have=len(graph), need=six_degrees.NEEDS)


@router.post(
    "",
    response_model=SixDegreesOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("six-degrees", limit=30, window=60)],
)
async def start(
    library_id: int, db: DbDep, user: UserDep, body: SixDegreesIn | None = None
) -> SixDegreesOut:
    """A new game: five rounds at the level, each a start and a goal a few clicks apart, the
    first one ready to play. Taking turns (`players`): `each` rounds for each of them, in turn."""
    conn = await get_connection(db, user, library_id)
    level: six_degrees.Level = body.level if body else "medium"
    rules = six_degrees.RULES[level]
    players = body.players if body else None
    each = ((body.each if body else None) or EACH) if players else None
    count = len(players) * each if players and each else six_degrees.ROUNDS
    artists = await _artists(db, user.id, conn)
    graph = await _graph(db, conn, artists)
    ends = await _ends(db, user, artists, graph, level)
    rng = random.Random()  # noqa: S311 - a game
    pairs = _pairs(graph, ends, rng, count, level)
    if not pairs:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_ENOUGH)
    rounds = [_new_round(graph, p) for p in pairs]
    await _offer(db, conn, artists, level, rounds, 0)
    await _let_go(db, user.id)
    game = SixDegreesGame(
        user_id=user.id,
        library_id=conn.library_id,
        rounds=rounds,
        level=level,
        current=0,
        score=0,
        reached=0,
        players=players,
        each=each,
    )
    db.add(game)
    await db.commit()
    return SixDegreesOut(
        id=game.id,
        level=level,
        rounds=len(rounds),
        seconds=six_degrees.SECONDS,
        backsies=rules.backsies,
        most_clicks=six_degrees.MOST_CLICKS,
        round=await _round_out(db, conn, artists, 0, rounds[0]),
        players=players,
    )


def degrees_scores(game: SixDegreesGame) -> list[int] | None:
    """Taking turns: each player's points so far, in their order."""
    if not game.players:
        return None
    n = len(game.players)
    scores = [0] * n
    for i, r in enumerate(game.rounds):
        if r.get("points"):
            scores[i % n] += int(r["points"]["total"])
    return scores


async def _playing(
    db: AsyncSession, user: User, game_id: int, number: int
) -> tuple[SixDegreesGame, LibraryConnection, _Artists, dict[str, Any]]:
    """The game and its round being played (404: not the player's; 409: not that round)."""
    game = await db.get(SixDegreesGame, game_id, with_for_update=True)
    if game is None or game.user_id != user.id or game.library_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such game")
    if game.kept_until is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That game is played offline.")
    if game.finished_at is not None or number != game.current:
        raise HTTPException(status.HTTP_409_CONFLICT, "That round is over.")
    conn = await get_connection(db, user, game.library_id)
    artists = await _artists(db, user.id, conn)
    return game, conn, artists, dict(game.rounds[number])  # a copy: the stored one stays as it was


async def _step(
    db: AsyncSession,
    game: SixDegreesGame,
    conn: LibraryConnection,
    artists: _Artists,
    r: dict[str, Any],
    direction: Any = None,
) -> SixDegreesStepOut:
    """Keep the round, end it (and the game) when it's over, and say how it stands."""
    number = game.current
    level = _level(game)
    rounds = list(game.rounds)
    rounds[number] = r
    await _offer(db, conn, artists, level, rounds, number)
    r = rounds[number]
    end: SixDegreesEndOut | None = None
    following: SixDegreesRoundOut | None = None
    if r["outcome"] is not None:
        total = r["points"]["total"] if r["points"] else 0
        game.score += total
        game.reached += int(r["outcome"] == "reached")
        reached = r["outcome"] == "reached"
        end = SixDegreesEndOut(
            outcome=r["outcome"],
            clicks=_clicks(r),
            shortest=r["shortest"],
            way=[artists.out(k) for k in r["way"]],
            rating=six_degrees.rating(_clicks(r), r["shortest"]) if reached else None,
            points=SixDegreesPointsOut(**r["points"]) if r["points"] else None,
        )
        rounds[number] = r = {**r, "to_goal": {}}  # (not needed any more)
        if number + 1 < len(rounds):
            game.current = number + 1
            await _offer(db, conn, artists, level, rounds, number + 1)
            following = await _round_out(db, conn, artists, number + 1, rounds[number + 1])
        else:
            game.finished_at = dt.datetime.now(dt.UTC)
    game.rounds = rounds
    out = SixDegreesStepOut(
        round=await _round_out(db, conn, artists, number, r),
        direction=direction,
        end=end,
        next=following,
        score=game.score,
        finished=game.finished_at is not None,
        scores=degrees_scores(game),
    )
    await db.commit()
    return out


@games_router.post("/{game_id}/moves", response_model=SixDegreesStepOut)
async def move(game_id: int, body: SixDegreesMoveIn, db: DbDep, user: UserDep) -> SixDegreesStepOut:
    """A click: to one of the choices, or none (the time ran out: it counts, and the round stays
    where it was, with the same choices)."""
    game, conn, artists, r = await _playing(db, user, game_id, body.round)
    at = r["path"][-1]
    direction: Any = None
    if body.artist is not None:
        if body.artist not in (r["shown"] or [[]])[-1]:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not one of the choices")
        to_goal = {int(k): d for k, d in r["to_goal"].items()}
        direction = six_degrees.direction(to_goal, at, body.artist)
        r["path"] = [*r["path"], body.artist]
    else:
        r["wasted"] += 1
    r["ms"] = [*r["ms"], min(body.ms, six_degrees.SECONDS * 1000)]
    clicks = _clicks(r)
    if body.artist == r["goal"]:
        r["outcome"] = "reached"
        got = six_degrees.points(_level(game), clicks, r["shortest"], r["ms"])
        r["points"] = {
            "clicks": got.clicks,
            "speed": got.speed,
            "total": got.total,
        }
    elif clicks >= six_degrees.MOST_CLICKS:
        r["outcome"] = "out_of_clicks"
    return await _step(db, game, conn, artists, r, direction)


@games_router.post("/{game_id}/undo", response_model=SixDegreesStepOut)
async def undo(
    game_id: int, body: SixDegreesRoundIn, db: DbDep, user: UserDep
) -> SixDegreesStepOut:
    """A backsy: back to the artist before the last click, and its choices. Free, but each
    round has only the level's number of them."""
    game, conn, artists, r = await _playing(db, user, game_id, body.round)
    if len(r["path"]) < 2:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing to go back to.")
    if r["undos"] >= six_degrees.RULES[_level(game)].backsies:
        raise HTTPException(status.HTTP_409_CONFLICT, "No backsies left this round.")
    r["path"] = r["path"][:-1]
    r["undos"] += 1
    return await _step(db, game, conn, artists, r)


@games_router.post("/{game_id}/give-up", response_model=SixDegreesStepOut)
async def give_up(
    game_id: int, body: SixDegreesRoundIn, db: DbDep, user: UserDep
) -> SixDegreesStepOut:
    """The round ends without points, and shows the shortest way."""
    game, conn, artists, r = await _playing(db, user, game_id, body.round)
    r["outcome"] = "gave_up"
    return await _step(db, game, conn, artists, r)


@router.post(
    "/packs",
    response_model=SixDegreesPackOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("six-degrees-pack", limit=10, window=60)],
)
async def make_pack(
    library_id: int, body: SixDegreesPackIn, db: DbDep, user: UserDep
) -> SixDegreesPackOut:
    """Games to play offline (the iPhone app): each round with its shortest way and how far
    every artist is from the goal, the artists the rounds can reach with their Sounds like, and
    the rules to play by. Played, a game's steps come back with `…/played`, and it counts like
    any other. Unplayed games are kept for 30 days; a player keeps at most 30, so making more
    lets the oldest go."""
    conn = await get_connection(db, user, library_id)
    level = body.level
    rules = six_degrees.RULES[level]
    artists = await _artists(db, user.id, conn)
    graph = await _graph(db, conn, artists)
    ends = await _ends(db, user, artists, graph, level)
    rng = random.Random()  # noqa: S311 - a game
    made: list[list[dict[str, Any]]] = []
    for _ in range(body.games):
        pairs = _pairs(graph, ends, rng, six_degrees.ROUNDS, level)
        if not pairs:
            break
        made.append([_new_round(graph, p) for p in pairs])
    if not made:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_ENOUGH)
    await _let_go(db, user.id)
    kept = list(
        await db.scalars(
            select(SixDegreesGame.id)
            .where(
                SixDegreesGame.user_id == user.id,
                SixDegreesGame.kept_until.is_not(None),
                SixDegreesGame.finished_at.is_(None),
            )
            .order_by(SixDegreesGame.started_at.desc(), SixDegreesGame.id.desc())
        )
    )
    if len(kept) + len(made) > PACK_MOST:
        gone = kept[max(0, PACK_MOST - len(made)) :]
        await db.execute(delete(SixDegreesGame).where(SixDegreesGame.id.in_(gone)))
    until = dt.datetime.now(dt.UTC) + PACK_KEPT
    games = [
        SixDegreesGame(
            user_id=user.id,
            library_id=conn.library_id,
            rounds=rounds,
            level=level,
            current=0,
            score=0,
            reached=0,
            kept_until=until,
        )
        for rounds in made
    ]
    db.add_all(games)
    await db.commit()
    # Only the artists a round can reach: a step offers only artists that can still reach its
    # goal, so the rest are never shown.
    reach = {int(k) for rounds in made for r in rounds for k in r["to_goal"]}
    return SixDegreesPackOut(
        games=[
            SixDegreesPackGameOut(
                id=game.id,
                level=level,
                rounds=[
                    SixDegreesPackRoundOut(
                        start=r["start"],
                        goal=r["goal"],
                        shortest=r["shortest"],
                        way=r["way"],
                        to_goal={int(k): d for k, d in r["to_goal"].items()},
                    )
                    for r in rounds
                ],
                kept_until=until,
            )
            for game, rounds in zip(games, made, strict=True)
        ],
        rules=SixDegreesPackRules(
            rounds=six_degrees.ROUNDS,
            seconds=six_degrees.SECONDS,
            most_clicks=six_degrees.MOST_CLICKS,
            choices=rules.choices,
            backsies=rules.backsies,
            top=rules.top,
            click_share=six_degrees.CLICK_SHARE,
            least_share=six_degrees.LEAST_SHARE,
            speed_share=six_degrees.SPEED_SHARE,
        ),
        artists=[artists.out(k) for k in sorted(reach)],
        sounds_like={
            k: [n for n in graph.get(k, ()) if n in reach] for k in sorted(reach) if graph.get(k)
        },
    )


@games_router.post("/{game_id}/played", response_model=SixDegreesPlayedOut)
async def played(
    game_id: int, body: SixDegreesPlayedIn, db: DbDep, user: UserDep
) -> SixDegreesPlayedOut:
    """A pack's game, played offline: every round's steps at once. Played again here, step by
    step (`six_degrees.replay`), and counted like a game played here, when it was finished.
    Sent twice, it's 409 the second time; let go (over 30 days, or past the 30 kept), 404; a
    round that couldn't have been played so, 422."""
    game = await db.get(SixDegreesGame, game_id, with_for_update=True)
    if game is None or game.user_id != user.id or game.kept_until is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such game")
    if game.finished_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That game has been sent.")
    if len(body.rounds) != len(game.rounds):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"All the game's {len(game.rounds)} rounds, in order.",
        )
    level = _level(game)
    rounds: list[dict[str, Any]] = []
    clicks = 0
    for number, (stored, sent) in enumerate(zip(game.rounds, body.rounds, strict=True)):
        try:
            done = six_degrees.replay(
                level,
                stored["start"],
                stored["goal"],
                stored["shortest"],
                {int(k): d for k, d in stored["to_goal"].items()},
                [six_degrees.Step(s.artist, s.ms, s.back) for s in sent.steps],
                sent.gave_up,
            )
        except ValueError as e:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"Round {number + 1}: {e}"
            ) from e
        clicks += len(done.ms)
        got = done.points
        rounds.append(
            {
                **stored,
                "path": done.path,
                "shown": [],
                "wasted": done.wasted,
                "undos": done.undos,
                "ms": done.ms,
                "to_goal": {},
                "outcome": done.outcome,
                "points": {"clicks": got.clicks, "speed": got.speed, "total": got.total}
                if got
                else None,
            }
        )
    now = dt.datetime.now(dt.UTC)
    finished = min(max(body.finished_at, game.started_at), now)
    game.rounds = rounds
    game.current = len(rounds) - 1
    game.score = sum(int(r["points"]["total"]) for r in rounds if r["points"])
    game.reached = sum(int(r["outcome"] == "reached") for r in rounds)
    game.started_at = max(
        game.started_at, finished - dt.timedelta(seconds=six_degrees.SECONDS * clicks)
    )
    game.finished_at = finished
    await db.commit()
    return SixDegreesPlayedOut(score=game.score, reached=game.reached)


@games_router.get("/leaderboard", response_model=list[SixDegreesLeaderboardRow])
async def leaderboard(db: DbDep, user: UserDep) -> list[SixDegreesLeaderboardRow]:
    """Everyone's finished games on this server: the most points first, with their best and
    latest game."""
    # (A game played taking turns isn't one player's: it counts among the parties only.)
    finished = SixDegreesGame.finished_at.is_not(None) & SixDegreesGame.players.is_(None)
    totals = await db.execute(
        select(
            User.id,
            User.username,
            User.thumb_url,
            func.sum(SixDegreesGame.score),
            func.count(),
            func.sum(SixDegreesGame.reached),
            func.sum(func.jsonb_array_length(SixDegreesGame.rounds)),
            func.max(SixDegreesGame.score),
        )
        .join(SixDegreesGame, SixDegreesGame.user_id == User.id)
        .where(finished)
        .group_by(User.id)
    )
    newest = (
        select(
            SixDegreesGame.user_id,
            SixDegreesGame.score,
            SixDegreesGame.finished_at,
            func.row_number()
            .over(partition_by=SixDegreesGame.user_id, order_by=SixDegreesGame.finished_at.desc())
            .label("n"),
        )
        .where(finished)
        .subquery()
    )
    latest = {
        row.user_id: row
        for row in (
            await db.execute(
                select(newest.c.user_id, newest.c.score, newest.c.finished_at).where(
                    newest.c.n == 1
                )
            )
        ).all()
    }
    rows = []
    for user_id, name, thumb, points, games, reached, rounds, best in totals.all():
        last = latest.get(user_id)
        rows.append(
            SixDegreesLeaderboardRow(
                user_id=user_id,
                username=name,
                thumb_url=thumb,
                you=user_id == user.id,
                points=int(points or 0),
                games=int(games or 0),
                reached=int(reached or 0),
                rounds=int(rounds or 0),
                best_score=int(best or 0),
                last_score=int(last.score) if last else None,
                last_played_at=last.finished_at if last else None,
            )
        )
    rows.sort(key=lambda r: (-r.points, -r.best_score, r.username.lower()))
    return rows
