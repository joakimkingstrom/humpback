"""Invite links: how someone gets an account of Plekstender's own, and how a forgotten
password is replaced.

An admin makes a link and sends it however they like. It's good once, for a while. Opened,
it asks for a name and a password and signs the person in. A link made for an account that
exists is a reset link: it sets that account's password and nothing else. Only the token's
hash is stored, so the link can't be read back out of the database.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender.db.models import Invite
from plekstender.db.models.base import utcnow

VALID_DAYS = 7
RESET_VALID_HOURS = 24


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def create(
    db: AsyncSession, created_by: int, *, for_user_id: int | None = None, note: str | None = None
) -> tuple[Invite, str]:
    """A new link's row and its token (given out once, never stored)."""
    token = secrets.token_urlsafe(32)
    valid = dt.timedelta(hours=RESET_VALID_HOURS) if for_user_id else dt.timedelta(days=VALID_DAYS)
    invite = Invite(
        token_hash=_hash(token),
        created_by=created_by,
        for_user_id=for_user_id,
        note=note,
        expires_at=utcnow() + valid,
    )
    db.add(invite)
    await db.flush()
    return invite, token


async def usable(db: AsyncSession, token: str, *, change: bool = False) -> Invite | None:
    """The link's row while it can still be used."""
    stmt = select(Invite).where(
        Invite.token_hash == _hash(token), Invite.used_at.is_(None), Invite.expires_at > utcnow()
    )
    found: Invite | None = await db.scalar(stmt.with_for_update() if change else stmt)
    return found
