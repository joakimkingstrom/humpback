"""Heard so far."""

from __future__ import annotations

from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.base import router
from humpback.api.schemas import HeardSoFarOut
from humpback.history import heard


@router.get("/library/heard", response_model=HeardSoFarOut)
async def heard_so_far(library_id: int, db: DbDep, user: UserDep) -> HeardSoFarOut:
    """Heard so far: the songs in the libraries you use that you've played (the play count or
    your history's, scrobbles included), each song once."""
    conn = await get_connection(db, user, library_id)
    sections = conn.music_section_keys
    done, songs = await heard.heard_so_far(db, user.id, conn.library_id, sections)
    artists_heard, artists = await heard.heard_items(
        db, user.id, conn.library_id, sections, "artist"
    )
    albums_heard, albums = await heard.heard_items(db, user.id, conn.library_id, sections, "album")
    return HeardSoFarOut(
        heard=done,
        songs=songs,
        share=heard.share(done, songs),
        artists_heard=artists_heard,
        artists=artists,
        albums_heard=albums_heard,
        albums=albums,
    )
