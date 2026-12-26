"""People and the instance: users, their sessions, Plex servers and each user's connection to
one, instance settings, the shared rate gates, notifications, achievements, time in the app."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    ForeignKey,
    Index,
    LargeBinary,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from humpback.db.models.base import Base, TimestampMixin, utcnow


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # None: an account of Humpback's own (made from an invite link), not a plex.tv one.
    plex_account_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    plex_uuid: Mapped[str | None] = mapped_column(String(64))
    username: Mapped[str] = mapped_column(String(255))
    # To sign in with the name and a password instead of plex.tv (humpback.auth.passwords);
    # None: no password set.
    password_hash: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(String(320))
    thumb_url: Mapped[str | None] = mapped_column(Text)
    # plex.tv account token, encrypted (purpose "user.plex_token").
    plex_token_enc: Mapped[str] = mapped_column(Text)
    is_admin: Mapped[bool] = mapped_column(default=False)
    last_login_at: Mapped[dt.datetime | None]
    # Per-user settings (see api.schemas.Preferences), e.g. the accent colour.
    preferences: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    # What they may do with music requests, where it differs from the default (see
    # humpback.music_requests); None: the default.
    music_permission: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    sessions: Mapped[list[Session]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    servers: Mapped[list[LibraryConnection]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class Invite(Base):
    """An invite link (humpback.auth.invites): a new account for whoever opens it, or, made
    for an account, a new password for it. Good once, until it runs out."""

    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    # SHA-256 of the link's token; the token itself is only in the link.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # A reset link: the account whose password it sets.
    for_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    note: Mapped[str | None] = mapped_column(String(120))  # who it's for, in the admin's words
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[dt.datetime]
    used_at: Mapped[dt.datetime | None]
    used_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Passkey(Base):
    """A passkey someone signs in with (api/routes/passkeys.py): the public half of a key
    pair their device keeps, for one address (`rp_id`, its host)."""

    __tablename__ = "passkeys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    credential_id: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    # The device's count of uses, where it keeps one: it only goes up (a copy shows).
    sign_count: Mapped[int] = mapped_column(BigInteger, default=0)
    rp_id: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    last_used_at: Mapped[dt.datetime | None]


class UserIdentity(Base):
    """A sign-in from outside, linked to a user (humpback.auth.identities): Cloudflare Access's
    token, or an OpenID Connect provider, by the issuer and the subject it names. Linked by
    the person while signed in; it never makes a user."""

    __tablename__ = "user_identities"
    __table_args__ = (UniqueConstraint("issuer", "subject"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    issuer: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(320))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    last_used_at: Mapped[dt.datetime | None]


class Session(Base):
    __tablename__ = "sessions"

    # SHA-256 of the session token; the token itself only lives in the user's cookie.
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    last_seen_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[dt.datetime] = mapped_column(index=True)
    user_agent: Mapped[str | None] = mapped_column(String(512))

    user: Mapped[User] = relationship(back_populates="sessions")


class AppSignIn(Base):
    """A sign-in for the desktop app, made in a browser (humpback.auth.app_sign_in): its code
    goes back to the app, which swaps it for a session of its own. Good once, for a couple of
    minutes, and only with the secret whose hash the app sent first."""

    __tablename__ = "app_sign_ins"

    # SHA-256 of the code; the code itself only goes to the app.
    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The app's challenge: the base64url SHA-256 of a secret it keeps (PKCE's S256).
    challenge: Mapped[str] = mapped_column(String(64))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[dt.datetime] = mapped_column(index=True)


class Library(TimestampMixin, Base):
    __tablename__ = "libraries"

    id: Mapped[int] = mapped_column(primary_key=True)
    machine_identifier: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(255))
    # plex: a Plex server's library, mirrored. own: a library of Humpback's own, from the
    # music folder's files (humpback.own_library).
    kind: Mapped[str] = mapped_column(String(8), default="plex", server_default="plex")
    # Approved servers: in "servers" access mode, users need access to one of these.
    approved: Mapped[bool] = mapped_column(default=False)
    # Saving artist images as artist.jpg in the artist folders (owner setting): Plex's
    # path prefix maps to where the music is mounted in Humpback's containers.
    folder_save: Mapped[bool] = mapped_column(default=False, server_default="false")
    library_path_prefix: Mapped[str | None] = mapped_column(Text)
    local_path_prefix: Mapped[str | None] = mapped_column(Text)
    # The worker's last check of the folder mapping (only the worker sees music files):
    # {"requested_at", "checked_at", "root_ok", "problem", "example": {...}}.
    folder_check: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default="{}")
    # Tag editing writes to music files: off until the owner turns it on.
    tag_editing: Mapped[bool] = mapped_column(default=False, server_default="false")
    # The server's public IP (from plex.tv), and where that is: home-network plays are
    # placed here on the listens map.
    public_address: Mapped[str | None] = mapped_column(String(64))
    # The dials left out of the DJ button's (a playing station's dials), by name: "heavy",
    # or one of the server's own by its slug (owner setting, Sonic analysis → Dial presets).
    tuner_hidden: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # The words the owner gave a dial's two ends, by dial as above: {"energy": {"low": "Zen",
    # "high": "Techno Viking"}}. Only what was changed: the rest keeps the dial's own words.
    dial_words: Mapped[dict[str, dict[str, str]]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )

    users: Mapped[list[LibraryConnection]] = relationship(back_populates="server")


class LibraryConnection(TimestampMixin, Base):
    """A user's connection to a library: Humpback's own, or a Plex server's (then with that
    user's own server access token)."""

    __tablename__ = "library_connections"
    __table_args__ = (UniqueConstraint("user_id", "library_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), index=True
    )
    # Server access token, encrypted (purpose "user_server.access_token").
    access_token_enc: Mapped[str] = mapped_column(Text)
    is_owner: Mapped[bool] = mapped_column(default=False)
    connection_uri: Mapped[str] = mapped_column(Text)
    connection_kind: Mapped[str] = mapped_column(String(16))  # local | remote | relay
    music_section_keys: Mapped[list[str]] = mapped_column(default=list)
    # "Only mine": libraries shared with them are left out of what they see (still accepted).
    without_shared: Mapped[bool] = mapped_column(default=False, server_default="false")
    # One friend's library on its own (a pairing): only what that server has is seen.
    shared_peer_id: Mapped[int | None] = mapped_column(ForeignKey("peers.id", ondelete="SET NULL"))
    # Their own part of the library (humpback.my_library): whether they've made one, and
    # whether it's what they see.
    my_library_made: Mapped[bool] = mapped_column(default=False, server_default="false")
    my_library_on: Mapped[bool] = mapped_column(default=False, server_default="false")
    last_connected_at: Mapped[dt.datetime | None]
    # When the ready-made radio stations were given out (once: deleting one keeps it gone).
    stations_seeded_at: Mapped[dt.datetime | None]
    # The ready-made stations given out (their kinds; None with stations_seeded_at: the first
    # three), so one added later is given out once too, and a deleted one isn't again.
    ready_made_given: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))

    user: Mapped[User] = relationship(back_populates="servers")
    server: Mapped[Library] = relationship(back_populates="users", lazy="joined")


