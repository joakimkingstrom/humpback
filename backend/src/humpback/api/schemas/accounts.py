"""Signing in and the profile, Plex servers and their libraries, who may use the app (admin),
Tailscale, how every connection is doing, the bell's notifications, and the about and health
answers."""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, Field

from humpback.api.schemas.settings import Preferences


class UserOut(BaseModel):
    id: int
    username: str
    email: str | None
    thumb_url: str | None
    is_admin: bool
    has_password: bool = Field(
        default=False, description="Can sign in with the name and a password."
    )
    plex: bool = Field(default=True, description="A plex.tv account is behind it.")
    preferences: Preferences = Field(default_factory=Preferences)


class PinStartIn(BaseModel):
    in_browser: bool = Field(
        default=False,
        description="Approving in the browser for the desktop app: Plex sends the browser to "
        "a page that says to go back to the app, which finishes connecting itself.",
    )


class PinStartOut(BaseModel):
    auth_url: str


class SetupOut(BaseModel):
    claimed: bool = Field(description="Someone has signed in (so no setup code is needed).")


USERNAME = r"^[A-Za-z0-9][A-Za-z0-9._-]{1,31}$"


class LoginIn(BaseModel):
    username: str = Field(max_length=255)
    password: str = Field(max_length=256)


class AppSignInIn(BaseModel):
    """The desktop app's challenge: the base64url SHA-256 of a secret it keeps."""

    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    access: bool = Field(
        default=False,
        description="Also give the app the Cloudflare Access token this browser came through "
        "with (the iPhone app: it can't use Safari's cookies, so it sends the token itself).",
    )


class AppSignInCodeOut(BaseModel):
    """The code to take back to the app: good once, for two minutes, with the app's secret."""

    code: str
    access: str | None = Field(
        default=None,
        description="When asked for: Cloudflare Access's token for this server, as the browser "
        "came with it. None when it didn't come through Access.",
    )


class AppSignInRedeemIn(BaseModel):
    """The code the browser brought back, and the secret the challenge was made from."""

    code: str = Field(max_length=128)
    secret: str = Field(pattern=r"^[A-Za-z0-9._~-]{43,128}$")


class AccountIn(BaseModel):
    """A new account's name and password (from an invite link, or the very first one)."""

    username: str = Field(
        pattern=USERNAME, description="2-32 letters, digits, dots, dashes or underscores."
    )
    password: str = Field(min_length=10, max_length=256)
    setup_code: str | None = Field(
        default=None, max_length=64, description="For the very first account: from the log."
    )


class PasswordIn(BaseModel):
    current: str | None = Field(default=None, max_length=256)
    new: str = Field(min_length=10, max_length=256)


class NewPasswordIn(BaseModel):
    password: str = Field(min_length=10, max_length=256)


class InviteStateOut(BaseModel):
    """What an invite link is for, to whoever opens it."""

    kind: Literal["account", "reset"]
    username: str | None = Field(default=None, description="A reset link: whose password.")


class InviteIn(BaseModel):
    note: str | None = Field(default=None, max_length=120)


class InviteOut(BaseModel):
    id: int
    kind: Literal["account", "reset"]
    note: str | None
    username: str | None = Field(default=None, description="A reset link: whose password.")
    created_at: dt.datetime
    expires_at: dt.datetime
    token: str | None = Field(
        default=None, description="Only when it's just been made: the link is /invite/<token>."
    )


class PasskeyAnswer(BaseModel):
    """What the browser's passkey prompt gave back (its `toJSON()`)."""

    credential: dict[str, Any]
    name: str | None = Field(default=None, max_length=60, description="A new one's name.")


class PasskeyOut(BaseModel):
    id: int
    name: str
    host: str = Field(description="The address it works at.")
    created_at: dt.datetime
    last_used_at: dt.datetime | None


class SignedInOut(BaseModel):
    key: str = Field(description="Names the session, to sign it out.")
    device: str = Field(description='From its user agent: "The iPhone app", "Safari on Mac".')
    signed_in_at: dt.datetime
    last_used_at: dt.datetime = Field(description="Kept to the hour.")
    current: bool = Field(description="The session this request came with.")


