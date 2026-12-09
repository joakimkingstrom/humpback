"""Music requests: people who aren't admins ask for an album or an artist to be added; admins
approve (it goes to Lidarr) or decline. Some people may add albums themselves, within limits.

What each person may do (`MusicPermission`): nothing, request, or add. An admin sets a default
(Settings → Admin → Users & access) and, where it differs, each person's own. Admins always add,
without limits. Adding is limited per week or month: albums, tracks, gigabytes (counted once
downloaded), and which kinds of release; anything beyond the limits becomes a request instead of
being refused. Artists are always requests (they can mean many albums). Without Lidarr, requests
are still made, and admins mark them done by hand.

Requests and direct adds are both kept (`music_requests`): adds count towards the limits.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from plekstender import lidarr, notifications
from plekstender.config import Settings
from plekstender.db.instance import get_instance_value, put_instance_value
from plekstender.db.models import MusicRequest, Notification, User

DEFAULT_KEY = "music_requests"
WAITING_KEY = "requests:waiting"  # the admins' notification
DECIDED_KEY = "requests:decided:"  # + the request's id: the asker's

Permission = Literal["none", "request", "add"]
ReleaseKind = Literal["album", "ep", "single", "live", "compilation", "soundtrack", "other"]
KINDS: tuple[ReleaseKind, ...] = (
    "album", "ep", "single", "live", "compilation", "soundtrack", "other",
)  # fmt: skip
KIND_NAMES = {
    "album": "albums", "ep": "EPs", "single": "singles", "live": "live albums",
    "compilation": "compilations", "soundtrack": "soundtracks", "other": "other releases",
}  # fmt: skip
Status = Literal["waiting", "approved", "downloaded", "declined", "failed", "done"]
# What counts as added (towards limits, and as already asked for).
ADDED: tuple[Status, ...] = ("approved", "downloaded", "done")
OPEN: tuple[Status, ...] = ("waiting", *ADDED)
ArtistMonitor = Literal["none", "future", "latest", "all"]


class Limits(BaseModel):
    """How much someone may add themselves; None: no limit."""

    period: Literal["week", "month"] = "month"
    albums: int | None = Field(default=None, ge=0, le=10_000)
    tracks: int | None = Field(default=None, ge=0, le=1_000_000)
    gigabytes: float | None = Field(default=None, ge=0, le=100_000)
    kinds: list[ReleaseKind] = Field(default_factory=lambda: list(KINDS))


class MusicPermission(BaseModel):
    permission: Permission = "request"
    limits: Limits = Field(default_factory=Limits)


ADMIN = MusicPermission(permission="add")


async def default_permission(db: AsyncSession) -> MusicPermission:
    """Everyone's, unless set for them. Before it was set: from Lidarr's old access switch
    (everyone could add: add without limits; only admins: request)."""
    stored = await get_instance_value(db, DEFAULT_KEY)
    if stored:
        return MusicPermission.model_validate(stored)
    old = await get_instance_value(db, lidarr.KEY) or {}
    return MusicPermission(permission="add" if old.get("access") == "everyone" else "request")


async def set_default_permission(db: AsyncSession, value: MusicPermission) -> None:
    await put_instance_value(db, DEFAULT_KEY, value.model_dump())


def own_permission(user: User) -> MusicPermission | None:
    """Someone's own permission, where it differs from the default."""
    stored = user.music_permission
    return MusicPermission.model_validate(stored) if stored else None


async def permission_for(db: AsyncSession, user: User) -> MusicPermission:
    if user.is_admin:
        return ADMIN
    return own_permission(user) or await default_permission(db)


def release_kind(album: dict[str, Any]) -> ReleaseKind:
    """A Lidarr album's kind: its secondary types first (a live EP is live), then its type."""
    secondary = {str(t).lower() for t in album.get("secondaryTypes") or []}
    for kind in ("live", "compilation", "soundtrack"):
        if kind in secondary:
            return kind
    if secondary & {"remix", "mixtape/street", "dj-mix", "demo", "spokenword", "interview"}:
        return "other"
    primary = str(album.get("albumType") or "").lower()
    return primary if primary in ("album", "ep", "single") else "other"  # type: ignore[return-value]


def track_count(album: dict[str, Any]) -> int | None:
    stats = album.get("statistics") or {}
    if stats.get("totalTrackCount"):
        return int(stats["totalTrackCount"])
    counts = [int(r.get("trackCount") or 0) for r in album.get("releases") or []]
    return max(counts) if any(counts) else None


def period_start(period: str, now: dt.datetime) -> dt.datetime:
    """The start of this week (Monday) or month, in UTC."""
    day = now.astimezone(dt.UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "week":
        return day - dt.timedelta(days=day.weekday())
    return day.replace(day=1)


@dataclass(frozen=True)
class Usage:
    albums: int
    tracks: int
    bytes: int


async def usage(db: AsyncSession, user_id: int, period: str, now: dt.datetime) -> Usage:
    """What someone has added themselves (not asked for) this week or month."""
    row = (
        await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(MusicRequest.tracks), 0),
                func.coalesce(func.sum(MusicRequest.size_bytes), 0),
            ).where(
                MusicRequest.user_id == user_id,
                MusicRequest.direct.is_(True),
                MusicRequest.status.in_(ADDED),
                MusicRequest.created_at >= period_start(period, now),
            )
        )
    ).one()
    return Usage(albums=int(row[0] or 0), tracks=int(row[1] or 0), bytes=int(row[2] or 0))


