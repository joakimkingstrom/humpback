"""Six degrees (Play → Games): whether it can be played here, a game of five rounds, each
click, undo and giving up, and everyone's scores. The rounds are made by
`humpback.six_degrees` from the artists' "Sounds like"; the shortest ways stay on the server."""

from __future__ import annotations

import datetime as dt
import random
from typing import Any

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, func, select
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
    state, cond, where = visible(Artist, user_id, conn)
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


async def _choices(
    db: AsyncSession, conn: LibraryConnection, artists: _Artists, key: int
) -> list[int]:
    """One artist's Sounds like: the next click's choices (the same as in the game's graph)."""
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


async def _round_out(
    db: AsyncSession, conn: LibraryConnection, artists: _Artists, number: int, r: dict[str, Any]
) -> SixDegreesRoundOut:
    at = r["path"][-1]
    playing = r["outcome"] is None
    return SixDegreesRoundOut(
        number=number,
        start=artists.out(r["start"]),
        goal=artists.out(r["goal"]),
        path=[artists.out(k) for k in r["path"]],
        choices=[artists.out(k) for k in await _choices(db, conn, artists, at)] if playing else [],
        clicks=_clicks(r),
        undos=r["undos"],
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
    """A new game: five rounds, each a start and a goal six clicks apart or fewer, the first
    one ready to play. Taking turns (`players`): `each` rounds for each of them, in turn."""
    conn = await get_connection(db, user, library_id)
    players = body.players if body else None
    each = ((body.each if body else None) or EACH) if players else None
    count = len(players) * each if players and each else six_degrees.ROUNDS
    artists = await _artists(db, user.id, conn)
    graph = await _graph(db, conn, artists)
    pairs: list[six_degrees.Pair] = []
    if len(graph) >= six_degrees.NEEDS:
        # The ends: the better-known half, by the player's scrobbles and the artists' popularity.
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
        ends = [k for k, h in zip(keys, hardness, strict=True) if h <= 0.5]
        pairs = six_degrees.pick_pairs(graph, ends, random.Random(), count)  # noqa: S311 - a game
    if not pairs:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "There aren't enough artists with Sounds like artists in this library yet.",
        )
    rounds = [
        {
            "start": p.start,
            "goal": p.goal,
            "shortest": p.shortest,
            "way": six_degrees.shortest_way(graph, p.start, p.goal),
            "path": [p.start],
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
        for p in pairs
    ]
    await db.execute(
        delete(SixDegreesGame).where(
            SixDegreesGame.user_id == user.id,
            SixDegreesGame.finished_at.is_(None),
            SixDegreesGame.started_at < func.now() - UNFINISHED,
        )
    )
    game = SixDegreesGame(
        user_id=user.id,
        library_id=conn.library_id,
        rounds=rounds,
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
        rounds=len(rounds),
        seconds=six_degrees.SECONDS,
        free_undos=six_degrees.FREE_UNDOS,
        undo_cost=six_degrees.UNDO_COST,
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
    if game.finished_at is not None or number != game.current:
        raise HTTPException(status.HTTP_409_CONFLICT, "That round is over.")
    conn = await get_connection(db, user, game.library_id)
    artists = await _artists(db, user.id, conn)
    return game, conn, artists, dict(game.rounds[number])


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
    rounds = list(game.rounds)
    rounds[number] = r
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
            rating=six_degrees.rating(_clicks(r)) if reached else None,
            points=SixDegreesPointsOut(**r["points"]) if r["points"] else None,
        )
        r["to_goal"] = {}  # (not needed any more)
        if number + 1 < len(rounds):
            game.current = number + 1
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
    """A click: to one of the reached artist's Sounds like, or none (the time ran out: it
    counts, and the round stays where it was)."""
    game, conn, artists, r = await _playing(db, user, game_id, body.round)
    at = r["path"][-1]
    direction: Any = None
    if body.artist is not None:
        if body.artist not in await _choices(db, conn, artists, at):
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
        got = six_degrees.points(clicks, r["shortest"], r["ms"], r["undos"])
        r["points"] = {
            "clicks": got.clicks,
            "shortest": got.shortest,
            "speed": got.speed,
            "undos": got.undos,
            "total": got.total,
        }
    elif clicks >= six_degrees.MOST_CLICKS:
        r["outcome"] = "out_of_clicks"
    return await _step(db, game, conn, artists, r, direction)


@games_router.post("/{game_id}/undo", response_model=SixDegreesStepOut)
async def undo(
    game_id: int, body: SixDegreesRoundIn, db: DbDep, user: UserDep
) -> SixDegreesStepOut:
    """Back to the artist before the last click (after the free undos, each costs points)."""
    game, conn, artists, r = await _playing(db, user, game_id, body.round)
    if len(r["path"]) < 2:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing to undo.")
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
