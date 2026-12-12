"""What the library's queries share: who can see what, how plays are counted, and the
small conditions written the same way everywhere. Not tied to the API: the worker's jobs use
them too."""

from __future__ import annotations

from typing import Any

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import aliased

from humpback.db.models import Album, Artist, ItemTag, LibraryConnection, Track, UserItemState


def visible(
    model: type[Artist] | type[Album] | type[Track], user_id: int, us: LibraryConnection
) -> Any:
    """Join condition: the item is in the user's libraries and their token can see it."""
    state = aliased(UserItemState)
    condition = and_(
        state.user_id == user_id,
        state.library_id == model.library_id,
        state.rating_key == model.rating_key,
    )
    where = (model.library_id == us.library_id, model.section_key.in_(us.music_section_keys))
    return state, condition, where


def plays_of(state: Any) -> Any:
    """Plays shown for an item: Plex's own count or the listens in the user's history
    (Plex plays plus imported Last.fm / ListenBrainz scrobbles), whichever is higher.
    Plex only knows plays from when it was in use; the history usually goes further back."""
    return func.greatest(state.view_count, state.listens)


def like_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def album_count(user_id: int, us: LibraryConnection) -> Any:
    state, cond, where = visible(Album, user_id, us)
    return (
        select(func.count())
        .select_from(Album)
        .join(state, cond)
        .where(*where, Album.artist_rating_key == Artist.rating_key)
        .scalar_subquery()
    )


def album_has_tag(library_id: int, tag_id: int) -> ColumnElement[bool]:
    """The album has the tag, or its artist has it."""
    tagged = select(ItemTag.rating_key).where(
        ItemTag.library_id == library_id, ItemTag.tag_id == tag_id
    )
    return Album.rating_key.in_(tagged) | Album.artist_rating_key.in_(tagged)


def artist_has_tag(library_id: int, tag_id: int) -> ColumnElement[bool]:
    """The artist has the tag, or one of their albums has it. Plex puts most styles and
    moods on albums, so an artist's own tags alone would miss them."""
    tagged = select(ItemTag.rating_key).where(
        ItemTag.library_id == library_id, ItemTag.tag_id == tag_id
    )
    return Artist.rating_key.in_(tagged) | Artist.rating_key.in_(
        select(Album.artist_rating_key).where(
            Album.library_id == library_id, Album.rating_key.in_(tagged)
        )
    )


VARIOUS = {"various artists", "various", "va"}
