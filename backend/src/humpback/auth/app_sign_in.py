"""Signing the desktop app in from a browser, where passkeys and sign-in providers work.

The app keeps a secret and opens the browser at /app-sign-in with its hash (the challenge, as
PKCE's S256 has it). Whoever's signed in there says yes, and the server makes a code for that
challenge; the browser takes it back to the app (to an address on the computer only the app
listens at). The app swaps the code and its secret for a session of its own. A code is good
once, for a couple of minutes, and nothing without the secret, so one caught on the way is
no use to anyone else.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import secrets

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.models import AppSignIn, User
from humpback.security.crypto import hash_session_token

# How long a code is good for: long enough to get back to the app.
GOOD_FOR = dt.timedelta(minutes=2)


def challenge_for(secret: str) -> str:
    """The challenge a secret makes: its SHA-256, base64url without padding."""
    digest = hashlib.sha256(secret.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


async def issue(db: AsyncSession, user: User, challenge: str) -> str:
    """A code for the app that sent this challenge, signing it in as this person."""
    now = dt.datetime.now(dt.UTC)
    await db.execute(delete(AppSignIn).where(AppSignIn.expires_at <= now))
    code = secrets.token_urlsafe(32)
    db.add(
        AppSignIn(
            code_hash=hash_session_token(code),
            challenge=challenge,
            user_id=user.id,
            expires_at=now + GOOD_FOR,
        )
    )
    await db.commit()
    return code


async def redeem(db: AsyncSession, code: str, secret: str) -> User | None:
    """Who the code signs in, if it's good and the secret is the one it was made for. Either
    way it's used up: a wrong secret doesn't get another try."""
    found = await db.scalar(
        select(AppSignIn).where(AppSignIn.code_hash == hash_session_token(code))
    )
    if found is None:
        return None
    await db.delete(found)
    await db.flush()
    good = found.expires_at > dt.datetime.now(dt.UTC) and hmac.compare_digest(
        found.challenge, challenge_for(secret)
    )
    user = await db.get(User, found.user_id) if good else None
    await db.commit()
    return user
