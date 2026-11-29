"""Music requests: asking for albums and artists (or adding them, within limits), the admins'
queue, a search to find what to ask for, and what each person may do."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from plekstender import lidarr, musicbrainz
from plekstender import music_requests as mr
from plekstender.api.deps import AdminDep, DbDep, HttpDep, SettingsDep, UserDep
from plekstender.api.ratelimit import rate_limit
from plekstender.db.models import MusicRequest, User

router = APIRouter(prefix="/api/requests", tags=["requests"])
admin_router = APIRouter(prefix="/api/admin/music-permissions", tags=["admin"])

MBID = r"^[0-9a-f-]{36}$"
SHOWN = 300  # requests listed


class RequestIn(BaseModel):
    kind: Literal["album", "artist"]
    mbid: Annotated[str, Field(pattern=MBID)]
    title: Annotated[str, Field(min_length=1, max_length=500)]
    artist: Annotated[str | None, Field(max_length=500)] = None
    release_kind: mr.ReleaseKind | None = None
    note: Annotated[str | None, Field(max_length=2000)] = None


class RequestOut(BaseModel):
    id: int
    kind: Literal["album", "artist"]
    mbid: str
    title: str
    artist: str | None
    release_kind: str | None
    tracks: int | None
    note: str | None
    status: mr.Status
    reply: str | None
    direct: bool = Field(description="Added by them, within their limits (not asked for).")
    size_bytes: int | None
    created_at: dt.datetime
    decided_at: dt.datetime | None
    user: str | None = Field(default=None, description="Who asked (admins' lists).")
    decided_by: str | None = None


class UsageOut(BaseModel):
    period: Literal["week", "month"]
    albums: int
    tracks: int
    gigabytes: float


class MyRequestsOut(BaseModel):
    permission: mr.MusicPermission
    usage: UsageOut
    lidarr: bool = Field(description="Lidarr is connected (else requests are done by hand).")
    admin: bool
    requests: list[RequestOut]


class ApproveIn(BaseModel):
    monitor: mr.ArtistMonitor = Field(
        default="future", description="An artist: which of their albums Lidarr gets."
    )


class DeclineIn(BaseModel):
    reason: Annotated[str | None, Field(max_length=2000)] = None


class SearchResultOut(BaseModel):
    kind: Literal["album", "artist"]
    mbid: str
    title: str
    artist: str | None
    year: int | None
    release_kind: str | None
    detail: str | None = Field(description="An artist's disambiguation, or type.")


def _out(request: MusicRequest, names: dict[int, str] | None = None) -> RequestOut:
    names = names or {}
    return RequestOut(
        id=request.id,
        kind=request.kind,
        mbid=request.mbid,
        title=request.title,
        artist=request.artist,
        release_kind=request.release_kind,
        tracks=request.tracks,
        note=request.note,
        status=request.status,
        reply=request.reply,
        direct=request.direct,
        size_bytes=request.size_bytes,
        created_at=request.created_at,
        decided_at=request.decided_at,
        user=names.get(request.user_id),
        decided_by=names.get(request.decided_by) if request.decided_by else None,
    )


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


@router.get("/me", response_model=MyRequestsOut)
async def my_requests(db: DbDep, user: UserDep, settings: SettingsDep) -> MyRequestsOut:
    """What you may do, what you've added this week or month, and your requests."""
    permission = await mr.permission_for(db, user)
    period = permission.limits.period
    used = await mr.usage(db, user.id, period, _now())
    rows = await db.scalars(
        select(MusicRequest)
        .where(MusicRequest.user_id == user.id)
        .order_by(MusicRequest.created_at.desc())
        .limit(SHOWN)
    )
    return MyRequestsOut(
        permission=permission,
        usage=UsageOut(
            period=period,
            albums=used.albums,
            tracks=used.tracks,
            gigabytes=round(used.bytes / 1e9, 2),
        ),
        lidarr=await lidarr.load(db, settings) is not None,
        admin=user.is_admin,
        requests=[_out(r) for r in rows],
    )


