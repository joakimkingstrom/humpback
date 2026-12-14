"""Servers working together (humpback.federation): what this server says of itself, what
paired servers may ask of it, and the admin's side (Settings → humpback.network).

Three routers. `well_known` is for anyone: the server's name and public key. `peers` is at
/federation, outside /api: no cookies, no CSRF header, every request signed by a paired
server (pairing itself is signed with the key the newcomer brings, and let in by the link's
token). `router` is the admin's, at /api/federation.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
from typing import Annotated, Any
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select

from humpback import notifications, own_library
from humpback.api.deps import AdminDep, CipherDep, DbDep, HttpDep, SettingsDep
from humpback.api.middleware import RateLimiter
from humpback.api.ratelimit import rate_limit
from humpback.api.schemas import (
    CensusIn,
    CensusOut,
    FederationOut,
    HelloOut,
    KeyChangeOut,
    MapOut,
    OpenAnalysisIn,
    OpenAnalysisOut,
    OpenBudgetIn,
    OpenNetworkIn,
    OpenNetworkOut,
    OpenPicturesOut,
    OpenSaidOut,
    OpenServerIn,
    OpenServerOut,
    OpenTextsOut,
    OpenWaitingOut,
    PairIn,
    PeerChange,
    PeerExchangeIn,
    PeerExchangeOut,
    PeerGrantIn,
    PeerGrantOut,
    PeerInviteIn,
    PeerInviteOut,
    PeerOut,
    PeerPeopleOut,
    ServerNameIn,
    SharedGigsOut,
    SharedWithOut,
)
from humpback.db.models import AgreedClaim, OpenServer, Peer, PeerGrant, PeerInvite
from humpback.federation import album_ratings as network_ratings
from humpback.federation import (
    buoy,
    census,
    friends,
    friends_analysis,
    friends_artwork,
    friends_dials,
    friends_figures,
    friends_gigs,
    friends_offer,
    friends_pictures,
    friends_texts,
    friends_words,
    gigs,
    keys,
    open_analysis,
    open_dials,
    open_network,
    open_pictures,
    pairing,
    popularity,
    proofs,
    records,
    said,
    serving,
    shared,
    signing,
    standing,
    texts,
    world_map,
)
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError
from humpback.federation.signing import BadSignature

log = logging.getLogger(__name__)
well_known = APIRouter(tags=["other servers"])
peers = APIRouter(prefix="/federation", tags=["other servers"], include_in_schema=False)
router = APIRouter(prefix="/api/federation", tags=["other servers"])

MAX_BODY = 64 * 1024


@well_known.get(pairing.WELL_KNOWN)
async def describe(db: DbDep, settings: SettingsDep, cipher: CipherDep) -> dict[str, Any]:
    """What this server says of itself to another: its name, where it is, and its public key
    (with the key before it, vouching for this one, when it's been changed). While it takes
    part in humpback.network, also the key it's known by there."""
    said = await pairing.described(db, settings, cipher)
    # (Reached through the buoy instead, it says nothing of it here: that would tie its
    # network key to this address and name.)
    if await open_network.is_on(db) and not (
        settings.buoy_url and await open_network.through_buoy(db)
    ):
        said["supports"] = [*said["supports"], open_network.OPEN]
        said["network"] = open_network.network_said(await keys.network(db, cipher))
    await db.commit()  # (the key is made the first time it's asked for)
    return said


# --- what paired servers ask ------------------------------------------------------------


async def _body(request: Request) -> bytes:
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Too much")
    return body


def _headers(request: Request) -> dict[str, str]:
    return {name.lower(): value for name, value in request.headers.items()}


def _refused(why: BadSignature) -> HTTPException:
    """One answer whatever was wrong: nothing is given away about which pairings there are."""
    log.info("A request signed as another server was refused: %s", why)
    return HTTPException(status.HTTP_401_UNAUTHORIZED, "Not a server this one is paired with")


class From:
    """Who a signed request is from: the paired server, and which of its people it's for."""

    def __init__(self, peer: Peer, person: str | None, body: bytes, me: OurKey) -> None:
        self.peer = peer
        self.person = person
        self.body = body
        self.me = me


# Requests that come many to a page or a seek (a picture, a link to play a track with) have
# an allowance of their own: this many times the pairing's requests an hour.
LIGHT = 20


async def _signed(request: Request, db: DbDep, cipher: CipherDep, *, light: bool) -> From:
    body = await _body(request)
    me = await keys.ours(db, cipher)
    try:
        peer, person = await pairing.heard(
            db,
            me,
            method=request.method,
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
    except BadSignature as exc:
        await db.rollback()
        raise _refused(exc) from exc
    limiter: RateLimiter = request.app.state.rate_limiter
    allowed = peer.requests_per_hour * (LIGHT if light else 1)
    bucket = "peer-light" if light else "peer"
    if allowed <= 0 or not limiter.hit(bucket, str(peer.id), limit=allowed, window=3600):
        await db.commit()
        # When to come back: once the oldest request counted is an hour old (an hour, when
        # nothing is answered at all). The asking server waits that long before it asks again.
        wait = limiter.again_in(bucket, str(peer.id), window=3600) if allowed > 0 else 3600
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "That's this hour's requests",
            headers={"Retry-After": str(max(1, math.ceil(wait)))},
        )
    await db.commit()
    return From(peer, person, body, me)


async def signed_by_a_peer(request: Request, db: DbDep, cipher: CipherDep) -> From:
    return await _signed(request, db, cipher, light=False)


async def signed_lightly(request: Request, db: DbDep, cipher: CipherDep) -> From:
    return await _signed(request, db, cipher, light=True)


FromDep = Annotated[From, Depends(signed_by_a_peer)]
LightDep = Annotated[From, Depends(signed_lightly)]


@peers.post("/pair", dependencies=[rate_limit("pair", 20, 300)])
async def pair(
    request: Request, db: DbDep, settings: SettingsDep, cipher: CipherDep
) -> dict[str, Any]:
    """Another server pairing with this one, with a link made here."""
    body = await _body(request)
    me = await keys.ours(db, cipher)
    try:
        signed = signing.read(
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
            me=me.id,
        )
        said = json.loads(body)
        if not isinstance(said, dict):
            raise ValueError
        peer = await pairing.accept(db, me, signed, said)
    except (BadSignature, ValueError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a pairing request") from exc
    except PairingError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    await db.commit()
    log.info("Paired with %s (%s), with a link made here", peer.name, peer.address)
    return {"name": await keys.name(db), "key_id": me.id}


@peers.post("/open/meet")
async def open_meet(
    request: Request, db: DbDep, settings: SettingsDep, cipher: CipherDep
) -> dict[str, Any]:
    """A server of the open network comparing notes with this one: signed with its own key,
    which it sends. Answered only while this server takes part."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        return await open_network.meet(
            db,
            settings,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc
    finally:
        await db.commit()  # (the answer counts against the day's budget)


@peers.get("/hello")
async def hello(who: FromDep, db: DbDep, settings: SettingsDep) -> dict[str, Any]:
    """Whether this server still knows the one asking, and what the person it asks for may
    do here."""
    may = await pairing.grants(db, who.peer.id, who.person) if who.person else []
    return {
        "name": await keys.name(db),
        "you": who.peer.name,
        "person": who.person,
        "may": [grant.what for grant in may],
    }


@peers.post("/key", status_code=status.HTTP_204_NO_CONTENT)
async def key_changed(who: FromDep, db: DbDep) -> None:
    """The paired server's key has changed: the new one, signed with the one known here
    (as this request is)."""
    try:
        said = json.loads(who.body)
        new, proof = signing.unb64(str(said["key"])), str(said["proof"])
    except (ValueError, KeyError, TypeError, BadSignature) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a key") from exc
    peer = await db.get(Peer, who.peer.id)
    if peer is None or not pairing.rekey(peer, new, proof):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The old key didn't sign that one")
    await db.commit()
    log.info("%s has a new key", peer.name)


@peers.delete("/pairing", status_code=status.HTTP_204_NO_CONTENT)
async def ended(who: FromDep, db: DbDep, settings: SettingsDep) -> None:
    """The paired server has ended the pairing: it's ended here too, and what it gave goes."""
    peer = await db.get(Peer, who.peer.id)
    if peer is not None:
        peer_id, name = peer.id, peer.name
        await friends.forget_all(db, settings.data_dir, peer.id)
        await db.delete(peer)
        await db.flush()
        await shared.settle(db)  # (what it shared with people here goes with it)
        await notifications.pairing_ended(db, peer_id, name, dt.datetime.now(dt.UTC))
        await db.commit()
        log.info("%s ended the pairing", name)
        from humpback.worker import enqueue_retake_metadata, enqueue_take_from_friends

        await enqueue_retake_metadata()
        await enqueue_take_from_friends()


@peers.get("/analysis/summary")
async def analysis_summary(
    who: FromDep,
    db: DbDep,
    settings: SettingsDep,
    known: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
) -> dict[str, Any]:
    """The recordings this server's own analyser has heard, as a summary a paired server
    looks in before asking, with the version and models of the analysis (humpback.
    federation.friends_analysis). Empty when this server doesn't give it its analysis."""
    return await friends_analysis.summary(db, settings.data_dir, who.peer, known)


@peers.post("/analysis/recordings")
async def analysis_recordings(who: FromDep, db: DbDep, settings: SettingsDep) -> dict[str, Any]:
    """A signed pack of this server's own analysis of the recordings asked for (those it
    has), with the numbers of the models the asker goes by."""
    try:
        return await friends_analysis.pack(db, who.me, settings.data_dir, who.peer, who.body)
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a list of recordings"
        ) from exc
    except friends_analysis.NotGiven as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not given") from exc


@peers.get("/said/summary")
async def said_summary(
    who: FromDep,
    db: DbDep,
    known: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
) -> dict[str, Any]:
    """The keys this server has its own word for (similar artists, styles and moods of
    artists and albums, and recordings' popularity), as a summary a paired server looks in
    before asking (humpback.federation.friends_words). Empty when it isn't given that one."""
    return await friends_words.summary(db, who.peer, known)


@peers.post("/said")
async def said_pack(who: FromDep, db: DbDep) -> dict[str, Any]:
    """A signed pack of this server's own word for the keys asked for (those it has)."""
    try:
        return await friends_words.pack(db, who.me, who.peer, who.body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a list of keys") from exc
    except friends_words.NotGiven as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not given") from exc


@peers.get("/pictures/summary")
async def pictures_summary(
    who: FromDep,
    db: DbDep,
    settings: SettingsDep,
    known: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
) -> dict[str, Any]:
    """The artists this server's people chose a header picture or logo from fanart.tv for,
    as a summary a paired server looks in before asking
    (humpback.federation.friends_pictures). Empty when it isn't given that one."""
    return await friends_pictures.summary(db, settings, who.peer, known)


@peers.post("/pictures")
async def pictures_pack(who: FromDep, db: DbDep, settings: SettingsDep) -> dict[str, Any]:
    """A signed pack of the pictures chosen here for the artists asked about (those it has)."""
    try:
        return await friends_pictures.pack(db, settings, who.me, who.peer, who.body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a list of keys") from exc
    except friends_pictures.NotGiven as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not given") from exc


@peers.get("/artwork/summary")
async def artwork_summary(
    who: FromDep,
    db: DbDep,
    known: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
) -> dict[str, Any]:
    """The albums this server has a cover for that it chose from a source, as a summary a
    paired server looks in before asking (humpback.federation.friends_artwork). Empty when
    it isn't given that one."""
    return await friends_artwork.summary(db, who.peer, known)


@peers.post("/artwork")
async def artwork_pack(who: FromDep, db: DbDep) -> dict[str, Any]:
    """A signed pack of the covers this server gives for the albums asked about: each one's
    SHA-1, size and source."""
    try:
        return await friends_artwork.pack(db, who.me, who.peer, who.body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a list of keys") from exc
    except friends_artwork.NotGiven as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not given") from exc


@peers.get("/artwork/picture/{picture_id}")
async def artwork_picture(
    picture_id: str, who: FromDep, db: DbDep, settings: SettingsDep
) -> Response:
    """One of the covers this server gives a paired server, by its id: at most 5 MB, and a
    number of them a day."""
    try:
        data = await friends_artwork.picture(db, settings.data_dir, who.peer, picture_id)
    except friends_artwork.NotGiven as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not given") from exc
    await db.commit()
    return Response(data, media_type="image/jpeg", headers={"cache-control": "private"})


@peers.get("/texts/summary")
async def texts_summary(
    who: FromDep,
    db: DbDep,
    known: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
) -> dict[str, Any]:
    """The texts this server fetched itself and the albums' ratings it looked up itself,
    as a summary a paired server looks in before asking (humpback.federation.
    friends_texts). Empty when it isn't given that one."""
    return await friends_texts.summary(db, who.peer, known)


@peers.post("/texts")
async def texts_pack(who: FromDep, db: DbDep) -> dict[str, Any]:
    """A signed pack of the texts and ratings asked for (those this server has of its own)."""
    try:
        return await friends_texts.pack(db, who.me, who.peer, who.body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a list of keys") from exc
    except friends_texts.NotGiven as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not given") from exc


@peers.get("/dials")
async def dials_pack(who: FromDep, db: DbDep) -> dict[str, Any]:
    """A signed pack of what this server's own listeners taught the dials, as directions in
    the analysis' numbers (humpback.federation.friends_dials)."""
    try:
        return await friends_dials.pack(db, who.me, who.peer)
    except friends_dials.NotGiven as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not given") from exc


@peers.get("/offer")
async def offer(who: FromDep, db: DbDep, settings: SettingsDep) -> dict[str, Any]:
    """How much of each kind this server gives the asking one, for its admin to decide what
    to take (humpback.federation.friends_offer)."""
    out = await friends_offer.mine(db, settings, who.me, who.peer)
    await db.commit()
    return out


@peers.get("/gigs")
async def gigs_record(who: FromDep, db: DbDep) -> dict[str, str]:
    """This server's record of the gigs its people share, signed as for the open network
    (humpback.federation.friends_gigs)."""
    try:
        record = await friends_gigs.give(db, who.me, who.peer)
    except friends_gigs.NotGiven as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not given") from exc
    await db.commit()
    return record


@peers.get("/figures")
async def figures_records(
    who: FromDep, db: DbDep, settings: SettingsDep
) -> dict[str, dict[str, str] | None]:
    """This server's records of itself, for the network's figures and its map, signed as
    for the open network (humpback.federation.friends_figures)."""
    try:
        given = await friends_figures.give(db, who.me, settings.data_dir, who.peer)
    except friends_figures.NotGiven as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not given") from exc
    await db.commit()
    return given


# --- the admin's side -------------------------------------------------------------------


async def _peer_out(db: DbDep, peer: Peer) -> PeerOut:
    out = PeerOut.model_validate(peer, from_attributes=True)
    if not pairing.waiting(peer):
        out.busy_until = None
    out.exchange = [
        PeerExchangeOut.model_validate(kind) for kind in await friends.overview(db, peer.id)
    ]
    return out


def _invite_out(row: PeerInvite, link: str | None = None) -> PeerInviteOut:
    return PeerInviteOut(
        id=row.id, note=row.note, created_at=row.created_at, expires_at=row.expires_at, link=link
    )


def _failed(exc: PairingError) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


async def _peer(db: DbDep, peer_id: int) -> Peer:
    peer = await db.get(Peer, peer_id)
    if peer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such pairing")
    return peer


@router.get("", response_model=FederationOut)
async def overview(
    db: DbDep, settings: SettingsDep, cipher: CipherDep, _: AdminDep
) -> FederationOut:
    """This server among others: its name and key, the servers it's paired with, and the
    links waiting to be used."""
    key = await keys.ours(db, cipher)
    waiting = await pairing.invites(db)
    known = list(await db.scalars(select(Peer).order_by(Peer.name, Peer.id)))
    out = FederationOut(
        name=await keys.name(db),
        address=settings.app_url,
        key_id=key.id,
        reachable=settings.app_url.startswith("https://"),
        peers=[await _peer_out(db, peer) for peer in known],
        invites=[_invite_out(row) for row in waiting],
        shared_with=await serving.people(db),
        most_people=serving.MOST_PEOPLE,
        has_library=await serving.described(db, await own_library.find(db)) is not None,
    )
    await db.commit()
    return out


@peers.post("/open/records")
async def open_records(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking what signed records this one holds (its own, and
    those it passes on), or for some of them: signed with its own key, which it sends.
    Answered only while this server takes part (humpback.federation.records)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await records.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a request for records") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


@peers.post("/open/packs")
async def open_packs(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for packs a proof or a doubt this one told of
    names: signed with its own key, which it sends. Only packs kept as evidence or as part
    of a proof are given (humpback.federation.proofs)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await proofs.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a request for packs") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


@peers.post("/open/claims")
async def open_claims(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of what this one fetched from the
    source itself: signed with its own key, which it sends. Answered with a signed pack,
    only while this server takes part (humpback.federation.standing)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await standing.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a bucket") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


@peers.post("/open/analysis")
async def open_analysis_give(
    request: Request, db: DbDep, cipher: CipherDep, settings: SettingsDep
) -> dict[str, Any]:
    """A server of the open network asking which recordings of a bucket this one has
    analysed, or for the analysis of some: signed with its own key, which it sends. Answered
    only while this server takes part and gives its analysis
    (humpback.federation.open_analysis)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await open_analysis.give(
            db,
            me,
            settings.data_dir,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except open_analysis.NotGiven as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No analysis is given here") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a request for analysis") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


@peers.post("/open/pictures")
async def open_pictures_give(
    request: Request, db: DbDep, cipher: CipherDep, settings: SettingsDep
) -> dict[str, Any]:
    """A server of the open network asking for a bucket of which of fanart.tv's pictures
    this server's people chose for artists: signed with its own key, which it sends
    (humpback.federation.open_pictures)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await open_pictures.give(
            db,
            settings,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except open_pictures.NotGiven as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing is given here") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a bucket") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


@peers.post("/open/said")
async def open_said_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of what this one says about its
    artists and albums (similar artists, styles, moods): signed with its own key, which it
    sends (humpback.federation.said)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await said.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except said.NotGiven as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing is said here") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a bucket") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


@peers.post("/open/popularity")
async def open_popularity_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of how popular this one's tracks
    are, by recording: signed with its own key, which it sends
    (humpback.federation.popularity)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await popularity.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except said.NotGiven as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing is said here") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a bucket") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


@peers.post("/open/ratings")
async def open_ratings_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of how sources rate albums, as
    this one looked them up: signed with its own key, which it sends
    (humpback.federation.album_ratings)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await network_ratings.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except texts.NotGiven as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing is given here") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a bucket") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


@peers.post("/open/dials")
async def open_dials_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking what this one's listeners taught the dials:
    signed with its own key, which it sends (humpback.federation.open_dials)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await open_dials.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except open_analysis.NotGiven as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing is given here") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


@peers.post("/open/texts")
async def open_texts_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of the texts this one lists, or
    for texts by key: signed with its own key, which it sends (humpback.federation.texts)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await _body(request)
    me = await keys.network(db, cipher)
    try:
        out = await texts.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=_headers(request),
        )
        await db.commit()  # (what was given, against the day's budget)
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except texts.NotGiven as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No texts are given here") from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a bucket or texts") from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc


async def _open_out(db: DbDep, settings: SettingsDep) -> OpenNetworkOut:
    rows = await db.scalars(
        select(OpenServer)
        .where(OpenServer.neighbour.is_(True) | OpenServer.stopped_at.is_not(None))
        .order_by(OpenServer.name)
    )
    levels = dict(
        (
            await db.execute(select(AgreedClaim.level, func.count()).group_by(AgreedClaim.level))
        ).all()
    )
    mb, asks = await open_network.budget(db)
    through = await open_network.through_buoy(db)
    network_id = await keys.network_id(db)
    return OpenNetworkOut(
        agreed=sum(levels.values()),
        established=levels.get(standing.ESTABLISHED, 0),
        on=await open_network.is_on(db),
        can=open_network.can(settings, through),
        through_buoy=through,
        buoy=urlsplit(settings.buoy_url).netloc if settings.buoy_url else None,
        buoy_address=buoy.address(settings.buoy_url, network_id)
        if settings.buoy_url and network_id and through
        else None,
        trial=settings.open_network_trial,
        container=await open_network.container_running(db),
        waiting=OpenWaitingOut(**await open_network.waiting(db)),
        mb_a_day=mb,
        used_mb=round(await open_network.used_today(db) / 1_000_000, 1),
        requests_a_day=asks,
        used_requests=await open_network.requests_today(db),
        known=await db.scalar(select(func.count()).select_from(OpenServer)) or 0,
        servers=[
            OpenServerOut(
                key_id=row.key_id,
                name=row.name,
                address=row.address,
                neighbour=row.neighbour,
                last_reached_at=row.last_reached_at,
                silent=row.silent,
                checked=row.checked,
                mismatches=row.mismatches,
                near=row.near,
                standing=standing.has_standing(row),
                status=standing.status(row),
                stopped_at=row.stopped_at,
                blocked_at=row.blocked_at,
                problem=row.problem,
                sees_us=row.sees_us if row.sees_us in (*open_network.SEEN_AS, "stopped") else None,
                sees_us_at=row.sees_us_at,
            )
            for row in rows
        ],
    )


@router.get("/open", response_model=OpenNetworkOut)
async def open_overview(db: DbDep, settings: SettingsDep, _: AdminDep) -> OpenNetworkOut:
    """Whether this server takes part in the open network, and its neighbours there."""
    return await _open_out(db, settings)


@router.put("/open", response_model=OpenNetworkOut)
async def open_change(
    body: OpenNetworkIn, db: DbDep, settings: SettingsDep, cipher: CipherDep, _: AdminDep
) -> OpenNetworkOut:
    """Take part in the open network, or stop; and how other servers reach this one: through
    the buoy, by its network key alone, or at its address (which taking part then makes
    known to servers nobody here has paired with). Stopping keeps the servers learnt of,
    for when it's turned on again. A half left out stays as it is."""
    through = (
        body.through_buoy if body.through_buoy is not None else await open_network.through_buoy(db)
    )
    on = body.on if body.on is not None else await open_network.is_on(db)
    if on and not open_network.can(settings, through):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Taking part through the buoy needs BUOY_URL."
            if through
            else "Taking part at this server's address needs an https address (APP_URL).",
        )
    if body.through_buoy is not None:
        await open_network.set_through_buoy(db, body.through_buoy)
    if body.on is not None:
        await open_network.set_on(db, body.on)
    if on:
        await keys.network(db, cipher)  # (the key it takes part with, made now)
    await db.commit()
    return await _open_out(db, settings)


@router.get("/said", response_model=OpenSaidOut)
async def open_said_overview(db: DbDep, _: AdminDep) -> OpenSaidOut:
    """Similar artists, styles and moods over the open network: whether this server says
    what it has and takes what others say, and how much was filled from what's agreed."""
    return OpenSaidOut(**await said.overview(db))


@router.put("/said", response_model=OpenSaidOut)
async def open_said_change(body: OpenAnalysisIn, db: DbDep, _: AdminDep) -> OpenSaidOut:
    """Say what this server has to the open network's servers, or not; take what they
    say, or not. Turning taking off keeps what was filled already."""
    await said.set_switches(db, body.give, body.take)
    await db.commit()
    return OpenSaidOut(**await said.overview(db))


@router.get("/pictures", response_model=OpenPicturesOut)
async def open_pictures_overview(db: DbDep, settings: SettingsDep, _: AdminDep) -> OpenPicturesOut:
    """Artists' pictures over the open network: whether this server gives what its people
    chose and counts what others' chose, and how many."""
    return OpenPicturesOut(**await open_pictures.overview(db, settings))


@router.put("/pictures", response_model=OpenPicturesOut)
async def open_pictures_change(
    body: OpenAnalysisIn, db: DbDep, settings: SettingsDep, _: AdminDep
) -> OpenPicturesOut:
    """Give what this server's people chose to the open network's servers, or not; count
    what theirs chose, or not (counted again within the hour)."""
    await open_pictures.set_switches(db, body.give, body.take)
    await db.commit()
    return OpenPicturesOut(**await open_pictures.overview(db, settings))


@router.get("/texts", response_model=OpenTextsOut)
async def open_texts_overview(db: DbDep, _: AdminDep) -> OpenTextsOut:
    """What's written about artists and albums over the open network: whether this server
    gives and takes texts, and how many."""
    return OpenTextsOut(**await texts.overview(db), ratings=await network_ratings.filled(db))


@router.put("/texts", response_model=OpenTextsOut)
async def open_texts_change(body: OpenAnalysisIn, db: DbDep, _: AdminDep) -> OpenTextsOut:
    """Give the texts this server fetched itself to the open network's servers, or not;
    take theirs, or not. Turning taking off keeps what was taken already."""
    await texts.set_switches(db, body.give, body.take)
    await db.commit()
    return OpenTextsOut(**await texts.overview(db), ratings=await network_ratings.filled(db))


@router.get("/analysis", response_model=OpenAnalysisOut)
async def open_analysis_overview(db: DbDep, settings: SettingsDep, _: AdminDep) -> OpenAnalysisOut:
    """The sound analysis over the open network: whether this server gives and takes it,
    what it has been given, and which ways of analysing are on offer."""
    return OpenAnalysisOut(
        **await open_analysis.overview(db, settings.data_dir), **await open_dials.overview(db)
    )


@router.put("/analysis", response_model=OpenAnalysisOut)
async def open_analysis_change(
    body: OpenAnalysisIn, db: DbDep, settings: SettingsDep, _: AdminDep
) -> OpenAnalysisOut:
    """Give this server's analysis to the open network's servers, or not; take theirs, or
    not. Turning taking off keeps what was given already."""
    await open_analysis.set_switches(db, body.give, body.take)
    await db.commit()
    return OpenAnalysisOut(
        **await open_analysis.overview(db, settings.data_dir), **await open_dials.overview(db)
    )


async def _records_key(db: DbDep, cipher: CipherDep) -> OurKey:
    """The key the admin's own records are shown as made with: the network key while this
    server takes part in humpback.network (the records it gives there), else its own."""
    if await open_network.is_on(db):
        return await keys.network(db, cipher)
    return await keys.ours(db, cipher)


@router.get("/census", response_model=CensusOut)
async def census_overview(db: DbDep, cipher: CipherDep, _: AdminDep) -> CensusOut:
    """The network's figures as this server can add them up: from its own record and the
    records of servers it has met."""
    me = await _records_key(db, cipher)
    out = CensusOut(**await census.overview(db, me))
    await db.commit()
    return out


@router.put("/census", response_model=CensusOut)
async def census_change(body: CensusIn, db: DbDep, cipher: CipherDep, _: AdminDep) -> CensusOut:
    """Be counted in the network's figures, or not: whether this server gives its record
    (counts and sketches, never what its library holds) to servers it meets."""
    await census.set_on(db, body.on)
    me = await _records_key(db, cipher)
    out = CensusOut(**await census.overview(db, me))
    await db.commit()
    return out


@router.get("/gigs", response_model=SharedGigsOut)
async def shared_gigs(db: DbDep, cipher: CipherDep, _: AdminDep) -> SharedGigsOut:
    """Gigs between servers: how many this server gives out for its people, and how many
    it holds from servers with standing here."""
    me = await _records_key(db, cipher)
    out = SharedGigsOut(**await gigs.overview(db, me))
    await db.commit()
    return out


@router.put("/gigs", response_model=SharedGigsOut)
async def shared_gigs_change(
    body: CensusIn, db: DbDep, cipher: CipherDep, _: AdminDep
) -> SharedGigsOut:
    """Give out the gigs people here chose to share, or none: the admin's switch over
    everybody's own choices."""
    await gigs.set_on(db, body.on)
    await gigs.changed(db)  # (off: a record with no gigs takes the last one's place)
    me = await _records_key(db, cipher)
    out = SharedGigsOut(**await gigs.overview(db, me))
    await db.commit()
    return out


@router.get("/map", response_model=MapOut)
async def map_overview(db: DbDep, settings: SettingsDep, cipher: CipherDep, _: AdminDep) -> MapOut:
    """The network's map as this server sees it: which kinds of music the servers with
    standing here have well more of than this library. Worked out here; nothing of it is
    sent anywhere."""
    me = await _records_key(db, cipher)
    out = MapOut(**await world_map.overview(db, me, settings.data_dir))
    await db.commit()
    return out


@router.put("/map", response_model=MapOut)
async def map_change(
    body: CensusIn, db: DbDep, settings: SettingsDep, cipher: CipherDep, _: AdminDep
) -> MapOut:
    """Give this library's shape to servers it meets, or not: what share of its albums
    falls in each part of the map, never which albums."""
    await world_map.set_on(db, body.on)
    me = await _records_key(db, cipher)
    out = MapOut(**await world_map.overview(db, me, settings.data_dir))
    await db.commit()
    return out


@router.put("/open/budget", response_model=OpenNetworkOut)
async def open_budget(
    body: OpenBudgetIn, db: DbDep, settings: SettingsDep, _: AdminDep
) -> OpenNetworkOut:
    """The day's budget for everything this server does with the open network: megabytes,
    given and taken together, and requests, asked and answered together. Past either, it
    asks nobody and tells others to try later, until the next day (UTC). 0: none. A half
    left out stays as it is."""
    await open_network.set_budget(db, body.mb_a_day, body.requests_a_day)
    await db.commit()
    return await _open_out(db, settings)


@router.post("/open/servers/{key_id}/block", response_model=OpenNetworkOut)
async def open_block(key_id: str, db: DbDep, settings: SettingsDep, _: AdminDep) -> OpenNetworkOut:
    """Block a server this one knows of: nothing more is asked of it or answered to it, and
    what it gave is taken out. It can be unblocked."""
    row = await db.get(OpenServer, key_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such server")
    await open_network.block(db, row)
    await db.commit()
    return await _open_out(db, settings)


@router.delete("/open/servers/{key_id}/block", response_model=OpenNetworkOut)
async def open_unblock(
    key_id: str, db: DbDep, settings: SettingsDep, _: AdminDep
) -> OpenNetworkOut:
    """Unblock a server (one stopped for its answers before it was blocked stays stopped)."""
    row = await db.get(OpenServer, key_id)
    if row is None or row.blocked_at is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such server blocked")
    open_network.unblock(row)
    await db.commit()
    return await _open_out(db, settings)


@router.post("/open/blocked", response_model=OpenNetworkOut)
async def open_block_address(
    body: OpenServerIn, db: DbDep, settings: SettingsDep, cipher: CipherDep, _: AdminDep
) -> OpenNetworkOut:
    """Block the server at an address, met or not: its key is what's blocked. A buoy
    address names the key, so it's blocked at once; at an https address the key is looked
    up at the echo container's next round (the web app reaches no server of the network)."""
    me = await keys.network(db, cipher)
    try:
        if buoy.is_buoy(body.address.strip()):
            await open_network.block_address(db, None, me, body.address)
        else:
            await open_network.wait_for(db, body.address, block=True)
    except PairingError as exc:
        await db.rollback()
        raise _failed(exc) from exc
    await db.commit()
    return await _open_out(db, settings)


@router.delete("/open/servers", response_model=OpenNetworkOut)
async def open_forget(db: DbDep, settings: SettingsDep, _: AdminDep) -> OpenNetworkOut:
    """Forget every server of the open network this one learnt of. Only while it's off:
    a server taking part can't do without its neighbours."""
    if await open_network.is_on(db):
        raise HTTPException(status.HTTP_409_CONFLICT, "Turn humpback.network off first.")
    await open_network.forget(db)
    await db.commit()
    return await _open_out(db, settings)


@router.post("/open/servers", response_model=OpenNetworkOut)
async def open_add(
    body: OpenServerIn, db: DbDep, settings: SettingsDep, _: AdminDep
) -> OpenNetworkOut:
    """A way in: the address of a server that takes part."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_409_CONFLICT, "Turn humpback.network on first.")
    try:
        # (Only the echo container reaches the network: looked up at its next round.)
        await open_network.wait_for(db, body.address)
    except PairingError as exc:
        await db.rollback()
        raise _failed(exc) from exc
    await db.commit()
    return await _open_out(db, settings)


@router.put("/name", status_code=status.HTTP_204_NO_CONTENT)
async def rename(body: ServerNameIn, db: DbDep, _: AdminDep) -> None:
    """What other servers call this one (they see it when they pair)."""
    await keys.rename(db, body.name)
    await db.commit()


@router.post("/invites", response_model=PeerInviteOut, status_code=status.HTTP_201_CREATED)
async def make_invite(
    body: PeerInviteIn, db: DbDep, settings: SettingsDep, cipher: CipherDep, admin: AdminDep
) -> PeerInviteOut:
    """A link for another server's admin to pair with this one: once, within a week. It's in
    the answer, and nowhere after."""
    row, link = await pairing.invite(db, settings, cipher, admin.id, body.note)
    await db.commit()
    await db.refresh(row)
    return _invite_out(row, link)


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_invite(invite_id: int, db: DbDep, _: AdminDep) -> None:
    row = await db.get(PeerInvite, invite_id)
    if row is not None:
        await db.delete(row)
        await db.commit()


@router.post("/pairings", response_model=PeerOut, status_code=status.HTTP_201_CREATED)
async def pair_with(
    body: PairIn, db: DbDep, http: HttpDep, settings: SettingsDep, cipher: CipherDep, _: AdminDep
) -> PeerOut:
    """Pair with the server a link came from."""
    try:
        peer = await pairing.redeem(db, http, settings, cipher, body.link)
    except PairingError as exc:
        await db.rollback()
        raise _failed(exc) from exc
    await db.commit()
    await db.refresh(peer)
    return await _peer_out(db, peer)


@router.patch("/pairings/{peer_id}", response_model=PeerOut)
async def change_pairing(peer_id: int, body: PeerChange, db: DbDep, _: AdminDep) -> PeerOut:
    """How many requests an hour the paired server is answered, how much music each of its
    people may be sent in a day, and whether it may see the names of this server's people."""
    peer = await _peer(db, peer_id)
    if body.requests_per_hour is not None:
        peer.requests_per_hour = body.requests_per_hour
    if body.stream_mb_per_day is not None:
        peer.stream_mb_per_day = body.stream_mb_per_day
    if body.shows_people is not None:
        peer.shows_people = body.shows_people
    await db.commit()
    await db.refresh(peer)
    return await _peer_out(db, peer)


@router.put("/pairings/{peer_id}/exchange", response_model=PeerOut)
async def change_exchanges(
    peer_id: int, body: PeerExchangeIn, db: DbDep, settings: SettingsDep, _: AdminDep
) -> PeerOut:
    """Take every kind from a paired server or none, and give it every kind or none, at
    once (as each kind's own switches do). Who has an account here has a switch of its own."""
    peer = await _peer(db, peer_id)
    for kind in friends.KINDS:
        await friends.set_switches(
            db, settings.data_dir, peer_id, kind, take=body.take, give=body.give
        )
    await db.commit()
    await db.refresh(peer)
    return await _peer_out(db, peer)


@router.put("/pairings/{peer_id}/exchange/{kind}", response_model=PeerOut)
async def change_exchange(
    peer_id: int, kind: str, body: PeerExchangeIn, db: DbDep, settings: SettingsDep, _: AdminDep
) -> PeerOut:
    """Take a kind (the sound analysis; similar artists, styles, moods and popularity) from
    a paired server, or not: turned off, what it gave is taken out; turned on again after it
    was stopped, a fresh start. And give it to that server, or not."""
    if kind not in friends.KINDS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing of that kind is given")
    peer = await _peer(db, peer_id)
    await friends.set_switches(db, settings.data_dir, peer_id, kind, take=body.take, give=body.give)
    await db.commit()
    if body.take is not None:
        # (Taken now, or what's left filled in where it was taken out.)
        from humpback.worker import enqueue_take_from_friends

        await enqueue_take_from_friends()
    return await _peer_out(db, peer)


@router.delete("/pairings/{peer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def end_pairing(
    peer_id: int, db: DbDep, http: HttpDep, cipher: CipherDep, settings: SettingsDep, _: AdminDep
) -> None:
    """End a pairing: from now on nothing that server signs is believed here, and what it
    gave goes. It's told, if it can be reached."""
    peer = await _peer(db, peer_id)
    await friends.forget_all(db, settings.data_dir, peer_id)
    await pairing.forget(db, http, await keys.ours(db, cipher), peer)
    await db.flush()
    await shared.settle(db)  # (what it shared with people here goes with it)
    shared.forget_links(peer_id)
    await db.commit()
    # (So does the metadata it gave: the library is gone through again without it.)
    from humpback.worker import enqueue_retake_metadata, enqueue_take_from_friends

    await enqueue_retake_metadata()
    await enqueue_take_from_friends()


@router.post("/pairings/{peer_id}/hello", response_model=HelloOut)
async def say_hello(
    peer_id: int, db: DbDep, http: HttpDep, cipher: CipherDep, _: AdminDep
) -> HelloOut:
    """Ask the paired server whether it still knows this one (a signed request it answers
    only to a server it's paired with). If its key has changed since, that's caught up on
    first."""
    peer = await _peer(db, peer_id)
    me = await keys.ours(db, cipher)
    try:
        if not await pairing.catch_up(db, http, peer):
            return HelloOut(
                ok=False,
                detail=f"{peer.name} has a key this server can't follow from the one it knew. "
                "End the pairing and pair again.",
            )
        said = await pairing.greet(http, me, peer)
    except PairingError as exc:
        await db.commit()
        return HelloOut(ok=False, detail=str(exc))
    await friends_offer.ask(db, http, me, peer)  # (what it has on offer, while at it)
    await db.commit()
    theirs, ours = said.get("name") or peer.name, said.get("you")
    return HelloOut(ok=True, detail=f"{theirs} knows this server as {ours}.")


@router.post("/key", response_model=KeyChangeOut)
async def change_key(db: DbDep, http: HttpDep, cipher: CipherDep, _: AdminDep) -> KeyChangeOut:
    """A new key for this server. Every paired server is told, signed with the old one; one
    that can't be reached now follows the change when it next checks (the new key is
    published with the old one's signature)."""
    old, new = await keys.change(db, cipher)
    await db.commit()
    told: list[str] = []
    missed: list[str] = []
    for peer in list(await db.scalars(select(Peer).order_by(Peer.name))):
        (told if await pairing.announce(http, old, new, peer) else missed).append(peer.name)
    return KeyChangeOut(key_id=new.id, told=told, missed=missed)


def _grant_out(grant: PeerGrant) -> PeerGrantOut:
    return PeerGrantOut(
        id=grant.id,
        person=grant.person,
        what=grant.what,
        created_at=grant.created_at,
        bytes_today=serving.sent_today(grant),
        bytes_sent=grant.bytes_sent,
        tracks_sent=grant.tracks_sent,
        last_used_at=grant.last_used_at,
    )


async def _tell(db: DbDep, http: HttpDep, cipher: CipherDep, peer: Peer) -> None:
    """Let the paired server know who the library is shared with has changed, so its people
    see it at once. If it can't be reached, it finds out when it next asks."""
    try:
        await pairing.ask(
            http, await keys.ours(db, cipher), peer, "POST", "/federation/shares/changed"
        )
    except httpx.HTTPError:
        log.info("%s wasn't reached to be told who the library is shared with", peer.name)


@router.get("/grants", response_model=list[SharedWithOut])
async def everyone_shared_with(db: DbDep, _: AdminDep) -> list[SharedWithOut]:
    """Everyone at every paired server this server's library is shared with, by server name
    and then by their name there."""
    rows = await db.execute(
        select(PeerGrant, Peer.name)
        .join(Peer, Peer.id == PeerGrant.peer_id)
        .order_by(func.lower(Peer.name), func.lower(PeerGrant.person), PeerGrant.what)
    )
    return [
        SharedWithOut(**_grant_out(grant).model_dump(), peer_id=grant.peer_id, server=name)
        for grant, name in rows.tuples()
    ]


@router.get("/pairings/{peer_id}/grants", response_model=list[PeerGrantOut])
async def list_grants(peer_id: int, db: DbDep, _: AdminDep) -> list[PeerGrantOut]:
    """Which of that server's people this server's library is shared with, and what each
    has been sent."""
    await _peer(db, peer_id)
    return [_grant_out(grant) for grant in await pairing.grants(db, peer_id)]


@router.post(
    "/pairings/{peer_id}/grants", response_model=PeerGrantOut, status_code=status.HTTP_201_CREATED
)
async def grant(
    peer_id: int, body: PeerGrantIn, db: DbDep, http: HttpDep, cipher: CipherDep, admin: AdminDep
) -> PeerGrantOut:
    """Share this server's library with one of that server's people, by their name there.
    With at most ten people in all."""
    peer = await _peer(db, peer_id)
    person = body.person.strip()
    known = await shared.known_person(http, await keys.ours(db, cipher), peer, person)
    if known is False:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"No one at {peer.name} signs in as {person}."
        )
    try:
        row = await serving.share(db, peer_id, person, admin.id)
    except serving.TooMany as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await db.commit()
    await db.refresh(row)
    out = _grant_out(row)
    await _tell(db, http, cipher, peer)
    return out


@router.get("/pairings/{peer_id}/people", response_model=PeerPeopleOut)
async def their_people(
    peer_id: int, db: DbDep, http: HttpDep, cipher: CipherDep, _: AdminDep
) -> PeerPeopleOut:
    """The names that server's people sign in with there, to share this library with them by
    picking: when it shows them to this server (else `listed` is false)."""
    peer = await _peer(db, peer_id)
    names = await shared.their_people(http, await keys.ours(db, cipher), peer)
    await db.commit()
    return PeerPeopleOut(listed=names is not None, people=names or [])


@router.delete("/pairings/{peer_id}/grants/{grant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def take_back(
    peer_id: int, grant_id: int, db: DbDep, http: HttpDep, cipher: CipherDep, _: AdminDep
) -> Response:
    """Stop sharing with that person: at once, links they already have included."""
    row = await db.get(PeerGrant, grant_id)
    if row is not None and row.peer_id == peer_id:
        peer = await _peer(db, peer_id)
        await db.delete(row)
        await db.commit()
        await _tell(db, http, cipher, peer)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
