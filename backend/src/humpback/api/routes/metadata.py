"""Metadata: what a paired server asks of this one, and the owner's side of what's taken in
(humpback.claims, humpback.take_in and humpback.federation.metadata).

`serve`, at /federation, every request signed: this server's summary of what it holds, and
packs of its claims. `router`, at /api/metadata, for an admin: the rules field by field, the
suggestions to review, and whether each paired server's metadata is taken.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import case, func, select, update

from humpback import claims, own_library, take_in
from humpback.api.deps import AdminDep, DbDep
from humpback.api.routes.federation import FromDep
from humpback.api.schemas import (
    MetadataDecideIn,
    MetadataMismatchesOut,
    MetadataMismatchOut,
    MetadataOut,
    MetadataPassedIn,
    MetadataRulesIn,
    MetadataServerDecideIn,
    MetadataServerIn,
    MetadataServerOut,
    MetadataSuggestionGroupOut,
    MetadataSuggestionOut,
    MetadataSuggestionsOut,
)
from humpback.db.instance import get_instance_value
from humpback.db.models import (
    Album,
    Artist,
    Claim,
    MetadataSuggestion,
    Peer,
    PeerMetadata,
    Track,
)
from humpback.federation import metadata

serve = APIRouter(prefix="/federation", tags=["other servers"], include_in_schema=False)
router = APIRouter(prefix="/api/metadata", tags=["metadata"])


# --- what a paired server asks ----------------------------------------------------------


@serve.get("/claims/summary")
async def summary(
    who: FromDep,
    db: DbDep,
    known: Annotated[str | None, Query(pattern=r"^[0-9a-f]{64}$")] = None,
    held: Annotated[int, Query(ge=0, le=metadata.MOST_DAYS)] = 0,
) -> dict[str, Any]:
    """What this server holds, as a summary a paired server looks in before asking. `held`:
    it also wants what this server has had from other servers for that many days."""
    return await metadata.summary(db, known, who.me.id, who.peer, held)


class _Keys(BaseModel):
    keys: list[str] = Field(max_length=metadata.PAGE)
    held: int = Field(default=0, ge=0, le=metadata.MOST_DAYS)


@serve.post("/claims")
async def pack(who: FromDep, db: DbDep) -> dict[str, Any]:
    """A signed pack of this server's own claims for the keys asked for (those it has). With
    `held`, also the packs of other servers it has had for that many days, as they signed
    them, for the keys it has no answer of its own to."""
    try:
        asked = _Keys.model_validate_json(who.body)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Not a list of keys") from exc
    out = await metadata.pack(db, who.me, asked.keys, who.peer, asked.held)
    await db.commit()  # (how many answers were given, counted)
    return out


# --- the admin's side -------------------------------------------------------------------


async def _server_out(db: DbDep, peer: Peer, row: PeerMetadata | None) -> MetadataServerOut:
    return MetadataServerOut(
        peer_id=peer.id,
        name=peer.name,
        take=bool(row and row.take),
        taken=row.taken if row else 0,
        passed=await db.scalar(
            select(func.count())
            .select_from(Claim)
            .where(Claim.peer_id == peer.id, Claim.maker.is_not(None))
        )
        or 0,
        taken_at=row.taken_at if row else None,
        checked=row.checked if row else 0,
        mismatches=row.mismatches if row else 0,
        stopped_at=row.stopped_at if row else None,
        kept_at=row.kept_at if row else None,
        problem=row.problem if row else None,
        answers=await metadata.counts(db, peer.id),
    )


async def _overview(db: DbDep) -> MetadataOut:
    rules = await claims.rules(db)
    applied = await get_instance_value(db, take_in.APPLIED_KEY) or {}
    at = applied.get("at")
    servers = (
        await db.execute(
            select(Peer, PeerMetadata)
            .outerjoin(PeerMetadata, PeerMetadata.peer_id == Peer.id)
            .order_by(Peer.name, Peer.id)
        )
    ).all()
    opened = await db.execute(
        select(MetadataSuggestion.field, func.count())
        .where(MetadataSuggestion.state == take_in.OPEN)
        .group_by(MetadataSuggestion.field)
    )
    return MetadataOut(
        has_library=await own_library.find(db) is not None,
        start=rules.start,
        own=rules.own,
        friends=rules.friends,
        network=rules.network,
        choices={
            source: {name: list(claims.allowed(source, name)) for name in claims.FIELDS}
            for source in claims.SOURCES
        },
        applied={str(k): int(v) for k, v in (applied.get("counts") or {}).items()},
        applied_at=dt.datetime.fromisoformat(at) if isinstance(at, str) else None,
        open={name: count for name, count in opened},
        held=await db.scalar(
            select(func.count())
            .select_from(Claim)
            .where(Claim.peer_id.is_(None), Claim.key.like("release/%"))
        )
        or 0,
        given=await db.scalar(
            select(func.count()).select_from(Claim).where(Claim.peer_id.is_not(None))
        )
        or 0,
        waiting=len(await claims.to_look_up(db, limit=100_000)),
        passed_days=await metadata.passed_days(db),
        servers=[await _server_out(db, peer, row) for peer, row in servers],
    )


@router.get("", response_model=MetadataOut)
async def overview(db: DbDep, _: AdminDep) -> MetadataOut:
    """The rules, what's been taken in, what's waiting for review, and each paired server."""
    return await _overview(db)


@router.put("/passed", response_model=MetadataOut)
async def change_passed(body: MetadataPassedIn, db: DbDep, _: AdminDep) -> MetadataOut:
    """How many days a paired server must have had what it passes on from other servers
    before it's taken here, as that server's own. 0: nothing passed on is taken, and what
    was is taken out."""
    from humpback.worker import enqueue_retake_metadata, enqueue_take_metadata

    days = await metadata.set_passed_days(db, body.days)
    gone = await metadata.drop_passed(db, days)
    await db.commit()
    if gone:
        await enqueue_retake_metadata()
    if days:
        await enqueue_take_metadata()
    return await _overview(db)


@router.put("/rules", response_model=MetadataOut)
async def change_rules(body: MetadataRulesIn, db: DbDep, _: AdminDep) -> MetadataOut:
    """Choose a starting point, or a rule for single fields (those given; the rest stay).
    The library is gone through again with the new rules."""
    from humpback.worker import enqueue_retake_metadata

    now = await claims.rules(db)
    own, friends, network = dict(now.own), dict(now.friends), dict(now.network)
    if body.start is not None:
        own = dict(claims.STARTS[body.start][claims.OWN])
        friends = dict(claims.STARTS[body.start][claims.FRIENDS])
        network = dict(claims.STARTS[body.start][claims.NETWORK])
    for given, into, source in (
        (body.own, own, claims.OWN),
        (body.friends, friends, claims.FRIENDS),
        (body.network, network, claims.NETWORK),
    ):
        for name, rule in (given or {}).items():
            if name not in claims.FIELDS or rule not in claims.allowed(source, name):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT, f"{name} can't be set to {rule}"
                )
            into[name] = rule
    await claims.set_rules(db, own, friends, network)
    await db.commit()
    await enqueue_retake_metadata()
    return await _overview(db)


@router.put("/servers/{peer_id}", response_model=MetadataServerOut)
async def take_from(
    peer_id: int, body: MetadataServerIn, db: DbDep, _: AdminDep
) -> MetadataServerOut:
    """Take a paired server's metadata, or stop (what it gave is taken out). Turning it on
    again after it was stopped for answers that didn't match is a fresh start: more is
    taken, and what it gave before is still there."""
    from humpback.worker import enqueue_retake_metadata, enqueue_take_metadata

    peer = await db.get(Peer, peer_id)
    if peer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such pairing")
    row = await metadata.set_take(db, peer_id, body.take)
    await db.commit()
    if body.take:
        await enqueue_take_metadata()
    else:
        await enqueue_retake_metadata()
    return await _server_out(db, peer, row)


async def _paired(db: DbDep, peer_id: int) -> Peer:
    peer = await db.get(Peer, peer_id)
    if peer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such pairing")
    return peer


@router.get("/servers/{peer_id}/mismatches", response_model=MetadataMismatchesOut)
async def server_mismatches(
    peer_id: int,
    db: DbDep,
    _: AdminDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> MetadataMismatchesOut:
    """A paired server's answers that weren't what MusicBrainz says, the latest first: what
    it said beside what MusicBrainz said."""
    await _paired(db, peer_id)
    total, items = await metadata.mismatches(db, peer_id, offset, limit)
    return MetadataMismatchesOut(
        total=total, items=[MetadataMismatchOut.model_validate(item) for item in items]
    )


@router.post("/servers/{peer_id}/check", response_model=MetadataServerOut)
async def check_server(peer_id: int, db: DbDep, _: AdminDep) -> MetadataServerOut:
    """Have everything a paired server gave checked against MusicBrainz, in the background
    (about one answer a second), so nobody has to go through it by eye."""
    from humpback.worker import enqueue_check_metadata

    peer = await _paired(db, peer_id)
    await metadata.check_all(db, peer_id)
    await db.commit()
    await enqueue_check_metadata()
    return await _server_out(db, peer, await db.get(PeerMetadata, peer_id))


@router.post("/servers/{peer_id}/decide", response_model=MetadataServerOut)
async def decide_server(
    peer_id: int, body: MetadataServerDecideIn, db: DbDep, _: AdminDep
) -> MetadataServerOut:
    """What becomes of what a stopped server gave: it stays as it is, or it's all taken out
    (and this server asks MusicBrainz itself). Either way nothing more is taken from it
    until it's turned on again."""
    from humpback.worker import enqueue_retake_metadata

    peer = await _paired(db, peer_id)
    if body.keep:
        row = await metadata.keep(db, peer_id)
    else:
        row = await metadata.state(db, peer_id)
        row.taken = 0
        row.kept_at = None
        await metadata.purge(db, peer_id)
    await db.commit()
    if not body.keep:
        await enqueue_retake_metadata()
    return await _server_out(db, peer, row)


