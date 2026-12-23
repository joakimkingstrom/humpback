"""A person's tokens for Humpback's own API (humpback.api_tokens): made here, shown once,
and taken away here. Never usable with a token itself."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, HTTPException, status

from humpback import api_tokens
from humpback.api.deps import DbDep, NotDemo, UserDep
from humpback.api.schemas import ApiTokenIn, ApiTokenOut
from humpback.db.models import ApiToken
from humpback.db.models.base import utcnow

router = APIRouter(prefix="/api/api-tokens", tags=["auth"])


def _out(row: ApiToken, token: str | None = None) -> ApiTokenOut:
    return ApiTokenOut(
        id=row.id,
        name=row.name,
        shown=row.shown,
        areas=row.areas,
        created_at=row.created_at,
        expires_at=row.expires_at,
        last_used_at=row.last_used_at,
        token=token,
    )


@router.get("", response_model=list[ApiTokenOut])
async def mine(db: DbDep, user: UserDep) -> list[ApiTokenOut]:
    """The person's API tokens (not the tokens themselves)."""
    return [_out(row) for row in await api_tokens.listed(db, user.id)]


@router.post(
    "", response_model=ApiTokenOut, status_code=status.HTTP_201_CREATED, dependencies=[NotDemo]
)
async def make(body: ApiTokenIn, db: DbDep, user: UserDep) -> ApiTokenOut:
    """A new token, with the areas chosen (an admin-only area only for admins). The token
    itself is in the answer, and nowhere after."""
    if len(await api_tokens.listed(db, user.id)) >= api_tokens.MOST:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "That's as many as one account can have: remove one first."
        )
    if not api_tokens.allowed_areas(user, dict(body.areas)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose at least one area.")
    expires = utcnow() + dt.timedelta(days=body.expires_in_days) if body.expires_in_days else None
    row, token = await api_tokens.create(db, user, body.name, dict(body.areas), expires)
    await db.commit()
    await db.refresh(row)
    return _out(row, token)


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[NotDemo])
async def remove(token_id: int, db: DbDep, user: UserDep) -> None:
    row = await db.get(ApiToken, token_id)
    if row is not None and row.user_id == user.id:
        await db.delete(row)
        await db.commit()
