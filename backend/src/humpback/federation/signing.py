"""Signing a request to another server, and checking one that came in: HTTP Message
Signatures (RFC 9421), the part of it two Humpback servers need.

What's signed, always in this order: the method, the path, the query, the body's digest (when
there's a body), `Humpback-To` (the key id of the server it's meant for, so a request can't be
passed on to another server that knows the signer too) and `Humpback-On-Behalf-Of` (the
person, when it's for one). The signature's parameters carry when it was made, a nonce, the
signer's key id, the algorithm and a tag. A request that covers anything else, or less, isn't
believed: there's one way to sign, so there's nothing to get wrong on the checking side.
"""

from __future__ import annotations

import base64
import hashlib
import re
import secrets
import time
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

LABEL = "hb"
TAG = "humpback"
TO = "humpback-to"
FOR = "humpback-on-behalf-of"
WINDOW = 300  # seconds either side of now a signature's time may be
PERSON = re.compile(r"^[^\s@\"\\]{1,255}$")
_PARAMS = re.compile(
    r'^\(([^)]*)\);created=(\d{1,12});nonce="([A-Za-z0-9_-]{16,64})"'
    r';keyid="([0-9a-f]{32})";alg="ed25519";tag="humpback"$'
)


class BadSignature(Exception):
    """The request isn't signed as it should be (why, for the log, not for the caller)."""


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def unb64(text: str) -> bytes:
    try:
        return base64.b64decode(text, validate=True)
    except ValueError as exc:
        raise BadSignature("not base64") from exc


def key_id(public: bytes) -> str:
    """What a key is known by: the first half of its SHA-256, in hex."""
    return hashlib.sha256(public).hexdigest()[:32]


def digest(body: bytes) -> str:
    return f"sha-256=:{b64(hashlib.sha256(body).digest())}:"


def _covered(body: bool, person: bool) -> list[str]:
    digest_too = ["content-digest"] if body else []
    return ["@method", "@path", "@query", *digest_too, TO, *([FOR] if person else [])]


def _base(
    method: str, path: str, query: str, headers: dict[str, str], covered: list[str], params: str
) -> bytes:
    lines = []
    for name in covered:
        if name == "@method":
            value = method.upper()
        elif name == "@path":
            value = path
        elif name == "@query":
            value = f"?{query}"
        else:
            value = headers[name].strip()
        lines.append(f'"{name}": {value}')
    lines.append(f'"@signature-params": {params}')
    return "\n".join(lines).encode()


def _params(covered: list[str], created: int, nonce: str, signer: str) -> str:
    names = " ".join(f'"{name}"' for name in covered)
    return f'({names});created={created};nonce="{nonce}";keyid="{signer}";alg="ed25519";tag="{TAG}"'


def sign(
    private: Ed25519PrivateKey,
    signer: str,
    *,
    method: str,
    path: str,
    query: str = "",
    body: bytes = b"",
    to: str,
    person: str | None = None,
    now: float | None = None,
) -> dict[str, str]:
    """The headers that sign a request: add them to it as they are."""
    if person is not None and not PERSON.match(person):
        raise ValueError("not a person's name")
    headers = {TO: to}
    if body:
        headers["content-digest"] = digest(body)
    if person is not None:
        headers[FOR] = person
    covered = _covered(bool(body), person is not None)
    created = int(now if now is not None else time.time())
    params = _params(covered, created, secrets.token_urlsafe(18), signer)
    signature = private.sign(_base(method, path, query, headers, covered, params))
    return {
        **headers,
        "signature-input": f"{LABEL}={params}",
        "signature": f"{LABEL}=:{b64(signature)}:",
    }


@dataclass(frozen=True)
class Signed:
    """What a request says of itself, before its signature is checked against a key."""

    signer: str  # the key id it says it's signed with
    nonce: str
    created: int
    person: str | None
    base: bytes
    signature: bytes

    def check(self, public: bytes) -> None:
        try:
            Ed25519PublicKey.from_public_bytes(public).verify(self.signature, self.base)
        except (InvalidSignature, ValueError) as exc:
            raise BadSignature("the signature doesn't match") from exc


def read(
    *,
    method: str,
    path: str,
    query: str,
    body: bytes,
    headers: dict[str, str],
    me: str,
    now: float | None = None,
) -> Signed:
    """A request's signature, read and checked for everything but the key: that it covers
    what it must, is meant for this server (`me`, our key id), is of now, and that the body is
    the one that was signed. `headers` by lower-case name."""
    given, signature = headers.get("signature-input", ""), headers.get("signature", "")
    if not given.startswith(f"{LABEL}=") or not signature.startswith(f"{LABEL}=:"):
        raise BadSignature("not signed")
    params = given[len(LABEL) + 1 :]
    found = _PARAMS.match(params)
    if found is None or not signature.endswith(":"):
        raise BadSignature("signed some other way")
    person = headers.get(FOR)
    if person is not None and not PERSON.match(person):
        raise BadSignature("not a person's name")
    covered = _covered(bool(body), person is not None)
    if found[1] != " ".join(f'"{name}"' for name in covered):
        raise BadSignature("doesn't cover what it must")
    if headers.get(TO, "").strip() != me:
        raise BadSignature("meant for another server")
    if body and headers.get("content-digest", "").strip() != digest(body):
        raise BadSignature("the body isn't the one signed")
    created = int(found[2])
    if abs((now if now is not None else time.time()) - created) > WINDOW:
        raise BadSignature("too old, or from the future")
    return Signed(
        signer=found[4],
        nonce=found[3],
        created=created,
        person=person,
        base=_base(method, path, query, headers, covered, params),
        signature=unb64(signature[len(LABEL) + 2 : -1]),
    )