NETWORK_PEER = -1  # in place of a paired server's id: what the open network agrees on
NETWORK_NAME = "The open network"


def _by(names: dict[int, str], peer_id: int | None, network: bool) -> str | None:
    if network:
        return NETWORK_NAME
    return names.get(peer_id) if peer_id is not None else None


def _which(field: str | None, change: str | None, peer: int | None) -> list[Any]:
    """The open suggestions of a field, a kind of change and a source (`peer` 0: this
    server's own lookups; -1: the open network's); each left out: any."""
    which: list[Any] = [MetadataSuggestion.state == take_in.OPEN]
    if field:
        which.append(MetadataSuggestion.field == field)
    if change:
        which.append(MetadataSuggestion.change == change)
    if peer is not None:
        if peer > 0:
            which.append(MetadataSuggestion.peer_id == peer)
        else:
            which += [
                MetadataSuggestion.peer_id.is_(None),
                MetadataSuggestion.network.is_(peer == NETWORK_PEER),
            ]
    return which


async def _items(db: DbDep, rows: list[MetadataSuggestion]) -> list[MetadataSuggestionOut]:
    """Suggestions with the album, artist or track each is about."""
    albums: dict[tuple[int, int], Any] = {}
    artists: dict[tuple[int, int], Any] = {}
    tracks: dict[tuple[int, int], Any] = {}
    names = dict((await db.execute(select(Peer.id, Peer.name))).all())
    lookups: tuple[tuple[str, Any, dict[tuple[int, int], Any]], ...] = (
        ("album", Album, albums),
        ("artist", Artist, artists),
        ("track", Track, tracks),
    )
    for kind, model, into in lookups:
        keys = [row.rating_key for row in rows if row.kind == kind]
        if keys:
            for found in await db.scalars(select(model).where(model.rating_key.in_(keys))):
                into[(found.library_id, found.rating_key)] = found
    owners = {
        (a.library_id, a.rating_key): a.title
        for a in await db.scalars(
            select(Artist).where(
                Artist.rating_key.in_(
                    [a.artist_rating_key for a in (*albums.values(), *tracks.values())] or [0]
                )
            )
        )
    }
    items = []
    for row in rows:
        held = {"album": albums, "track": tracks}.get(row.kind, artists)
        item = held.get((row.library_id, row.rating_key))
        if item is None:
            continue
        kind = cast(
            'Literal["album", "artist", "track"]',
            row.kind if row.kind in ("album", "track") else "artist",
        )
        items.append(
            MetadataSuggestionOut(
                id=row.id,
                kind=kind,
                field=row.field,
                change=row.change,
                library_id=row.library_id,
                rating_key=row.rating_key,
                title=item.title,
                artist=(item.original_title if kind == "track" else None)
                or owners.get((row.library_id, item.artist_rating_key))
                if kind != "artist"
                else None,
                thumb=item.thumb,
                value=row.value,
                was=row.was,
                by=_by(names, row.peer_id, row.network),
            )
        )
    return items