class AppPasswordIn(BaseModel):
    name: str = Field(min_length=1, max_length=80, description="Which app it's for.")


class AppPasswordOut(BaseModel):
    id: int
    name: str
    created_at: dt.datetime
    last_used_at: dt.datetime | None
    password: str | None = Field(
        default=None, description="Only when it's just been made: shown once."
    )


class AppAccessOut(BaseModel):
    """What to type into another app (a Subsonic one) to use Humpback from it."""

    available: bool = Field(description="There's a music folder: other apps have a library.")
    username: str
    passwords: list[AppPasswordOut]


class PinCheckOut(BaseModel):
    status: Literal["pending", "ok", "expired", "denied"]
    detail: str | None = None
    user: UserOut | None = None


class LibraryOut(BaseModel):
    """A server the current user has connected to Humpback."""

    id: int
    machine_identifier: str
    name: str
    is_owner: bool
    approved: bool
    connection_kind: str
    kind: str = Field(
        default="plex",
        description='"plex": a Plex server; "own": the library of Humpback\'s own, read '
        "from the music folder, which everyone on the instance sees.",
    )
    music_section_keys: list[str]
    last_connected_at: dt.datetime | None
    shared: Literal["none", "all", "mine"] = Field(
        default="none",
        description="Libraries shared with you by other servers: none are, or they're shown "
        'with your own as one library ("all"), or left out for now ("mine").',
    )
    shared_friend: int | None = Field(
        default=None,
        description="With \"all\": one friend's library on its own (its pairing's id, as the "
        "shared libraries list gives it): only what that server has is seen.",
    )
    my_library_made: bool = Field(
        default=False, description="You've made a library of your own within this one."
    )
    my_library_on: bool = Field(
        default=False,
        description="It's what you see: lists, search, games, and radios keep to it. "
        '`shared` is then never "all": libraries shared with you are left out of it.',
    )


class LibrarySharedIn(BaseModel):
    shown: bool = Field(description="True: everything. False: only your own server's music.")
    friend: int | None = Field(
        default=None,
        description="With shown: only this friend's library (its pairing's id).",
    )


class AvailableServerOut(BaseModel):
    """A server the user can see on plex.tv."""

    machine_identifier: str
    name: str
    owned: bool
    online: bool
    version: str | None
    connected: bool
    allowed: bool


class ConnectServerIn(BaseModel):
    machine_identifier: str = Field(min_length=1, max_length=64)


class ProbeOut(BaseModel):
    uri_host: str
    kind: str
    ok: bool
    error: str | None


class ConnectServerOut(BaseModel):
    server: LibraryOut
    probes: list[ProbeOut]


class SectionOut(BaseModel):
    key: str
    title: str
    selected: bool


class SelectSectionsIn(BaseModel):
    keys: list[str] = Field(max_length=50)


class AdminLibraryOut(BaseModel):
    id: int
    machine_identifier: str
    name: str
    approved: bool
    user_count: int


class AdminLibraryIn(BaseModel):
    approved: bool


class AdminUserOut(BaseModel):
    id: int
    username: str
    email: str | None
    thumb_url: str | None
    is_admin: bool
    created_at: dt.datetime
    last_login_at: dt.datetime | None
    server_count: int
    has_password: bool = False
    openid: list[str] = Field(
        description="The OpenID providers linked to the account, by name (OpenID, when it isn't "
        "the one set up here). Cloudflare Access isn't counted.",
    )


class AdminUserIn(BaseModel):
    is_admin: bool


class WorkerHealth(BaseModel):
    healthy: bool
    last_heartbeat: dt.datetime | None


class AboutOut(BaseModel):
    version: str = Field(description="e.g. 0.2.212; ends in -staging or -dev for those builds.")
    channel: Literal["release", "staging", "dev"]
    commit: str | None
    source_url: str
    releases_url: str


class LatestReleaseOut(BaseModel):
    version: str = Field(description="The newest release on GitHub, e.g. 0.2.300.")
    url: str = Field(description="Its release notes.")
    published_at: dt.datetime | None
    newer: bool = Field(description="Newer than the version running.")
    checked_at: dt.datetime


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str = Field(description="e.g. 0.1.212 for a published image; ends in -dev otherwise.")
    commit: str | None = Field(description="The commit the image was built from, if known.")
    database: bool
    worker: WorkerHealth
    api_level: int = Field(
        description="Raised whenever a route the iPhone app uses changes (humpback.api.app_api)."
    )
    api_oldest: int = Field(
        description="The oldest API level an app may be built for and still work with this server."
    )


