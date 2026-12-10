"""Other servers this one is paired with (Settings → Other servers, admins)."""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, Field


class PeerOut(BaseModel):
    id: int
    name: str
    address: str
    key_id: str
    invited: bool = Field(description="It used a link made here (else: this one used its link).")
    requests_per_hour: int
    created_at: dt.datetime
    key_changed_at: dt.datetime | None
    last_heard_at: dt.datetime | None = Field(description="Its last signed request here.")
    last_reached_at: dt.datetime | None = Field(description="Our last request it answered.")


class PeerInviteOut(BaseModel):
    id: int
    note: str | None
    created_at: dt.datetime
    expires_at: dt.datetime
    link: str | None = Field(default=None, description="Only when it's just been made.")


class PeerInviteIn(BaseModel):
    note: str | None = Field(default=None, max_length=120, description="Who it's for.")


class PairIn(BaseModel):
    link: str = Field(min_length=10, max_length=1000, description="The other server's link.")


class PeerChange(BaseModel):
    requests_per_hour: int = Field(ge=0, le=100_000, description="0: nothing is answered.")


class FederationOut(BaseModel):
    """This server among others: what it's called, where, its key, and who it knows."""

    name: str
    address: str
    key_id: str
    reachable: bool = Field(
        description="The address is https: other servers can use a link made here."
    )
    peers: list[PeerOut]
    invites: list[PeerInviteOut]


class ServerNameIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class HelloOut(BaseModel):
    ok: bool
    detail: str = Field(description="What the other server said, or why it couldn't be asked.")


class KeyChangeOut(BaseModel):
    key_id: str
    told: list[str] = Field(description="Paired servers that took the new key.")
    missed: list[str] = Field(
        description="Those that couldn't be told: they catch up when they next check."
    )


class PeerGrantIn(BaseModel):
    person: str = Field(min_length=1, max_length=255, pattern=r"^[^\s@\"\\]+$")
    what: str = Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9-]*$")


class PeerGrantOut(PeerGrantIn):
    id: int
    created_at: dt.datetime
