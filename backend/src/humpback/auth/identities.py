"""Sign-ins from outside, linked to users (`user_identities`): Cloudflare Access's token
(humpback.auth.access) and, later, OpenID Connect providers. A person links one while
signed in; it never makes a user, and one identity belongs to one user."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.auth import access, oidc
from humpback.auth.access import Claimed
from humpback.config import Settings
from humpback.db.models import User, UserIdentity
from humpback.security.crypto import TokenCipher


class Taken(Exception):
    """Linked to someone else."""


@dataclass(frozen=True)
class Naming:
    """What a linked identity is, by its issuer: Cloudflare Access's (the team set up here),
    or an OpenID provider's, named when it's the one set up here."""

    team: str | None
    provider_issuer: str | None
    provider_name: str | None

    def kind(self, issuer: str) -> Literal["access", "oidc"]:
        return "access" if self.team and issuer == self.team else "oidc"

    def name(self, issuer: str) -> str | None:
        if self.kind(issuer) == "access":
            return "Cloudflare Access"
        same = self.provider_issuer is not None and issuer.rstrip("/") == (
            self.provider_issuer.rstrip("/")
        )
        return self.provider_name if same else None


async def naming(db: AsyncSession, settings: Settings, cipher: TokenCipher) -> Naming:
    team = await access.config(db, settings)
    provider = await oidc.config(db, settings, cipher)
    return Naming(
        team=team.team if team else None,
        provider_issuer=provider.issuer if provider else None,
        provider_name=provider.name if provider else None,
    )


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


def same_cloudflare_person(identity: UserIdentity, claimed: Claimed) -> bool:
    """Whether `identity` came through the Access team's own OpenID provider (Access for
    SaaS: its issuer lies under the team's address) for the person Access's token names.
    Access gives each email address one user ID per team, so the same email there is the
    same person, signed in by the same team."""
    return bool(
        identity.issuer.startswith(claimed.issuer.rstrip("/") + "/cdn-cgi/access/")
        and identity.email
        and claimed.email
        and identity.email.lower() == claimed.email.lower()
    )


async def user_of_access(db: AsyncSession, claimed: Claimed) -> User | None:
    """The user Access's token names: its own sign-in linked, or failing that, a sign-in
    through the same team's OpenID provider for the same person (`same_cloudflare_person`).
    The caller commits."""
    user = await user_of(db, claimed)
    if user is not None or not claimed.email:
        return user
    found = [
        i
        for i in await db.scalars(
            select(UserIdentity).where(
                UserIdentity.issuer.startswith(
                    claimed.issuer.rstrip("/") + "/cdn-cgi/access/", autoescape=True
                ),
                func.lower(UserIdentity.email) == claimed.email.lower(),
            )
        )
        if same_cloudflare_person(i, claimed)
    ]
    if len({i.user_id for i in found}) != 1:  # (none, or more than one account: nobody)
        return None
    found[0].last_used_at = dt.datetime.now(dt.UTC)
    return await db.get(User, found[0].user_id)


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
