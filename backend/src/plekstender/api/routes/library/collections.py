"""Heard so far, and Plex's collections."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import HTTPException, status

from plekstender.api.deps import CipherDep, DbDep, HttpDep, SettingsDep, UserDep
from plekstender.api.routes.library.base import router
from plekstender.api.routes.servers import get_user_server, server_client
from plekstender.api.schemas import (
    CollectionDetailOut,
    CollectionItemOut,
    CollectionOut,
    HeardSoFarOut,
)
from plekstender.history import heard
from plekstender.plex.tv import PlexError


@router.get("/library/heard", response_model=HeardSoFarOut)
async def heard_so_far(server_id: int, db: DbDep, user: UserDep) -> HeardSoFarOut:
    """Heard so far: the songs in the libraries you use that you've played (Plex's count or
    your history's, scrobbles included), each song once."""
    us = await get_user_server(db, user, server_id)
    sections = us.music_section_keys
    done, songs = await heard.heard_so_far(db, user.id, us.server_id, sections)
    artists_heard, artists = await heard.heard_items(db, user.id, us.server_id, sections, "artist")
    albums_heard, albums = await heard.heard_items(db, user.id, us.server_id, sections, "album")
    return HeardSoFarOut(
        heard=done,
        songs=songs,
        share=heard.share(done, songs),
        artists_heard=artists_heard,
        artists=artists,
        albums_heard=albums_heard,
        albums=albums,
    )


_COLLECTS = {"9": "artist", "8": "artist", "10": "track"}


def _collection_out(c: dict[str, Any]) -> CollectionOut:
    # (Plex says what a collection holds as its subtype, or as the type number of its items.)
    sub = c.get("subtype") or _COLLECTS.get(str(c.get("collectionSubtype", "")), "album")
    kind = sub if sub in ("album", "artist", "track") else "album"
    return CollectionOut(
        rating_key=int(c["ratingKey"]),
        title=str(c.get("title") or ""),
        thumb=c.get("thumb") or c.get("composite"),
        kind=kind,
        count=int(c.get("childCount") or c.get("leafCount") or 0),
        summary=c.get("summary") or None,
    )


@router.get("/library/collections", response_model=list[CollectionOut])
async def list_collections(
    server_id: int,
    db: DbDep,
    user: UserDep,
    cipher: CipherDep,
    settings: SettingsDep,
    http: HttpDep,
) -> list[CollectionOut]:
    """Plex's collections in the music libraries you use, by title (made and changed in Plex)."""
    us = await get_user_server(db, user, server_id)
    client = server_client(us, cipher, settings, http)
    out: list[CollectionOut] = []
    try:
        for section in us.music_section_keys:
            out.extend(
                _collection_out(c) for c in await client.collections(section) if c.get("ratingKey")
            )
    except (httpx.HTTPError, PlexError) as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach the server") from exc
    return sorted(out, key=lambda c: c.title.lower())


@router.get("/library/collections/{rating_key}", response_model=CollectionDetailOut)
async def get_collection(
    server_id: int,
    rating_key: int,
    db: DbDep,
    user: UserDep,
    cipher: CipherDep,
    settings: SettingsDep,
    http: HttpDep,
) -> CollectionDetailOut:
    """A collection and what's in it (its albums, artists or tracks, in its order)."""
    us = await get_user_server(db, user, server_id)
    client = server_client(us, cipher, settings, http)
    try:
        about, items = await client.collection(rating_key)
    except PlexError as exc:
        if exc.status == 404:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such collection") from exc
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach the server") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Couldn't reach the server") from exc
    if about is None or about.get("type") != "collection":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such collection")
    if str(about.get("librarySectionID", "")) not in us.music_section_keys:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such collection")

    def item(i: dict[str, Any]) -> CollectionItemOut:
        artist = (
            i.get("grandparentRatingKey") if i.get("type") == "track" else i.get("parentRatingKey")
        )
        return CollectionItemOut(
            rating_key=int(i["ratingKey"]),
            title=str(i.get("title") or ""),
            thumb=i.get("thumb") or i.get("parentThumb"),
            subtitle=(
                i.get("grandparentTitle") if i.get("type") == "track" else i.get("parentTitle")
            )
            or None,
            artist_rating_key=int(artist) if artist else None,
            year=int(i["year"]) if i.get("year") else None,
        )

    found = _collection_out({**about, "childCount": about.get("childCount") or len(items)})
    return CollectionDetailOut(
        collection=found, items=[item(i) for i in items if i.get("ratingKey")]
    )