EXAMPLES = 3
_CHANGES = (take_in.ADDS, take_in.MORE, take_in.CHANGES)


@router.get("/suggestions/groups", response_model=list[MetadataSuggestionGroupOut])
async def suggestion_groups(db: DbDep, _: AdminDep) -> list[MetadataSuggestionGroupOut]:
    """The suggestions waiting, in groups that can be decided as one: by field, by what kind
    of change it is (adds where there's nothing, adds detail, changes what's there) and by
    who suggests it; each with how many there are and a few of them. The ones that only
    add come first."""
    counted = (
        await db.execute(
            select(
                MetadataSuggestion.field,
                MetadataSuggestion.change,
                case((MetadataSuggestion.network, NETWORK_PEER), else_=MetadataSuggestion.peer_id),
                func.count(),
            )
            .where(MetadataSuggestion.state == take_in.OPEN)
            .group_by(
                MetadataSuggestion.field,
                MetadataSuggestion.change,
                MetadataSuggestion.peer_id,
                MetadataSuggestion.network,
            )
        )
    ).all()
    names = dict((await db.execute(select(Peer.id, Peer.name))).all())

    def order(group: Any) -> tuple[int, int, int]:
        field, change, peer_id, _ = group
        return (
            _CHANGES.index(change) if change in _CHANGES else len(_CHANGES),
            claims.FIELDS.index(field) if field in claims.FIELDS else len(claims.FIELDS),
            peer_id or 0,
        )

    out = []
    for field, change, peer_id, count in sorted(counted, key=order):
        rows = list(
            await db.scalars(
                select(MetadataSuggestion)
                .where(*_which(field, change, peer_id or 0))
                .order_by(MetadataSuggestion.id)
                .limit(EXAMPLES)
            )
        )
        out.append(
            MetadataSuggestionGroupOut(
                field=field,
                change=change,
                peer=peer_id or 0,
                by=_by(names, peer_id, peer_id == NETWORK_PEER),
                count=count,
                examples=await _items(db, rows),
            )
        )
    return out