class ConnectionStatus(BaseModel):
    name: str
    group: Literal["yours", "instance"]
    state: Literal["ok", "warning", "error", "off"] = Field(
        description="off: not set up; warning: working, but look (nearly at a limit)."
    )
    subtitle: str | None = Field(
        default=None, description="Which one: the server's, account's or calendar's name."
    )
    detail: str | None = None
    usage: float | None = Field(
        default=None, description="Share of a request limit used (0-1), for admins."
    )
    link: str | None = Field(default=None, description="Where it's set up or fixed.")


class NotificationPart(BaseModel):
    title: str
    detail: str | None


class NotificationOut(BaseModel):
    id: int
    ids: list[int] = Field(
        description="All it stands for: more than one when several of a type that came close "
        "together are shown as one. Read, dismiss, and hide each of them."
    )
    level: Literal["warning", "error", "info"] = Field(
        description="warning / error: something needs a look; info: news (new gigs)."
    )
    title: str
    detail: str | None
    parts: list[NotificationPart] = Field(
        description="What each of several shown as one says, the newest first; empty for one "
        "alone, and for new music, whose title and detail give the total."
    )
    link: str | None
    instance: bool = Field(description="About this Humpback (for admins), not just you.")
    first_at: dt.datetime
    updated_at: dt.datetime
    resolved_at: dt.datetime | None = Field(description="Fixed (it went away by itself).")
    read: bool
    offer: int | None = Field(
        default=None,
        description="A library a paired server offers you: its id in Shared with you, to add "
        "it from here (or ignore this: dismiss).",
    )


class NotificationsOut(BaseModel):
    items: list[NotificationOut]
    unread: int


class NotificationsReadIn(BaseModel):
    ids: list[int] | None = Field(default=None, description="Left out: all of them.")


class ProfileLibrary(BaseModel):
    name: str
    is_owner: bool


class ProfileOut(BaseModel):
    username: str
    email: str | None
    thumb_url: str | None
    is_admin: bool
    joined_at: dt.datetime
    servers: list[ProfileLibrary]
    scrobbles: int
    first_listen_at: dt.datetime | None
    ratings: int = Field(description="Everything rated: tracks, albums and artists together.")
    rated_tracks: int = 0
    rated_albums: int = 0
    rated_artists: int = 0
    gigs: int


class TailscaleOut(BaseModel):
    available: bool = Field(description="Tailscale's container is there (the compose profile).")
    state: str | None = Field(description="NeedsLogin, Running, Stopped...")
    url: str | None = Field(description="Humpback's address on the tailnet.")
    login_url: str | None = Field(description="Where to sign the container in to Tailscale.")
    https: bool = Field(description="The tailnet gives it HTTPS certificates.")
    funnel_allowed: bool = Field(description="The tailnet's policy lets it use Funnel.")
    serve: bool = Field(description="Humpback is served on the tailnet (HTTPS).")
    funnel: bool = Field(description="...and on the internet (Funnel).")
    disconnected: bool = Field(
        default=False, description="An admin disconnected it (still signed in; kept so)."
    )
    error: str | None = None


class TailscaleIn(BaseModel):
    serve: bool
    funnel: bool = False


class ApiTokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=80, description="What it's for.")
    areas: dict[str, Literal["read", "write"]] = Field(
        description="Each area it may use (humpback.api_tokens.AREAS): to read, or to change "
        "too. An area left out can't be used."
    )
    expires_in_days: Literal[30, 90, 365] | None = Field(
        default=90, description="When it stops working; null: never."
    )


class ApiTokenOut(BaseModel):
    id: int
    name: str
    shown: str = Field(description="Its start, to tell tokens apart.")
    areas: dict[str, Literal["read", "write"]]
    created_at: dt.datetime
    expires_at: dt.datetime | None
    last_used_at: dt.datetime | None
    token: str | None = Field(
        default=None, description="Only when it's just been made: shown once."
    )
