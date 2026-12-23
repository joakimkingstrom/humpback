"""Parties (Play → Games): the games played taking turns, two to six players on one screen.
They count here, not on the leaderboards, as the players aren't accounts."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.quiz import quiz_scores
from humpback.api.routes.six_degrees import degrees_scores
from humpback.api.schemas import PartyOut
from humpback.db.models import QuizGame, SixDegreesGame

router = APIRouter(prefix="/api/parties", tags=["parties"])

# How many of the latest parties to list.
LATEST = 10


@router.get("", response_model=list[PartyOut])
async def parties(db: DbDep, user: UserDep) -> list[PartyOut]:
    """Your latest finished games taken in turns (the quiz's and Six degrees'), the newest
    first: who played, and each one's score."""
    out: list[PartyOut] = []
    for game in await db.scalars(
        select(QuizGame)
        .where(
            QuizGame.user_id == user.id,
            QuizGame.players.is_not(None),
            QuizGame.finished_at.is_not(None),
        )
        .order_by(QuizGame.finished_at.desc())
        .limit(LATEST)
    ):
        if not game.players or game.finished_at is None:
            continue
        out.append(
            PartyOut(
                game="quiz",
                id=game.id,
                level=game.level,
                players=game.players,
                scores=quiz_scores(game) or [],
                finished_at=game.finished_at,
            )
        )
    for degrees in await db.scalars(
        select(SixDegreesGame)
        .where(
            SixDegreesGame.user_id == user.id,
            SixDegreesGame.players.is_not(None),
            SixDegreesGame.finished_at.is_not(None),
        )
        .order_by(SixDegreesGame.finished_at.desc())
        .limit(LATEST)
    ):
        if not degrees.players or degrees.finished_at is None:
            continue
        out.append(
            PartyOut(
                game="six_degrees",
                id=degrees.id,
                level=degrees.level,
                players=degrees.players,
                scores=degrees_scores(degrees) or [],
                finished_at=degrees.finished_at,
            )
        )
    out.sort(key=lambda p: p.finished_at, reverse=True)
    return out[:LATEST]
