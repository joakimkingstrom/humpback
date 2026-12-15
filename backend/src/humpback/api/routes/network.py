"""humpback.network's routes: what servers of the network ask this one, each signed with
its own key and answered as this server's network key, only while it takes part. The web
app serves them, and so does the echo (humpback.echo_app: these routes alone), for what
comes through the buoy."""

from __future__ import annotations

import logging
import math
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status

from humpback.api.deps import CipherDep, DbDep, SettingsDep
from humpback.federation import album_ratings as network_ratings
from humpback.federation import (
    keys,
    open_analysis,
    open_dials,
    open_network,
    open_pictures,
    popularity,
    proofs,
    records,
    said,
    standing,
    texts,
)
from humpback.federation.signing import BadSignature

log = logging.getLogger(__name__)

router = APIRouter(prefix="/federation/open", tags=["other servers"], include_in_schema=False)

MAX_BODY = 64 * 1024


async def body_of(request: Request) -> bytes:
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Too much")
    return body


def headers_of(request: Request) -> dict[str, str]:
    return {name.lower(): value for name, value in request.headers.items()}


@router.post("/meet")
async def open_meet(
    request: Request, db: DbDep, settings: SettingsDep, cipher: CipherDep
) -> dict[str, Any]:
    """A server of the open network comparing notes with this one: signed with its own key,
    which it sends. Answered only while this server takes part."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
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
            headers=headers_of(request),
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


@router.post("/records")
async def open_records(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking what signed records this one holds (its own, and
    those it passes on), or for some of them: signed with its own key, which it sends.
    Answered only while this server takes part (humpback.federation.records)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
    me = await keys.network(db, cipher)
    try:
        out = await records.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=headers_of(request),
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


@router.post("/packs")
async def open_packs(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for packs a proof or a doubt this one told of
    names: signed with its own key, which it sends. Only packs kept as evidence or as part
    of a proof are given (humpback.federation.proofs)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
    me = await keys.network(db, cipher)
    try:
        out = await proofs.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=headers_of(request),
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


@router.post("/claims")
async def open_claims(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of what this one fetched from the
    source itself: signed with its own key, which it sends. Answered with a signed pack,
    only while this server takes part (humpback.federation.standing)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
    me = await keys.network(db, cipher)
    try:
        out = await standing.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=headers_of(request),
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


@router.post("/analysis")
async def open_analysis_give(
    request: Request, db: DbDep, cipher: CipherDep, settings: SettingsDep
) -> dict[str, Any]:
    """A server of the open network asking which recordings of a bucket this one has
    analysed, or for the analysis of some: signed with its own key, which it sends. Answered
    only while this server takes part and gives its analysis
    (humpback.federation.open_analysis)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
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
            headers=headers_of(request),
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


@router.post("/pictures")
async def open_pictures_give(
    request: Request, db: DbDep, cipher: CipherDep, settings: SettingsDep
) -> dict[str, Any]:
    """A server of the open network asking for a bucket of which of fanart.tv's pictures
    this server's people chose for artists: signed with its own key, which it sends
    (humpback.federation.open_pictures)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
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
            headers=headers_of(request),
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


@router.post("/said")
async def open_said_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of what this one says about its
    artists and albums (similar artists, styles, moods): signed with its own key, which it
    sends (humpback.federation.said)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
    me = await keys.network(db, cipher)
    try:
        out = await said.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=headers_of(request),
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


@router.post("/popularity")
async def open_popularity_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of how popular this one's tracks
    are, by recording: signed with its own key, which it sends
    (humpback.federation.popularity)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
    me = await keys.network(db, cipher)
    try:
        out = await popularity.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=headers_of(request),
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


@router.post("/ratings")
async def open_ratings_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of how sources rate albums, as
    this one looked them up: signed with its own key, which it sends
    (humpback.federation.album_ratings)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
    me = await keys.network(db, cipher)
    try:
        out = await network_ratings.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=headers_of(request),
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


@router.post("/dials")
async def open_dials_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking what this one's listeners taught the dials:
    signed with its own key, which it sends (humpback.federation.open_dials)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
    me = await keys.network(db, cipher)
    try:
        out = await open_dials.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=headers_of(request),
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


@router.post("/texts")
async def open_texts_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A server of the open network asking for a bucket of the texts this one lists, or
    for texts by key: signed with its own key, which it sends (humpback.federation.texts)."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
    me = await keys.network(db, cipher)
    try:
        out = await texts.give(
            db,
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=headers_of(request),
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
