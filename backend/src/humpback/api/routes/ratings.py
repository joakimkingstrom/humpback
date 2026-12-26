"""Rating queues and saving ratings."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import text

from humpback.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection, writing_client
from humpback.api.schemas import (
    RatedItemOut,
    RatedPage,
    RateItemOut,
    RateQueueIn,
    RatingIn,
    RatingOut,
)
from humpback.db.models import UserItemState
from humpback.errors import LibraryError
from humpback.player import commands
from humpback.ratings.queue import build_queue
from humpback.ratings.service import NotRateable, set_rating, undo_last

router = APIRouter(prefix="/api/libraries/{library_id}", tags=["ratings"])


@router.post("/rate/queue", response_model=list[RateItemOut])
async def rate_queue(
    library_id: int, body: RateQueueIn, db: DbDep, user: UserDep
) -> list[RateItemOut]:
    """The next items to rate. POST because the list of already-shown items can be long."""
    conn = await get_connection(db, user, library_id)
    items = await build_queue(
        db,
        user_id=user.id,
        library_id=conn.library_id,
        sections=conn.music_section_keys,
        kind=body.kind,
        pool=body.pool,
        order=body.order,
        exclude=body.exclude,
        limit=body.limit,
        tag_id=body.tag_id,
        mine=conn.my_library_on,
    )
    return [RateItemOut.model_validate(item, from_attributes=True) for item in items]


@router.post(
    "/ratings",
    response_model=RatingOut,
    dependencies=[rate_limit("ratings", limit=300, window=60)],
)
async def rate(
    library_id: int,
    body: RatingIn,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> RatingOut:
    """Rate a track, album or artist (the rating is your own)."""
    conn = await get_connection(db, user, library_id)
    client = writing_client(conn, cipher, settings, http)
    try:
        state, _ = await set_rating(
            db,
            client,
            user_id=user.id,
            library_id=conn.library_id,
            item_key=body.item_key,
            rating=None if body.rating is None else float(body.rating),
        )
    except NotRateable as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found") from exc
    except LibraryError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"It wasn't saved: {exc}") from exc
    await _say_rated(db, user.id, state)
    return RatingOut(
        item_key=state.item_key, item_type=state.item_type, user_rating=state.user_rating
    )


async def _say_rated(db: DbDep, user_id: int, state: UserItemState) -> None:
    """A track's rating: down each of the person's player lines, so their stars follow."""
    if state.item_type == "track":
        await commands.rated(db, user_id, state.item_key, state.user_rating)
        await db.commit()


@router.post("/ratings/undo", response_model=RatingOut)
async def undo(
    library_id: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> RatingOut:
    """Undo your latest rating on this server (repeatable, newest first)."""
    conn = await get_connection(db, user, library_id)
    client = writing_client(conn, cipher, settings, http)
    try:
        undone = await undo_last(db, client, user_id=user.id, library_id=conn.library_id)
    except LibraryError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"It wasn't saved: {exc}") from exc
    if undone is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing to undo")
    state, _ = undone
    await _say_rated(db, user.id, state)
    return RatingOut(
        item_key=state.item_key, item_type=state.item_type, user_rating=state.user_rating
    )


_RATED = """
    FROM user_item_state s
    LEFT JOIN tracks t
      ON s.item_type = 'track' AND t.library_id = s.library_id AND t.item_key = s.item_key
    LEFT JOIN albums talb ON talb.library_id = t.library_id AND talb.item_key = t.album_item_key
    LEFT JOIN artists tart
      ON tart.library_id = t.library_id AND tart.item_key = t.artist_item_key
    LEFT JOIN albums al
      ON s.item_type = 'album' AND al.library_id = s.library_id AND al.item_key = s.item_key
    LEFT JOIN artists alart
      ON alart.library_id = al.library_id AND alart.item_key = al.artist_item_key
    LEFT JOIN artists ar
      ON s.item_type = 'artist' AND ar.library_id = s.library_id AND ar.item_key = s.item_key
    WHERE s.user_id = :user_id AND s.library_id = :library_id AND s.section_key = ANY(:sections)
      AND s.user_rating IS NOT NULL
      AND coalesce(t.item_key, al.item_key, ar.item_key) IS NOT NULL
      AND (CAST(:kind AS text) IS NULL OR s.item_type = :kind)
