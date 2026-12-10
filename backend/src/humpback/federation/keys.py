"""This server's own key pair, and its name among other servers.

Ed25519, made the first time it's asked for. The private half is in the database, encrypted
with the cipher every stored secret uses (purpose "server_key"); the public half is given to
anyone who asks. When the key is changed, the old one signs the new (`proof`), and that's kept
with it, so a server that knows the old key can tell the new one is ours.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.config import Settings
from humpback.db.instance import _get, _put
from humpback.db.models import InstanceSetting
from humpback.federation.signing import b64, key_id, unb64
from humpback.security.crypto import TokenCipher

SETTING = "server_key"
NAME = "server_name"
PURPOSE = "server_key"
PROVES = b"humpback-key:"  # what the old key signs, before the new public key


@dataclass(frozen=True)
class OurKey:
    private: Ed25519PrivateKey
    public: bytes
    previous: dict[str, str] | None  # {"key_id", "proof"}: the key before, vouching for this

    @property
    def id(self) -> str:
        return key_id(self.public)


def _raw(private: Ed25519PrivateKey) -> tuple[bytes, bytes]:
    secret = private.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return secret, public


def _stored(cipher: TokenCipher, private: Ed25519PrivateKey) -> dict[str, Any]:
    secret, public = _raw(private)
    return {"private_enc": cipher.encrypt(b64(secret), purpose=PURPOSE), "public": b64(public)}


def _read(cipher: TokenCipher, kept: dict[str, Any]) -> OurKey:
    secret = unb64(cipher.decrypt(kept["private_enc"], purpose=PURPOSE))
    private = Ed25519PrivateKey.from_private_bytes(secret)
    return OurKey(private, _raw(private)[1], kept.get("previous"))


async def ours(db: AsyncSession, cipher: TokenCipher) -> OurKey:
    """The server's key, made now if it has none (the first of two web processes to try
    makes it; the other reads that one). The caller commits."""
    kept = await _get(db, SETTING)
    if kept is None:
        made = _stored(cipher, Ed25519PrivateKey.generate())
        await db.execute(
            insert(InstanceSetting).values(key=SETTING, value=made).on_conflict_do_nothing()
        )
        kept = await db.scalar(select(InstanceSetting.value).where(InstanceSetting.key == SETTING))
        assert kept is not None
    return _read(cipher, kept)


async def change(db: AsyncSession, cipher: TokenCipher) -> tuple[OurKey, OurKey]:
    """A new key in place of the server's: (the old one, the new one). The old one's
    signature over the new is kept with it. The caller commits."""
    old = await ours(db, cipher)
    private = Ed25519PrivateKey.generate()
    proof = b64(old.private.sign(PROVES + _raw(private)[1]))
    previous = {"key_id": old.id, "proof": proof}
    await _put(db, SETTING, {**_stored(cipher, private), "previous": previous})
    return old, await ours(db, cipher)


def follows(old_public: bytes, new_public: bytes, proof: str) -> bool:
    """Whether the holder of the old key signed the new one."""
    try:
        Ed25519PublicKey.from_public_bytes(old_public).verify(unb64(proof), PROVES + new_public)
    except Exception:  # a wrong signature, or bytes that aren't a key or base64
        return False
    return True


async def name(db: AsyncSession, settings: Settings) -> str:
    """What this server is called by others: the admin's choice, else its address's host."""
    kept = await _get(db, NAME) or {}
    return str(kept.get("name") or urlsplit(settings.app_url).hostname or "Humpback")[:120]


async def rename(db: AsyncSession, new: str) -> None:
    await _put(db, NAME, {"name": new.strip()[:120]})