def over(limits: Limits, used: Usage, kind: ReleaseKind | None, tracks: int | None) -> str | None:
    """Why adding this would go beyond the limits (None: it fits)."""
    per = f"this {limits.period}"
    if kind is not None and kind not in limits.kinds:
        return f"{KIND_NAMES[kind].capitalize()} need an admin's approval."
    if limits.albums is not None and used.albums + 1 > limits.albums:
        return f"You've added {used.albums} of {limits.albums} albums {per}."
    if limits.tracks is not None and used.tracks + (tracks or 0) > limits.tracks:
        return f"That's more than the {limits.tracks - used.tracks} tracks you have left {per}."
    if limits.gigabytes is not None and used.bytes >= limits.gigabytes * 1e9:
        return f"You've used your {limits.gigabytes:g} GB {per}."
    return None


class RequestError(Exception):
    """A request can't be made (said why)."""


@dataclass(frozen=True)
class Item:
    """What's asked for: an album (release group) or an artist, by MusicBrainz ID."""

    kind: Literal["album", "artist"]
    mbid: str
    title: str
    artist: str | None = None
    release_kind: ReleaseKind | None = None
    tracks: int | None = None


async def describe(found: lidarr.Lidarr | None, item: Item) -> Item:
    """What Lidarr's metadata says about an album (its name, kind and tracks), if it can."""
    if found is None or item.kind != "album":
        return item
    try:
        album = await found.client.album(item.mbid) or await found.client.lookup_album(item.mbid)
    except lidarr.LidarrError:
        return item
    if album is None:
        return item
    return Item(
        kind="album",
        mbid=item.mbid,
        title=str(album.get("title") or item.title),
        artist=str((album.get("artist") or {}).get("artistName") or item.artist or "") or None,
        release_kind=release_kind(album),
        tracks=track_count(album),
    )


async def add_to_lidarr(
    found: lidarr.Lidarr, item: Item, *, monitor: ArtistMonitor = "future"
) -> int:
    """Send an album (monitored, searched for) or an artist to Lidarr. Returns its id there."""
    client = found.client
    if item.kind == "album":
        album = await client.album(item.mbid)
        if album is None:
            looked_up = await client.lookup_album(item.mbid)
            if looked_up is None:
                raise lidarr.LidarrError("Lidarr's metadata doesn't know this album yet.")
            album = await client.add_album(looked_up, found.settings, search=True)
        else:
            if not album.get("monitored"):
                await client.monitor(int(album["id"]))
            await client.search(int(album["id"]))
        return int(album["id"])
    artist = await client.artist(item.mbid)
    if artist is None:
        results = await client.lookup_artists(f"lidarr:{item.mbid}")
        looked_up = next((a for a in results if a.get("foreignArtistId") == item.mbid), None)
        if looked_up is None:
            raise lidarr.LidarrError("Lidarr's metadata doesn't know this artist.")
        artist = await client.add_artist(
            looked_up, found.settings, monitor=monitor, search=monitor != "none"
        )
    return int(artist["id"])


async def already(db: AsyncSession, user_id: int, item: Item) -> MusicRequest | None:
    """Their open request (or add) for the same thing, if there is one."""
    found: MusicRequest | None = await db.scalar(
        select(MusicRequest)
        .where(
            MusicRequest.user_id == user_id,
            MusicRequest.kind == item.kind,
            MusicRequest.mbid == item.mbid,
            MusicRequest.status.in_(OPEN),
        )
        .order_by(MusicRequest.id.desc())
        .limit(1)
    )
    return found


async def ask(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    user: User,
    item: Item,
    note: str | None,
    now: dt.datetime,
) -> MusicRequest:
    """Add it (someone allowed to, within their limits, an album, with Lidarr there), or ask
    for it. Asking twice gives the same request back."""
    permission = await permission_for(db, user)
    if permission.permission == "none":
        raise RequestError("You can't request music here; ask an admin.")
    if existing := await already(db, user.id, item):
        return existing
    found = await lidarr.connected(db, settings, http)
    item = await describe(found, item)
    request = MusicRequest(
        user_id=user.id,
        kind=item.kind,
        mbid=item.mbid,
        title=item.title[:500],
        artist=(item.artist or "")[:500] or None,
        release_kind=item.release_kind,
        tracks=item.tracks,
        note=(note or "").strip()[:2000] or None,
        status="waiting",
        direct=False,
        created_at=now,
    )
    if found is not None and await why_request(db, user, item, now) is None:
        try:
            request.lidarr_id = await add_to_lidarr(found, item)
        except lidarr.LidarrError as exc:
            raise RequestError(str(exc)) from exc
        request.status, request.direct, request.decided_at = "approved", True, now
        db.add(request)
        await db.flush()
        return request
    db.add(request)
    await db.flush()
    await notify_admins(db, now)
    return request


