"""Sign-ins from outside, linked to users (`user_identities`): Cloudflare Access's token
(humpback.auth.access) and, later, OpenID Connect providers. A person links one while
signed in; it never makes a user, and one identity belongs to one user."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.auth.access import Claimed
from humpback.db.models import User, UserIdentity


class Taken(Exception):
    """Linked to someone else."""


async def user_of(db: AsyncSession, claimed: Claimed) -> User | None:
    """The user an identity is linked to (its last use noted). The caller commits."""
    found = await db.scalar(
        select(UserIdentity).where(
            UserIdentity.issuer == claimed.issuer, UserIdentity.subject == claimed.subject
        )
    )
    if found is None:
        return None
    found.last_used_at = dt.datetime.now(dt.UTC)
    if claimed.email:
        found.email = claimed.email
    return await db.get(User, found.user_id)


async def link(db: AsyncSession, user: User, claimed: Claimed) -> UserIdentity:
    """Link an identity to `user` (again: as it is). Taken when it's someone else's. The
    caller commits."""
    found = await db.scalar(
        select(UserIdentity).where(
            UserIdentity.issuer == claimed.issuer, UserIdentity.subject == claimed.subject
        )
    )
    if found is not None and found.user_id != user.id:
        raise Taken
    if found is None:
        found = UserIdentity(
            user_id=user.id, issuer=claimed.issuer, subject=claimed.subject, email=claimed.email
        )
        db.add(found)
        await db.flush()
    return found


async def of(db: AsyncSession, user: User) -> list[UserIdentity]:
    return list(
        await db.scalars(
            select(UserIdentity).where(UserIdentity.user_id == user.id).order_by(UserIdentity.id)
        )
    )
