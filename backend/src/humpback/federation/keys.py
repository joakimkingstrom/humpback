"""This server's own key pair, and its name among other servers.

Ed25519, made the first time it's asked for. The private half is in the database, encrypted
with the cipher every stored secret uses (purpose "server_key"); the public half is given to
anyone who asks. When the key is changed, the old one signs the new (`proof`), and that's kept
with it, so a server that knows the old key can tell the new one is ours.

**The network key** is a second Ed25519 key, for humpback.network and buoys only, so that
nothing links the server there to the one its paired servers know. With it comes an X25519
key that others seal messages to through a buoy, signed by the network key (spec page 13).
Kept like the server's own key (purpose "network_key"), made the first time it's asked for.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.db.instance import _get, _put
from humpback.db.models import InstanceSetting, User
from humpback.federation.signing import b64, key_id, unb64
from humpback.security.crypto import TokenCipher

SETTING = "server_key"
NAME = "server_name"
PURPOSE = "server_key"
PROVES = b"humpback-key:"  # what the old key signs, before the new public key
NETWORK = "network_key"
NETWORK_PURPOSE = "network_key"  # (never renamed: it opens what's stored)
BOX_SIGNED = b"humpback-echo-box:"  # what the network key signs, before its box key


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


@dataclass(frozen=True)
class NetworkKey(OurKey):
    """The network key, and the X25519 key others seal messages to (`box`), signed by it."""

    box: X25519PrivateKey | None = None
    box_public: bytes = b""
    box_signature: bytes = b""


def _box_raw(box: X25519PrivateKey) -> tuple[bytes, bytes]:
    secret = box.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    public = box.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return secret, public


def _made_network(cipher: TokenCipher) -> dict[str, Any]:
    private, box = Ed25519PrivateKey.generate(), X25519PrivateKey.generate()
    secret, public = _raw(private)
    box_secret, box_public = _box_raw(box)
    return {
        "private_enc": cipher.encrypt(b64(secret), purpose=NETWORK_PURPOSE),
        "public": b64(public),
        "box_enc": cipher.encrypt(b64(box_secret), purpose=NETWORK_PURPOSE),
        "box_public": b64(box_public),
        "box_signature": b64(private.sign(BOX_SIGNED + box_public)),
    }


async def network(db: AsyncSession, cipher: TokenCipher) -> NetworkKey:
    """The network key, made now if there is none (as `ours`). The caller commits."""
    kept = await _get(db, NETWORK)
    if kept is None:
        await db.execute(
            insert(InstanceSetting)
            .values(key=NETWORK, value=_made_network(cipher))
            .on_conflict_do_nothing()
        )
        kept = await db.scalar(select(InstanceSetting.value).where(InstanceSetting.key == NETWORK))
        assert kept is not None
    private = Ed25519PrivateKey.from_private_bytes(
        unb64(cipher.decrypt(kept["private_enc"], purpose=NETWORK_PURPOSE))
    )
    box = X25519PrivateKey.from_private_bytes(
        unb64(cipher.decrypt(kept["box_enc"], purpose=NETWORK_PURPOSE))
    )
    return NetworkKey(
        private,
        _raw(private)[1],
        None,
        box=box,
        box_public=_box_raw(box)[1],
        box_signature=unb64(kept["box_signature"]),
    )


async def network_id(db: AsyncSession) -> str | None:
    """The network key's id, if there is one yet (read without the secret)."""
    kept = await _get(db, NETWORK)
    return key_id(unb64(kept["public"])) if kept is not None else None


def box_signed(public: bytes, box_public: bytes, signature: bytes) -> bool:
    """Whether a box key was signed by the network key it comes with."""
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, BOX_SIGNED + box_public)
    except Exception:  # a wrong signature, or bytes that aren't a key
        return False
    return len(box_public) == 32


def slot(name: str, me: OurKey) -> str:
    """Where a record this server signs itself is kept: one for each of its keys, so the
    one for humpback.network and the one for paired servers don't take each other's
    place."""
    return slots(name)[1] if isinstance(me, NetworkKey) else name


def slots(name: str) -> tuple[str, str]:
    """Both places a record is kept: the own key's, then the network key's."""
    return name, f"{name}:network"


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


async def name(db: AsyncSession) -> str:
    """What this server is called by others: the admin's choice, else "<owner>'s Humpback".

    The owner is the first admin, the one who set the server up; never the address, which
    others shouldn't learn from a name.
    """
    kept = await _get(db, NAME) or {}
    if kept.get("name"):
        return str(kept["name"])[:120]
    owner = await db.scalar(
        select(User.username).where(User.is_admin.is_(True)).order_by(User.id).limit(1)
    )
    return f"{owner}'s Humpback"[:120] if owner else "Humpback"


async def rename(db: AsyncSession, new: str) -> None:
    await _put(db, NAME, {"name": new.strip()[:120]})