"""


# The latest change made here (not undone) to each item: what an undo would put back.
_LATEST_EVENT = """
    LEFT JOIN LATERAL (
        SELECT e.id, e.old_rating, e.new_rating
        FROM rating_events e
        WHERE e.user_id = s.user_id AND e.library_id = s.library_id
          AND e.item_key = s.item_key AND e.undone_at IS NULL
        ORDER BY e.id DESC
        LIMIT 1
    ) ev ON TRUE
"""


_RATED_WITH_UNDO = _RATED.replace("WHERE s.user_id", _LATEST_EVENT + " WHERE s.user_id", 1)


@router.post("/ratings/{item_key}/undo", response_model=RatingOut)
async def undo_item(
    library_id: int,
    item_key: int,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    http: HttpDep,
    cipher: CipherDep,
) -> RatingOut:
    """Undo your latest rating of one item (repeatable, stepping further back)."""
    conn = await get_connection(db, user, library_id)
    client = writing_client(conn, cipher, settings, http)
    try:
        undone = await undo_last(
            db, client, user_id=user.id, library_id=conn.library_id, item_key=item_key
        )
    except LibraryError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"It wasn't saved: {exc}") from exc
    if undone is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nothing to undo")
    state, _ = undone
    return RatingOut(
        item_key=state.item_key, item_type=state.item_type, user_rating=state.user_rating
    )


@router.get("/ratings/{item_key}", response_model=RatingOut)
async def item_rating(library_id: int, item_key: int, db: DbDep, user: UserDep) -> RatingOut:
    """Your rating of one track, album or artist (for the stars in Play's quick menu)."""
    conn = await get_connection(db, user, library_id)
    state = await db.get(UserItemState, (user.id, conn.library_id, item_key))
    if state is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    return RatingOut(
        item_key=state.item_key, item_type=state.item_type, user_rating=state.user_rating
    )


@router.get("/ratings", response_model=RatedPage)
async def rated(
    library_id: int,
    db: DbDep,
    user: UserDep,
    kind: Literal["track", "album", "artist"] | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
) -> RatedPage:
    """Everything you've rated, the most recently rated first (in Plex or here). Items
    rated before Plex kept rating times come last."""
    conn = await get_connection(db, user, library_id)
    params = {
        "user_id": user.id,
        "library_id": conn.library_id,
        "sections": list(conn.music_section_keys),
        "kind": kind,
        "offset": offset,
        "limit": limit,
    }
    total = await db.scalar(text(f"SELECT count(*) {_RATED}"), params) or 0
    rows = await db.execute(
        text(
            f"""
            SELECT s.item_key, s.item_type, s.user_rating, s.last_rated_at,
                   coalesce(t.title, al.title, ar.title) AS title,
                   CASE s.item_type
                     WHEN 'track' THEN concat_ws(' · ', coalesce(t.original_title, tart.title),
                                                 talb.title)
                     WHEN 'album' THEN alart.title
                   END AS subtitle,
                   coalesce(talb.thumb, al.thumb, ar.thumb) AS thumb,
                   CASE s.item_type
                     WHEN 'track' THEN t.album_item_key
                     WHEN 'album' THEN al.item_key
                     ELSE ar.item_key
                   END AS link_key,
                   ev.old_rating AS undo_to,
                   (ev.id IS NOT NULL AND ev.new_rating IS NOT DISTINCT FROM s.user_rating)
                     AS undoable
            {_RATED_WITH_UNDO}
            ORDER BY s.last_rated_at DESC NULLS LAST, s.item_key DESC
            OFFSET :offset LIMIT :limit
            """  # noqa: S608 - constant SQL fragments
        ),
        params,
    )
    return RatedPage(
        items=[
            RatedItemOut(
                item_key=r.item_key,
                kind=r.item_type,
                title=r.title,
                subtitle=r.subtitle or None,
                thumb=r.thumb,
                user_rating=r.user_rating,
                rated_at=r.last_rated_at,
                link_key=r.link_key,
                undo_to=r.undo_to if r.undoable else None,
                undoable=bool(r.undoable),
            )
            for r in rows.all()
        ],
        total=int(total),
    )
