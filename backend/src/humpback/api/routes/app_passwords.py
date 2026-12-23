"""A person's passwords for other apps (humpback.app_passwords): the ones a Subsonic app
signs in with. Made here, shown once, and taken away here."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from humpback import app_passwords, own_library
from humpback.api.deps import CipherDep, DbDep, NotDemo, UserDep
from humpback.api.schemas import AppAccessOut, AppPasswordIn, AppPasswordOut
from humpback.db.models import AppPassword

router = APIRouter(prefix="/api/app-passwords", tags=["auth"])


def _out(row: AppPassword, password: str | None = None) -> AppPasswordOut:
    return AppPasswordOut(
        id=row.id,
        name=row.name,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
        password=password,
    )


@router.get("", response_model=AppAccessOut)
async def mine(db: DbDep, user: UserDep) -> AppAccessOut:
    """The person's passwords for other apps (not the passwords themselves), and the name
    those apps sign in with."""
    return AppAccessOut(
        available=await own_library.find(db) is not None,
        username=user.username,
        passwords=[_out(row) for row in await app_passwords.listed(db, user.id)],
    )


@router.post(
    "", response_model=AppPasswordOut, status_code=status.HTTP_201_CREATED, dependencies=[NotDemo]
)
async def make(body: AppPasswordIn, db: DbDep, user: UserDep, cipher: CipherDep) -> AppPasswordOut:
    """A new password for an app. It's in the answer, and nowhere after."""
    if len(await app_passwords.listed(db, user.id)) >= app_passwords.MOST:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "That's as many as one account can have: remove one first."
        )
    row, secret = await app_passwords.create(db, cipher, user.id, body.name)
    await db.commit()
    await db.refresh(row)
    return _out(row, secret)


@router.delete("/{password_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[NotDemo])
async def remove(password_id: int, db: DbDep, user: UserDep) -> None:
    row = await db.get(AppPassword, password_id)
    if row is not None and row.user_id == user.id:
        await db.delete(row)
        await db.commit()
