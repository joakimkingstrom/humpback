"""Libraries shared between paired servers (humpback.federation.serving and .shared).

`serve` is what a paired server asks of this one, at /federation, every request signed:
who the library is shared with, the catalogue, pictures, and a link for one of its people
to play a track with. /federation/play/<token> is that link: opened by the person's own
app, straight from here, so it's let in by the token alone. `router` is each person's own
side, at /api/shared-libraries: what's shared with them, to accept or leave.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library
from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, StreamHttpDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.federation import FromDep, LightDep
from humpback.api.schemas import SharedLibrariesOut, SharedLibraryOut
from humpback.db import get_sessionmaker, release
from humpback.db.models import Peer, PeerGrant, PeerLibrary, PeerShare, Track, User
from humpback.federation import analysis, keys, pairing, serving, shared, totals
from humpback.federation.pairing import PairingError
from humpback.library_client import FULL, LibraryClient
from humpback.player import transcode
from humpback.security.crypto import TokenCipher
from humpback.tags.pictures import cover_path

log = logging.getLogger(__name__)
serve = APIRouter(prefix="/federation", tags=["other servers"], include_in_schema=False)
router = APIRouter(prefix="/api/shared-libraries", tags=["other servers"])


# --- what a paired server asks ----------------------------------------------------------


@serve.get("/shares")
async def shares(who: FromDep, db: DbDep) -> dict[str, Any]:
    """Which of the asking server's people this library is shared with, and the library."""
    return {
        "library": await serving.described(db, await own_library.find(db)),
        "people": [
            grant.person
            for grant in await db.scalars(
                select(PeerGrant).where(
                    PeerGrant.peer_id == who.peer.id, PeerGrant.what == serving.WHAT
                )
            )
        ],
    }


@serve.get("/people")
async def people(who: FromDep, db: DbDep) -> dict[str, Any]:
    """The names this server's people sign in with, for the asking server's admin to share
    its library with them by picking: only when an admin here lets that server see them."""
    if not who.peer.shows_people:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This server doesn't show who's here")
    names = await db.scalars(
        select(User.username).order_by(func.lower(User.username)).limit(shared.MOST_PEOPLE)
    )
    return {"people": list(names)}


@serve.get("/people/known")
async def person_known(
    who: FromDep, db: DbDep, name: Annotated[str, Query(min_length=1, max_length=255)]
) -> dict[str, bool]:
    """Whether someone here signs in with this name (case aside, as a share is matched), so
    the asking server's admin can't share with a name nobody has."""
    found = await db.scalar(
        select(User.id).where(func.lower(User.username) == name.strip().lower()).limit(1)
    )
    return {"known": found is not None}


async def _granted(db: AsyncSession, who: Any) -> PeerGrant:
    grant = await serving.granted(db, who.peer.id, who.person) if who.person else None
    if grant is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The library isn't shared with them")
    return grant


@serve.get("/catalogue")
async def catalogue(
    who: FromDep,
    db: DbDep,
    kind: Literal["artist", "album", "track"],
    after: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """A page of the library's artists, albums or tracks, for one of the asking server's
    people it's shared with."""
    await _granted(db, who)
    own = await own_library.find(db)
    return {"items": await serving.page(db, own, kind, after) if own else []}


@serve.get("/analysis")
async def analysed(
    who: FromDep,
    db: DbDep,
    settings: SettingsDep,
    after: Annotated[int, Query(ge=0)] = 0,
    keys: Annotated[str | None, Query(max_length=4000, pattern=r"^\d+(,\d+)*$")] = None,
) -> dict[str, Any]:
    """The library's tracks' sound analysis, for one of the asking server's people it's
    shared with: which tracks are analysed (their audio ids, from `after` on), or, with
    `keys`, those tracks' measurements and the numbers they're compared by."""
    await _granted(db, who)
    own = await own_library.find(db)
    if own is None:
        return {"version": 0, "items": []}
    if keys is not None:
        wanted = [int(key) for key in keys.split(",")]
        items: list[Any] = await analysis.full(db, settings.data_dir, own, wanted)
    else:
        items = await analysis.listed(db, own, after)
    return {"version": await analysis.version(db, own), "items": items}


@serve.get("/picture/{sha1}")
async def picture(sha1: str, who: LightDep, db: DbDep, settings: SettingsDep) -> Response:
    """A cover or an artist's picture of the library's, for a server it's shared with."""
    shared_with = await db.scalar(
        select(PeerGrant.id).where(PeerGrant.peer_id == who.peer.id, PeerGrant.what == serving.WHAT)
    )
    file = cover_path(settings.data_dir, sha1, FULL) if shared_with else None
    if file is None or not file.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such picture")
    return Response(await asyncio.to_thread(file.read_bytes), media_type="image/jpeg")


async def _track(db: AsyncSession, key: int) -> tuple[int, Track]:
    """One of the music folder's tracks (never one another server shares with this one)."""
    own = await own_library.find(db)
    track = (
        await db.scalar(
            select(Track).where(
                Track.library_id == own.id,
                Track.section_key == own_library.SECTION,
                Track.item_key == key,
                Track.part_key.is_not(None),
            )
        )
        if own
        else None
    )
    if own is None or track is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such track")
    return own.id, track


def _used_up(peer: Peer) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"That's today's music from {peer.name}: more tomorrow",
    )


