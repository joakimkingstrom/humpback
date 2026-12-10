"""Passwords for other apps: what a Subsonic app (Symfonium, Feishin, …) signs in with.

A person makes one for each app, in Settings; Humpback makes the password up and shows it.
It isn't the account's own password, for two reasons. Subsonic's usual sign-in sends
md5(password + salt) with each request, which can only be checked by someone who has the
password itself, and the account's is kept as a hash that can't be turned back. And an app
that's lost or no longer trusted can have its password taken away without touching the rest.

So these are kept encrypted (readable again with APP_SECRET_KEY), with a SHA-256 beside
each to find it when it's sent whole, as an OpenSubsonic API key.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import os

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import AppPassword, User
from humpback.db.models.base import utcnow
from humpback.security.crypto import DecryptionError, TokenCipher

PURPOSE = "app_password"
MOST = 20  # a person's, at once
USED_EVERY = dt.timedelta(minutes=10)  # how often "last used" is written


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def make() -> str:
    """A password to type into an app: 20 letters and digits (100 bits)."""
    return base64.b32encode(os.urandom(13)).decode()[:20].lower()


async def create(
    db: AsyncSession, cipher: TokenCipher, user_id: int, name: str
) -> tuple[AppPassword, str]:
    secret = make()
    row = AppPassword(
        user_id=user_id,
        name=name.strip()[:80] or "An app",
        secret_enc=cipher.encrypt(secret, purpose=PURPOSE),
        secret_hash=_hash(secret),
    )
    db.add(row)
    await db.flush()
    return row, secret


async def listed(db: AsyncSession, user_id: int) -> list[AppPassword]:
    return list(
        await db.scalars(
            select(AppPassword).where(AppPassword.user_id == user_id).order_by(AppPassword.id)
        )
    )


async def _used(db: AsyncSession, row: AppPassword) -> User | None:
    now = utcnow()
    if row.last_used_at is None or now - row.last_used_at > USED_EVERY:
        row.last_used_at = now
        await db.commit()
    return await db.get(User, row.user_id)


async def by_key(db: AsyncSession, key: str) -> User | None:
    """Whose it is, sent whole (an API key)."""
    row = await db.scalar(select(AppPassword).where(AppPassword.secret_hash == _hash(key)))
    return await _used(db, row) if row is not None else None


async def _of(db: AsyncSession, username: str) -> list[AppPassword]:
    return list(
        await db.scalars(
            select(AppPassword)
            .join(User, User.id == AppPassword.user_id)
            .where(func.lower(User.username) == username.lower())
        )
    )


def _secret(cipher: TokenCipher, row: AppPassword) -> str | None:
    try:
        return cipher.decrypt(row.secret_enc, purpose=PURPOSE)
    except DecryptionError:  # APP_SECRET_KEY changed: it has to be made again
        return None


async def by_token(
    db: AsyncSession, cipher: TokenCipher, username: str, token: str, salt: str
) -> User | None:
    """Subsonic's sign-in: the person's name, a salt, and md5(password + salt)."""
    for row in await _of(db, username):
        secret = _secret(cipher, row)
        if secret is None:
            continue
        # (MD5 is what the protocol says; the password is random, not a person's own.)
        made = hashlib.md5((secret + salt).encode(), usedforsecurity=False).hexdigest()
        if hmac.compare_digest(made, token.lower()):
            return await _used(db, row)
    return None


async def by_password(db: AsyncSession, username: str, password: str) -> User | None:
    """The older sign-in: the name and the password as it is."""
    wanted = _hash(password)
    for row in await _of(db, username):
        if hmac.compare_digest(row.secret_hash, wanted):
            return await _used(db, row)
    return None