async def why_request(db: AsyncSession, user: User, item: Item, now: dt.datetime) -> str | None:
    """Why it would be a request rather than added straight away (None: it'd be added)."""
    permission = await permission_for(db, user)
    if permission.permission != "add":
        return "An admin approves requests."
    if item.kind == "artist":
        return "Artists need an admin's approval."
    if user.is_admin:
        return None
    used = await usage(db, user.id, permission.limits.period, now)
    return over(permission.limits, used, item.release_kind, item.tracks)


async def notify_admins(db: AsyncSession, now: dt.datetime) -> None:
    """The admins' notification: how many requests are waiting (gone when none are)."""
    waiting = await db.scalar(
        select(func.count()).select_from(MusicRequest).where(MusicRequest.status == "waiting")
    )
    if not waiting:  # nothing to do: gone (as news is, when there's none)
        found = await db.scalar(select(Notification).where(Notification.key == WAITING_KEY))
        if found is not None:
            await db.delete(found)
        return
    await notifications.raise_problem(
        db,
        notifications.Problem(
            key=WAITING_KEY,
            user_id=None,
            level="info",
            title=f"{waiting} music {'request' if waiting == 1 else 'requests'} waiting",
            detail="Approve or decline them on Library → Explore → Requests.",
            link="/library/requests",
        ),
        now,
    )


async def tell_asker(db: AsyncSession, request: MusicRequest, now: dt.datetime) -> None:
    what = f"{request.artist} · {request.title}" if request.artist else request.title
    titles = {
        "approved": f"Request approved: {what}",
        "done": f"Request done: {what}",
        "declined": f"Request declined: {what}",
        "failed": f"Request couldn't be added: {what}",
        "downloaded": f"Downloaded: {what}",
    }
    if request.status not in titles:
        return
    await notifications.raise_problem(
        db,
        notifications.Problem(
            key=f"{DECIDED_KEY}{request.id}",
            user_id=request.user_id,
            level="info",
            title=titles[request.status],
            detail=request.reply,
            link="/library/requests",
        ),
        now,
    )


async def approve(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    admin: User,
    request: MusicRequest,
    monitor: ArtistMonitor,
    now: dt.datetime,
) -> MusicRequest:
    """Send it to Lidarr (or, without Lidarr, mark it done by hand)."""
    if request.status != "waiting":
        raise RequestError("That request has been decided already.")
    found = await lidarr.connected(db, settings, http)
    request.decided_at, request.decided_by = now, admin.id
    if found is None:
        request.status = "done"
    else:
        item = Item(kind=request.kind, mbid=request.mbid, title=request.title)  # type: ignore[arg-type]
        try:
            request.lidarr_id = await add_to_lidarr(found, item, monitor=monitor)
            request.status = "approved"
        except lidarr.LidarrError as exc:
            request.status, request.reply = "failed", str(exc)
    await tell_asker(db, request, now)
    await notify_admins(db, now)
    return request


async def decline(
    db: AsyncSession, admin: User, request: MusicRequest, reason: str | None, now: dt.datetime
) -> MusicRequest:
    if request.status != "waiting":
        raise RequestError("That request has been decided already.")
    request.status, request.reply = "declined", (reason or "").strip()[:2000] or None
    request.decided_at, request.decided_by = now, admin.id
    await tell_asker(db, request, now)
    await notify_admins(db, now)
    return request


async def check_downloads(
    db: AsyncSession, http: httpx.AsyncClient, settings: Settings, now: dt.datetime
) -> int:
    """Approved albums Lidarr has all the tracks of: downloaded, with their size (what the
    gigabyte limit counts), and the person who asked (or added it) is told. Returns how many."""
    waiting = list(
        await db.scalars(
            select(MusicRequest).where(
                MusicRequest.status == "approved",
                MusicRequest.kind == "album",
                MusicRequest.lidarr_id.is_not(None),
            )
        )
    )
    if not waiting:
        return 0
    found = await lidarr.connected(db, settings, http)
    if found is None:
        return 0
    done = 0
    for request in waiting:
        assert request.lidarr_id is not None
        try:
            album = await found.client.album_by_id(request.lidarr_id)
        except lidarr.LidarrError:
            return done  # Lidarr isn't answering: next time
        if album is None:  # removed from Lidarr: nothing more will come of it
            request.status, request.reply = "failed", "It was removed from Lidarr."
            await tell_asker(db, request, now)
            continue
        stats = album.get("statistics") or {}
        have, want = int(stats.get("trackFileCount") or 0), int(stats.get("totalTrackCount") or 0)
        if want and have >= want:
            request.status = "downloaded"
            request.size_bytes = int(stats.get("sizeOnDisk") or 0) or None
            request.tracks = request.tracks or want
            await tell_asker(db, request, now)
            done += 1
    await db.commit()
    return done