@serve.post("/stream")
async def stream_link(who: LightDep, db: DbDep, settings: SettingsDep) -> dict[str, Any]:
    """A link for one of the asking server's people to play a track with: straight from
    here, for the next hour."""
    grant = await _granted(db, who)
    try:
        said = json.loads(who.body)
        key, target = int(said["track"]), said.get("target")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a track") from exc
    if target is not None and target not in transcode.TARGETS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not something a track is converted to")
    await _track(db, key)
    if serving.over_allowance(grant, who.peer):
        raise _used_up(who.peer)
    return {
        "token": serving.link_token(settings, grant.id, key, target),
        "expires_in": serving.LINK_SECONDS,
    }


@serve.get("/play/{token}", response_class=StreamingResponse)
async def play(
    token: str, request: Request, db: DbDep, settings: SettingsDep, http: StreamHttpDep
) -> StreamingResponse:
    """A track, for the person a link was made for: as it is or converted, in ranges. The
    grant is looked up each time, so taking it away stops the link too."""
    # Imported here: the player's routes import this module (for `redirect`).
    from humpback.api.routes.player import stream_converted, stream_file

    read = serving.read_token(settings, token)
    grant = await db.get(PeerGrant, read[0]) if read else None
    peer = await db.get(Peer, grant.peer_id) if grant else None
    if read is None or grant is None or peer is None or grant.what != serving.WHAT:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This link no longer plays")
    _, key, target = read
    library_id, track = await _track(db, key)
    if serving.over_allowance(grant, peer):
        raise _used_up(peer)
    byte_range = request.headers.get("range")
    grant_id = grant.id
    if not serving.begin(grant_id, key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many tracks at once")
    try:
        await db.execute(serving.sent(grant_id, 0, started=byte_range in (None, "", "bytes=0-")))
        await db.commit()
        await release(db)  # (converting can take a while)
        client = LibraryClient(settings, http, library_id, 0)
        if target is not None:
            resp = await stream_converted(settings, client, track, target, byte_range)  # type: ignore[arg-type]
        else:
            resp = await stream_file(client, track, byte_range, None)
    except BaseException:
        serving.end(grant_id, key)
        raise
    resp.body_iterator = _counted(grant_id, key, resp.body_iterator)
    resp.headers.update(
        {
            # Played by the listener's own server's page, which is another site to this one.
            "Access-Control-Allow-Origin": "*",
            "Cross-Origin-Resource-Policy": "cross-origin",
            "X-Robots-Tag": "noindex, nofollow",
            "Content-Disposition": "inline",
        }
    )
    return resp


SAVE_EVERY = 1_000_000  # bytes sent between two writes of a person's total


async def _counted(grant_id: int, track: int, body: Any) -> AsyncIterator[bytes]:
    """`body`, with what it sends counted towards the person's day, a megabyte at a time and
    when it ends; and the track no longer one being sent, then."""
    unsaved = 0

    async def save() -> None:
        nonlocal unsaved
        size, unsaved = unsaved, 0
        if size:
            async with get_sessionmaker()() as db:
                await db.execute(serving.sent(grant_id, size))
                await db.commit()

    try:
        async with aclosing(body):
            async for chunk in body:
                unsaved += len(chunk)
                if unsaved >= SAVE_EVERY:
                    await save()
                yield chunk
    finally:
        serving.end(grant_id, track)
        await asyncio.shield(save())


@serve.post("/shares/changed", status_code=status.HTTP_204_NO_CONTENT)
async def shares_changed(who: FromDep, db: DbDep, http: HttpDep) -> None:
    """The paired server says who its library is shared with has changed: ask it, so an
    offer shows (or what was taken back goes) at once."""
    peer = await db.get(Peer, who.peer.id)
    if peer is None:
        return
    shared.forget_links(peer.id)
    try:
        await shared.offers(db, http, who.me, peer)
    except PairingError as exc:
        await db.rollback()
        log.info("%s's shares: %s", peer.name, exc)
        return
    await db.commit()


# --- playing a friend's track ---------------------------------------------------------------


async def redirect(
    db: AsyncSession,
    http: httpx.AsyncClient,
    cipher: TokenCipher,
    user: User,
    track: Track,
    target: str | None,
) -> RedirectResponse:
    """Where a track with no file here is played from: the paired server that shares it
    with this person, with a link asked for on their behalf. Their app goes straight there."""
    found = await shared.source(db, user.id, track.library_id, track.item_key)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This track has no file")
    peer, item = found
    me = await keys.ours(db, cipher)
    await db.commit()
    try:
        address, new = await shared.link(http, me, peer, user.username, item.remote_key, target)
    except PairingError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    if new:
        await totals.add(db, totals.PLAYED, 1)
        await db.commit()
    return RedirectResponse(
        address,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        headers={"Cache-Control": "private, no-store"},
    )


# --- each person's own side -----------------------------------------------------------------


async def _listed(db: AsyncSession, user: User) -> SharedLibrariesOut:
    rows = await db.execute(
        select(PeerShare, Peer, PeerLibrary)
        .join(Peer, Peer.id == PeerShare.peer_id)
        .outerjoin(PeerLibrary, PeerLibrary.peer_id == Peer.id)
        .where(PeerShare.user_id == user.id)
        .order_by(Peer.name, PeerShare.id)
    )
    return SharedLibrariesOut(
        most=shared.MOST_LIBRARIES,
        libraries=[
            SharedLibraryOut(
                id=share.id,
                peer_id=peer.id,
                server=peer.name,
                name=library.name if library else peer.name,
                accepted=share.accepted_at is not None,
                offered_at=share.offered_at,
                artists=library.artists if library else 0,
                albums=library.albums if library else 0,
                tracks=library.tracks if library else 0,
                doubles=library.doubles if library else 0,
                synced_at=library.synced_at if library else None,
                problem=library.problem if library else None,
                analysed=library.analysed if library else 0,
                analysis_note=library.analysis_note if library else None,
                slow=share.accepted_at is not None and pairing.slow(peer),
            )
            for share, peer, library in rows
        ],
    )


@router.get("", response_model=SharedLibrariesOut)
async def shared_with_me(db: DbDep, user: UserDep) -> SharedLibrariesOut:
    """The libraries paired servers share with the person: those offered and those taken."""
    return await _listed(db, user)


async def _share(db: AsyncSession, user: User, share_id: int) -> PeerShare:
    share = await db.get(PeerShare, share_id)
    if share is None or share.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such shared library")
    return share


@router.post("/{share_id}/accept", response_model=SharedLibrariesOut)
async def accept(share_id: int, db: DbDep, user: UserDep) -> SharedLibrariesOut:
    """Take a library that's been offered: its music joins the person's own once its
    catalogue has been fetched (a job in the background; at once if it's here already)."""
    share = await _share(db, user, share_id)
    # (A server with no music folder yet has a library all the same, for this to be part of.)
    await own_library.connect(db, await own_library.bare(db), user)
    try:
        await shared.accept(db, share)
    except shared.TooMany as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await db.commit()
    from humpback.worker import enqueue_shared_library

    await enqueue_shared_library(share.peer_id)
    return await _listed(db, user)


@router.delete("/{share_id}", response_model=SharedLibrariesOut)
async def leave(share_id: int, db: DbDep, user: UserDep) -> SharedLibrariesOut:
    """Stop having a shared library: its music leaves the person's library. It stays
    offered, to take again."""
    share = await _share(db, user, share_id)
    await shared.leave(db, share)
    await db.commit()
    return await _listed(db, user)


@router.post(
    "/refresh",
    response_model=SharedLibrariesOut,
    dependencies=[rate_limit("shared-refresh", 6, 60)],
)
async def refresh(db: DbDep, user: UserDep, http: HttpDep, cipher: CipherDep) -> SharedLibrariesOut:
    """Ask every paired server again what it shares with people here (it's asked every
    hour anyway), and fetch what has changed in the libraries this person has."""
    me = await keys.ours(db, cipher)
    for peer in list(await db.scalars(select(Peer).order_by(Peer.id))):
        try:
            await shared.offers(db, http, me, peer)
            await db.commit()
        except PairingError as exc:
            await db.rollback()
            log.info("%s's shares: %s", peer.name, exc)
    from humpback.worker import enqueue_shared_library

    for peer_id in await db.scalars(
        select(PeerShare.peer_id).where(
            PeerShare.user_id == user.id, PeerShare.accepted_at.is_not(None)
        )
    ):
        await enqueue_shared_library(peer_id)
    return await _listed(db, user)
