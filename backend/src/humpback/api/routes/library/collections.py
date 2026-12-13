"""Collections: albums, artists or tracks of the library picked by hand
(humpback.own_collections)."""

from __future__ import annotations

from fastapi import HTTPException, Response, status

from humpback import own_collections
from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.base import router
from humpback.api.schemas import (
    CollectionAddedOut,
    CollectionAddIn,
    CollectionChangeIn,
    CollectionDetailOut,
    CollectionIn,
    CollectionItemOut,
    CollectionOut,
)
from humpback.db.models import Collection, LibraryConnection
from humpback.errors import LibraryError


def _error(exc: LibraryError) -> HTTPException:
    return HTTPException(exc.status or status.HTTP_400_BAD_REQUEST, str(exc))


async def _out(
    db: DbDep, conn: LibraryConnection, user_id: int, found: Collection
) -> CollectionOut:
    shown = await own_collections.items(db, conn, found)
    return CollectionOut(
        id=found.id,
        title=found.title,
        summary=found.summary,
        kind=found.kind,
        count=len(shown),
        thumb=next((i["thumb"] for i in shown if i.get("thumb")), None),
        mine=own_collections.may_change(found, conn, user_id),
    )


@router.get("/collections", response_model=list[CollectionOut])
async def list_collections(library_id: int, db: DbDep, user: UserDep) -> list[CollectionOut]:
    """The library's collections, by name."""
    conn = await get_connection(db, user, library_id)
    return [await _out(db, conn, user.id, c) for c in await own_collections.listed(db, conn)]


@router.post("/collections", response_model=CollectionOut, status_code=status.HTTP_201_CREATED)
async def create_collection(
    library_id: int, body: CollectionIn, db: DbDep, user: UserDep
) -> CollectionOut:
    """A new collection, of albums, artists or tracks, with what's in it to start with."""
    conn = await get_connection(db, user, library_id)
    try:
        found = await own_collections.create(
            db, conn, user.id, body.title, body.kind, body.item_keys, body.summary
        )
    except LibraryError as exc:
        raise _error(exc) from exc
    await db.commit()
    return await _out(db, conn, user.id, found)


@router.get("/collections/{collection_id}", response_model=CollectionDetailOut)
async def get_collection(
    library_id: int, collection_id: int, db: DbDep, user: UserDep
) -> CollectionDetailOut:
    """A collection and what's in it, in its order."""
    conn = await get_connection(db, user, library_id)
    try:
        found = await own_collections.one(db, conn.library_id, collection_id)
    except LibraryError as exc:
        raise _error(exc) from exc
    return CollectionDetailOut(
        collection=await _out(db, conn, user.id, found),
        items=[CollectionItemOut(**i) for i in await own_collections.items(db, conn, found)],
    )


@router.patch("/collections/{collection_id}", response_model=CollectionOut)
async def change_collection(
    library_id: int, collection_id: int, body: CollectionChangeIn, db: DbDep, user: UserDep
) -> CollectionOut:
    """Rename it, change its words, or what's in it and in what order."""
    conn = await get_connection(db, user, library_id)
    try:
        found = await own_collections.change(
            db, conn, user.id, collection_id,
            title=body.title, summary=body.summary, keys=body.item_keys,
        )  # fmt: skip
    except LibraryError as exc:
        raise _error(exc) from exc
    await db.commit()
    return await _out(db, conn, user.id, found)


@router.post("/collections/{collection_id}/items", response_model=CollectionAddedOut)
async def add_to_collection(
    library_id: int, collection_id: int, body: CollectionAddIn, db: DbDep, user: UserDep
) -> CollectionAddedOut:
    """Put albums, artists or tracks (its kind) at the end of a collection."""
    conn = await get_connection(db, user, library_id)
    try:
        found, added = await own_collections.add(db, conn, user.id, collection_id, body.item_keys)
    except LibraryError as exc:
        raise _error(exc) from exc
    await db.commit()
    return CollectionAddedOut(collection=await _out(db, conn, user.id, found), added=added)


@router.delete("/collections/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection(
    library_id: int, collection_id: int, db: DbDep, user: UserDep
) -> Response:
    """Remove a collection (what's in it stays in the library)."""
    conn = await get_connection(db, user, library_id)
    try:
        await own_collections.delete(db, conn, user.id, collection_id)
    except LibraryError as exc:
        raise _error(exc) from exc
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
