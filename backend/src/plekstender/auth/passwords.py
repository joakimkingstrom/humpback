"""Passwords for accounts of Plekstender's own (no plex.tv needed to sign in).

Stored as Argon2id (RFC 9106's second recommended setting: 64 MiB, three passes, four
lanes), each with a salt of its own, in one string that names its settings, so they can be
raised later and older ones still checked. Working one out takes a moment on purpose, and
is done off the event loop.
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import os

from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

MEMORY_KIB, PASSES, LANES, LENGTH = 64 * 1024, 3, 4, 32
MIN_LENGTH, MAX_LENGTH = 10, 256
# Checked when there's no such account, so "no such name" takes as long as "wrong password".
_NOBODY = "argon2id$65536$3$4$c2FsdHNhbHRzYWx0c2FsdA==$" + base64.b64encode(bytes(32)).decode()


def _derive(password: str, salt: bytes, memory: int, passes: int, lanes: int, length: int) -> bytes:
    kdf = Argon2id(salt=salt, length=length, iterations=passes, lanes=lanes, memory_cost=memory)
    return kdf.derive(password.encode())


def _hash(password: str) -> str:
    salt = os.urandom(16)
    key = _derive(password, salt, MEMORY_KIB, PASSES, LANES, LENGTH)
    encoded = (base64.b64encode(salt).decode(), base64.b64encode(key).decode())
    return f"argon2id${MEMORY_KIB}${PASSES}${LANES}${encoded[0]}${encoded[1]}"


def _matches(password: str, stored: str) -> bool:
    try:
        kind, memory, passes, lanes, salt, key = stored.split("$")
        if kind != "argon2id":
            return False
        wanted = base64.b64decode(key)
        found = _derive(
            password, base64.b64decode(salt), int(memory), int(passes), int(lanes), len(wanted)
        )
    except Exception:  # (a stored value that can't be read matches nothing)
        return False
    return hmac.compare_digest(found, wanted)


async def hashed(password: str) -> str:
    return await asyncio.to_thread(_hash, password)


async def matches(password: str, stored: str | None) -> bool:
    """Whether `password` is the stored one. With none stored, the work is done all the
    same and the answer is no."""
    found = await asyncio.to_thread(_matches, password, stored or _NOBODY)
    return found and stored is not None