class AppPassword(Base):
    """A password of a person's for another app (humpback.app_passwords): what a Subsonic
    app signs in with, in place of the account's own password. Made by Humpback, and kept
    so that it can be read back (encrypted, purpose "app_password"): Subsonic's sign-in sends
    a hash of the password and a salt, which only the password itself can be checked against."""

    __tablename__ = "app_passwords"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))  # which app it's for, in the person's words
    secret_enc: Mapped[str] = mapped_column(Text)
    # SHA-256 of it: to find it when it's sent whole (as an API key).
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    last_used_at: Mapped[dt.datetime | None]


class ApiToken(Base):
    """A token of a person's for Humpback's own API (humpback.api_tokens): for their scripts
    and tools, with only the areas they chose, each to read or to change. Kept as a SHA-256
    only: it's shown once, when it's made."""

    __tablename__ = "api_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))  # what it's for, in the person's words
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # Its start ("hb_" and six more), to tell tokens apart.
    shown: Mapped[str] = mapped_column(String(16))
    # Area name -> "read" or "write" (humpback.api_tokens.AREAS); an area left out isn't allowed.
    areas: Mapped[dict[str, str]] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[dt.datetime | None]
    last_used_at: Mapped[dt.datetime | None]


class InstanceSetting(Base):
    """Key/value store for instance-wide settings and state (access mode, heartbeats...)."""

    __tablename__ = "instance_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]]
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now(), onupdate=utcnow)


class Notification(Base):
    """Something in the bell (Phase 17): a problem (something someone relies on stopped
    working or nears a limit; resolved when it goes away) or news (level "info": new gigs,
    top-10 changes). One row per `key`: repeats update it. `user_id` None: about the
    instance, for admins."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user", "user_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    key: Mapped[str] = mapped_column(Text, unique=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    level: Mapped[str] = mapped_column(String(8))  # warning | error | info
    title: Mapped[str] = mapped_column(Text)
    detail: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)
    # What it tells of, for a type whose several are told as one total (new_music.Arrived).
    about: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    first_at: Mapped[dt.datetime]
    updated_at: Mapped[dt.datetime]
    resolved_at: Mapped[dt.datetime | None]
    hidden_at: Mapped[dt.datetime | None]  # an admin dismissed it for everyone


class NotificationState(Base):
    """A person's read / dismissed state of a notification."""

    __tablename__ = "notification_states"
    __table_args__ = (PrimaryKeyConstraint("notification_id", "user_id"),)

    notification_id: Mapped[int] = mapped_column(ForeignKey("notifications.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    read_at: Mapped[dt.datetime | None]
    dismissed_at: Mapped[dt.datetime | None]


class UserAchievement(Base):
    """An achievement a person unlocked (see humpback.achievements), and when they saw
    its celebration."""

    __tablename__ = "user_achievements"
    __table_args__ = (PrimaryKeyConstraint("user_id", "achievement"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    achievement: Mapped[str] = mapped_column(String(64))
    unlocked_at: Mapped[dt.datetime]
    seen_at: Mapped[dt.datetime | None]


class AppTime(Base):
    """Time spent with Humpback open and in use, per person and day (for Rewind)."""

    __tablename__ = "app_time"
    __table_args__ = (PrimaryKeyConstraint("user_id", "day"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    day: Mapped[dt.date] = mapped_column(Date)
    seconds: Mapped[int] = mapped_column(default=0)


class RateGate(Base):
    """An outside service that allows a request every so often (MusicBrainz: one a second):
    the next moment one may be made, taken by whichever process asks (`shared.gate`), so the
    web app's processes and the worker keep to the limit together."""

    __tablename__ = "rate_gates"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    next_at: Mapped[dt.datetime]
