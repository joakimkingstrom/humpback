"""humpback.network's routes: what servers of the network ask this one, each signed with
its own key and answered as this server's network key, only while it takes part. The web
app serves them, and so does the echo (humpback.echo_app: these routes alone), for what
comes through the buoy."""

from __future__ import annotations

import logging
import math
from collections.abc import Awaitable, Callable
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
from humpback.federation.keys import OurKey
from humpback.federation.signing import BadSignature

log = logging.getLogger(__name__)

router = APIRouter(prefix="/federation/open", tags=["other servers"], include_in_schema=False)

MAX_BODY = 64 * 1024

# What answers a request: given this server's network key and the request as it came
# (method, path, query, body, headers).
Give = Callable[..., Awaitable[dict[str, Any]]]

# "Nothing of that kind is given here", as each kind says it.
NOT_GIVEN = (said.NotGiven, texts.NotGiven, open_pictures.NotGiven, open_analysis.NotGiven)


async def body_of(request: Request) -> bytes:
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Too much")
    return body


def headers_of(request: Request) -> dict[str, str]:
    return {name.lower(): value for name, value in request.headers.items()}


async def _answer(
    request: Request,
    db: DbDep,
    cipher: CipherDep,
    give: Give,
    *,
    wrong: str = "Not a bucket",
    nothing: str = "Nothing is given here",
    count_refusals: bool = False,
) -> dict[str, Any]:
    """One request of the open network, the same way for every kind: answered only while
    this server takes part, by `give`, and what was given counted against the day's budget.
    `wrong`: what's said of a request that isn't one; `nothing`: of a kind this server
    doesn't give; `count_refusals`: a refusal counts against the budget too."""
    if not await open_network.is_on(db):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This server isn't in humpback.network")
    body = await body_of(request)
    me = await keys.network(db, cipher)
    answered = False
    try:
        out = await give(
            me,
            method="POST",
            path=request.url.path,
            query=request.url.query,
            body=body,
            headers=headers_of(request),
        )
        answered = True
        return out
    except BadSignature as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed as it should be") from exc
    except standing.Stopped as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not answered") from exc
    except NOT_GIVEN as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, nothing) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, wrong) from exc
    except open_network.Busy as exc:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Busy this round",
            headers={"Retry-After": str(max(1, math.ceil(exc.again_in)))},
        ) from exc
    finally:
        if answered or count_refusals:
            await db.commit()


@router.post("/meet")
async def open_meet(
    request: Request, db: DbDep, settings: SettingsDep, cipher: CipherDep
) -> dict[str, Any]:
    """A server of the open network comparing notes with this one."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await open_network.meet(db, settings, me, **asked)

    return await _answer(request, db, cipher, give, wrong="Not a meeting", count_refusals=True)


@router.post("/records")
async def open_records(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """What signed records this server holds (its own, and those it passes on), or some of
    them (humpback.federation.records)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await records.give(db, me, **asked)

    return await _answer(request, db, cipher, give, wrong="Not a request for records")


@router.post("/packs")
async def open_packs(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """Packs a proof or a doubt this server told of names: only those kept as evidence or
    as part of a proof (humpback.federation.proofs)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await proofs.give(db, me, **asked)

    return await _answer(request, db, cipher, give, wrong="Not a request for packs")


@router.post("/claims")
async def open_claims(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A bucket of what this server fetched from the source itself, as a signed pack
    (humpback.federation.standing)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await standing.give(db, me, **asked)

    return await _answer(request, db, cipher, give)


@router.post("/analysis")
async def open_analysis_give(
    request: Request, db: DbDep, cipher: CipherDep, settings: SettingsDep
) -> dict[str, Any]:
    """Which recordings of a bucket this server has analysed, or the analysis of some, while
    it gives its analysis (humpback.federation.open_analysis)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await open_analysis.give(db, me, settings.data_dir, **asked)

    return await _answer(
        request,
        db,
        cipher,
        give,
        wrong="Not a request for analysis",
        nothing="No analysis is given here",
    )


@router.post("/pictures")
async def open_pictures_give(
    request: Request, db: DbDep, cipher: CipherDep, settings: SettingsDep
) -> dict[str, Any]:
    """A bucket of which of fanart.tv's pictures this server's people chose for artists
    (humpback.federation.open_pictures)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await open_pictures.give(db, settings, me, **asked)

    return await _answer(request, db, cipher, give)


@router.post("/said")
async def open_said_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A bucket of what this server says about its artists and albums (similar artists,
    styles, moods) (humpback.federation.said)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await said.give(db, me, **asked)

    return await _answer(request, db, cipher, give, nothing="Nothing is said here")


@router.post("/popularity")
async def open_popularity_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A bucket of how popular this server's tracks are, by recording
    (humpback.federation.popularity)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await popularity.give(db, me, **asked)

    return await _answer(request, db, cipher, give, nothing="Nothing is said here")


@router.post("/ratings")
async def open_ratings_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A bucket of how sources rate albums, as this server looked them up
    (humpback.federation.album_ratings)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await network_ratings.give(db, me, **asked)

    return await _answer(request, db, cipher, give)


@router.post("/dials")
async def open_dials_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """What this server's listeners taught the dials (humpback.federation.open_dials)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await open_dials.give(db, me, **asked)

    return await _answer(request, db, cipher, give, wrong="Not a request for dials")


@router.post("/texts")
async def open_texts_give(request: Request, db: DbDep, cipher: CipherDep) -> dict[str, Any]:
    """A bucket of the texts this server lists, or texts by key (humpback.federation.texts)."""

    async def give(me: OurKey, **asked: Any) -> dict[str, Any]:
        return await texts.give(db, me, **asked)

    return await _answer(
        request, db, cipher, give, wrong="Not a bucket or texts", nothing="No texts are given here"
    )