@router.get("/suggestions", response_model=MetadataSuggestionsOut)
async def suggestions(
    db: DbDep,
    _: AdminDep,
    field: Annotated[str | None, Query(max_length=20)] = None,
    change: Annotated[str | None, Query(max_length=10)] = None,
    peer: Annotated[int | None, Query(ge=-1)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> MetadataSuggestionsOut:
    """The suggestions waiting (of a field, a kind of change and a source: `peer` 0 is this
    server's own lookups), an album's or an artist's at a time."""
    waiting = _which(field, change, peer)
    total = await db.scalar(select(func.count()).select_from(MetadataSuggestion).where(*waiting))
    rows = list(
        await db.scalars(
            select(MetadataSuggestion)
            .where(*waiting)
            .order_by(MetadataSuggestion.field, MetadataSuggestion.id)
            .offset(offset)
            .limit(limit)
        )
    )
    return MetadataSuggestionsOut(total=total or 0, items=await _items(db, rows))


@router.post("/suggestions/decide", response_model=MetadataOut)
async def decide(body: MetadataDecideIn, db: DbDep, _: AdminDep) -> MetadataOut:
    """Accept or refuse suggestions: the ones named, or a whole group (a field, a kind of
    change, a source, or any of them together). Accepted ones are applied at once, and
    after every scan from then on; a refused one isn't offered again unless what's offered
    changes."""
    if body.ids is not None:
        which = [MetadataSuggestion.state == take_in.OPEN, MetadataSuggestion.id.in_(body.ids)]
    elif body.field or body.change or body.peer is not None:
        which = _which(body.field, body.change, body.peer)
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Say which suggestions")
    await db.execute(
        update(MetadataSuggestion)
        .where(*which)
        .values(
            state=take_in.ACCEPTED if body.accept else take_in.REFUSED,
            decided_at=dt.datetime.now(dt.UTC),
        )
        .execution_options(synchronize_session=None)
    )
    await db.commit()
    own = await own_library.find(db)
    if body.accept and own is not None:
        await take_in.settle(db, own)
    return await _overview(db)