@router.post(
    "",
    response_model=RequestOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("music-request", limit=30, window=60)],
)
async def ask(
    body: RequestIn, db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep
) -> RequestOut:
    """Ask for an album or artist; added straight away for someone who may add it."""
    item = mr.Item(
        kind=body.kind,
        mbid=body.mbid,
        title=body.title.strip(),
        artist=(body.artist or "").strip() or None,
        release_kind=body.release_kind,
    )
    try:
        request = await mr.ask(db, http, settings, user, item, body.note, _now())
    except mr.RequestError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    await db.commit()
    return _out(request)


@router.delete("/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel(request_id: int, db: DbDep, user: UserDep) -> Response:
    """Take back a request still waiting."""
    request = await db.get(MusicRequest, request_id)
    if request is None or request.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such request")
    if request.status != "waiting":
        raise HTTPException(status.HTTP_409_CONFLICT, "It's been decided already.")
    await db.delete(request)
    await mr.notify_admins(db, _now())
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/search",
    response_model=list[SearchResultOut],
    dependencies=[rate_limit("music-request-search", limit=30, window=60)],
)
async def search(
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    q: Annotated[str, Query(min_length=2, max_length=200)],
) -> list[SearchResultOut]:
    """Albums and artists to ask for: Lidarr's metadata search, or MusicBrainz without it."""
    if (await mr.permission_for(db, user)).permission == "none":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can't request music here.")
    found = await lidarr.connected(db, settings, http)
    try:
        if found is not None:
            return await _lidarr_search(found, q.strip())
        return await _musicbrainz_search(http, q.strip())
    except (lidarr.LidarrError, musicbrainz.MusicBrainzError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


def _year(date: Any) -> int | None:
    text = str(date or "")[:4]
    return int(text) if text.isdigit() else None


async def _lidarr_search(found: lidarr.Lidarr, q: str) -> list[SearchResultOut]:
    artists = await found.client.lookup_artists(q)
    albums = await found.client.lookup_albums(q)
    out = [
        SearchResultOut(
            kind="artist",
            mbid=str(a["foreignArtistId"]),
            title=str(a.get("artistName") or ""),
            artist=None,
            year=None,
            release_kind=None,
            detail=a.get("disambiguation") or a.get("artistType") or None,
        )
        for a in artists[:4]
        if a.get("foreignArtistId")
    ]
    out += [
        SearchResultOut(
            kind="album",
            mbid=str(a["foreignAlbumId"]),
            title=str(a.get("title") or ""),
            artist=str((a.get("artist") or {}).get("artistName") or "") or None,
            year=_year(a.get("releaseDate")),
            release_kind=mr.release_kind(a),
            detail=None,
        )
        for a in albums[:12]
        if a.get("foreignAlbumId")
    ]
    return out


def _mb_kind(group: dict[str, Any]) -> mr.ReleaseKind:
    return mr.release_kind(
        {"albumType": group.get("primary-type"), "secondaryTypes": group.get("secondary-types")}
    )


async def _musicbrainz_search(http: Any, q: str) -> list[SearchResultOut]:
    artists = await musicbrainz.search_artists(http, q, limit=4)
    groups = await musicbrainz.search_release_groups(http, q)
    out = [
        SearchResultOut(
            kind="artist",
            mbid=str(a["id"]),
            title=str(a.get("name") or ""),
            artist=None,
            year=None,
            release_kind=None,
            detail=a.get("disambiguation") or a.get("type") or None,
        )
        for a in artists
        if int(a.get("score") or 0) >= 80 and a.get("id")
    ]
    out += [
        SearchResultOut(
            kind="album",
            mbid=str(g["id"]),
            title=str(g.get("title") or ""),
            artist=musicbrainz.credit(g.get("artist-credit")) or None,
            year=_year(g.get("first-release-date")),
            release_kind=_mb_kind(g),
            detail=None,
        )
        for g in groups
        if g.get("id")
    ]
    return out


# --- admins ---------------------------------------------------------------------------------


async def _names(db: DbDep, requests: list[MusicRequest]) -> dict[int, str]:
    ids = {r.user_id for r in requests} | {r.decided_by for r in requests if r.decided_by}
    if not ids:
        return {}
    return {u.id: u.username for u in await db.scalars(select(User).where(User.id.in_(ids)))}


@router.get("", response_model=list[RequestOut])
async def all_requests(
    db: DbDep, _: AdminDep, which: Literal["waiting", "decided"] = "waiting"
) -> list[RequestOut]:
    """Admins: the requests waiting (oldest first), or those decided and added (newest first)."""
    query = select(MusicRequest)
    if which == "waiting":
        query = query.where(MusicRequest.status == "waiting").order_by(MusicRequest.created_at)
    else:
        query = query.where(MusicRequest.status != "waiting").order_by(
            MusicRequest.created_at.desc()
        )
    rows = list(await db.scalars(query.limit(SHOWN)))
    names = await _names(db, rows)
    return [_out(r, names) for r in rows]


async def _waiting(db: DbDep, request_id: int) -> MusicRequest:
    request = await db.get(MusicRequest, request_id)
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such request")
    return request


@router.post("/{request_id}/approve", response_model=RequestOut)
async def approve(
    request_id: int,
    body: ApproveIn,
    db: DbDep,
    admin: AdminDep,
    settings: SettingsDep,
    http: HttpDep,
) -> RequestOut:
    """Send it to Lidarr (an artist: with the albums chosen), or mark it done without Lidarr."""
    request = await _waiting(db, request_id)
    try:
        await mr.approve(db, http, settings, admin, request, body.monitor, _now())
    except mr.RequestError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await db.commit()
    return _out(request, await _names(db, [request]))


@router.post("/{request_id}/decline", response_model=RequestOut)
async def decline(request_id: int, body: DeclineIn, db: DbDep, admin: AdminDep) -> RequestOut:
    request = await _waiting(db, request_id)
    try:
        await mr.decline(db, admin, request, body.reason, _now())
    except mr.RequestError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await db.commit()
    return _out(request, await _names(db, [request]))


class PersonPermissionOut(BaseModel):
    id: int
    username: str
    thumb_url: str | None
    is_admin: bool
    own: mr.MusicPermission | None = Field(description="Their own; None: the default.")


class MusicPermissionsOut(BaseModel):
    default: mr.MusicPermission
    people: list[PersonPermissionOut]


class OwnPermissionIn(BaseModel):
    own: mr.MusicPermission | None


@admin_router.get("", response_model=MusicPermissionsOut)
async def permissions(db: DbDep, _: AdminDep) -> MusicPermissionsOut:
    """What people may do with music requests: the default, and each person's own."""
    people = await db.scalars(select(User).order_by(User.username))
    return MusicPermissionsOut(
        default=await mr.default_permission(db),
        people=[
            PersonPermissionOut(
                id=u.id,
                username=u.username,
                thumb_url=u.thumb_url,
                is_admin=u.is_admin,
                own=mr.own_permission(u),
            )
            for u in people
        ],
    )


@admin_router.put("/default", response_model=MusicPermissionsOut)
async def set_default(body: mr.MusicPermission, db: DbDep, admin: AdminDep) -> MusicPermissionsOut:
    await mr.set_default_permission(db, body)
    await db.commit()
    return await permissions(db, admin)


@admin_router.put("/people/{user_id}", response_model=MusicPermissionsOut)
async def set_own(
    user_id: int, body: OwnPermissionIn, db: DbDep, admin: AdminDep
) -> MusicPermissionsOut:
    person = await db.get(User, user_id)
    if person is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such person")
    person.music_permission = body.own.model_dump() if body.own else None
    await db.commit()
    return await permissions(db, admin)
