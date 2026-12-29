"""What the library's queries share: who can see what, how plays are counted, and the
small conditions written the same way everywhere. Not tied to the API: the worker's jobs use
them too."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import BigInteger, ColumnElement, and_, any_, cast, func, or_, select, true
from sqlalchemy.dialects.postgresql import ARRAY, array
from sqlalchemy.orm import aliased

from humpback.db.fold import letters_first, sort_key
from humpback.db.models import (
    Album,
    Artist,
    ItemTag,
    LibraryConnection,
    MyLibraryArtist,
    SharedItem,
    Track,
    UserItemState,
)

# Shorter than this is almost always a skit, an intro, or talk, often rated low only so it
# isn't played by mistake: never picked by a radio or a DJ, and its rating counts for nothing.
# (Played on purpose, in an album or a playlist it was put in, it's a track like any other.)
SHORT_MS = 90_000
# The same in SQL, for a track `t`. (One whose length isn't known isn't short.)
LONG_ENOUGH = f"coalesce(t.duration_ms NOT BETWEEN 1 AND {SHORT_MS - 1}, true)"


def is_short(duration_ms: int | None) -> bool:
    return duration_ms is not None and 0 < duration_ms < SHORT_MS


def long_enough() -> ColumnElement[bool]:
    return func.coalesce(~Track.duration_ms.between(1, SHORT_MS - 1), true())


def in_my_library(
    model: type[Artist] | type[Album] | type[Track], user_id: int, library_id: int
) -> ColumnElement[bool]:
    """The item is in the person's own part of the library (humpback.my_library): its artist
    is, or for a split release, any of its artists."""
    mine = select(MyLibraryArtist.artist_item_key).where(
        MyLibraryArtist.user_id == user_id,
        MyLibraryArtist.library_id == library_id,
        MyLibraryArtist.beyond == 0,
    )
    if model is Artist:
        return Artist.item_key.in_(mine)
    if model is Track:
        return Track.artist_item_key.in_(mine)
    return or_(
        Album.artist_item_key.in_(mine),
        and_(
            func.cardinality(Album.other_artist_keys) > 0,
            mine.where(MyLibraryArtist.artist_item_key == any_(Album.other_artist_keys)).exists(),
        ),
    )


def visible(
    model: type[Artist] | type[Album] | type[Track],
    user_id: int,
    conn: LibraryConnection,
    *,
    mine: bool = False,
) -> Any:
    """Join condition: the item is in the user's libraries and their token can see it.
    `mine`: for lists, search, and games, which keep to the person's own part of the library
    while that's what they see. (Left out where something is asked for by its key, and for
    playlists and the history, which never change with it.)"""
    state = aliased(UserItemState)
    condition = and_(
        state.user_id == user_id,
        state.library_id == model.library_id,
        state.item_key == model.item_key,
    )
    where: tuple[Any, ...] = (
        model.library_id == conn.library_id,
        model.section_key.in_(conn.music_section_keys),
    )
    if conn.shared_peer_id is not None:  # (one friend's library on its own: what they have)
        where += (
            model.item_key.in_(
                select(SharedItem.item_key).where(
                    SharedItem.library_id == conn.library_id,
                    SharedItem.peer_id == conn.shared_peer_id,
                )
            ),
        )
    if mine and conn.my_library_on:
        where += (in_my_library(model, user_id, conn.library_id),)
    return state, condition, where


# The articles a name can start with that sorting artists may skip, so "The Beatles" files
# under B: English, German, French, Spanish, Italian and Dutch ("L'", with either apostrophe,
# too). Only one is skipped, and only with a name after it.
ARTICLES = (
    "the",
    "a",
    "an",
    "der",
    "die",
    "das",
    "le",
    "la",
    "les",
    "el",
    "los",
    "las",
    "il",
    "lo",
    "gli",
    "de",
    "het",
)
_ARTICLE = r"^(?:(?:" + "|".join(ARTICLES) + r")\s+|l['" + "\u2019" + r"]\s*)(?=\S)"
_ARTICLE_RE = re.compile(_ARTICLE, re.IGNORECASE)


def name_order(name: Any, reverse: bool = False, key: Any = None) -> list[Any]:
    """Sorting by a name, A to Z (Z to A with `reverse`): by its `sort_key` (or `key`, the
    same kept in a column), those starting with a number or a symbol after Z; then, among
    those the same once folded, by the name itself in lower case."""
    folded = sort_key(name) if key is None else key
    return [
        first_key(letters_first(folded), False, reverse),
        first_key(folded, False, reverse),
        first_key(func.lower(name), False, reverse),
    ]


def artist_sort_key(ignore_articles: bool = False) -> Any:
    """`artist_sort_name` folded, as artists are put in order A to Z: the one kept in the
    `title_key` column, or with `ignore_articles`, worked out without the article."""
    return sort_key(artist_sort_name(True)) if ignore_articles else Artist.title_key


def artist_sort_name(ignore_articles: bool = False) -> Any:
    """The name an artist is sorted and filed by: the files' sort name ("Beatles, The"), else
    its name; with `ignore_articles`, a leading article is skipped too ("The Beatles" as
    "Beatles")."""
    name = func.coalesce(Artist.title_sort, Artist.title)
    return func.regexp_replace(name, _ARTICLE, "", "i") if ignore_articles else name


def first_key(column: Any, most_first: bool, reverse: bool = False) -> Any:
    """A sort's first key: most first or not, as the sort runs, turned round with `reverse`;
    nothing (null) last either way."""
    return (column.desc() if most_first != reverse else column.asc()).nulls_last()


def without_article(name: str) -> str:
    """`artist_sort_name`'s skipping, for a name already fetched."""
    return _ARTICLE_RE.sub("", name, count=1)


def plays_of(state: Any) -> Any:
    """Plays shown for an item: its own count or the listens in the user's history
    (plays here plus imported Last.fm / ListenBrainz scrobbles), whichever is higher.
    The count only knows plays from when it was kept; the history usually goes further back."""
    return func.greatest(state.view_count, state.listens)


def like_pattern(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def by_artist(key: Any) -> ColumnElement[bool]:
    """The album is this artist's: its artist, or one of a split release's others. (`key`: an
    item key, or a column of them.)"""
    return or_(
        Album.artist_item_key == key,
        Album.other_artist_keys.contains(cast(array([key]), ARRAY(BigInteger))),
    )


def album_count(user_id: int, conn: LibraryConnection) -> Any:
    state, cond, where = visible(Album, user_id, conn)
    return (
        select(func.count())
        .select_from(Album)
        .join(state, cond)
        .where(*where, by_artist(Artist.item_key))
        .scalar_subquery()
    )


def album_has_tag(library_id: int, tag_id: int) -> ColumnElement[bool]:
    """The album has the tag, or its artist has it."""
    tagged = select(ItemTag.item_key).where(
        ItemTag.library_id == library_id, ItemTag.tag_id == tag_id
    )
    return Album.item_key.in_(tagged) | Album.artist_item_key.in_(tagged)


def artist_has_tag(library_id: int, tag_id: int) -> ColumnElement[bool]:
    """The artist has the tag, or one of their albums has it. Most styles and
    moods on albums, so an artist's own tags alone would miss them."""
    tagged = select(ItemTag.item_key).where(
        ItemTag.library_id == library_id, ItemTag.tag_id == tag_id
    )
    theirs = (Album.library_id == library_id, Album.item_key.in_(tagged))
    return (
        Artist.item_key.in_(tagged)
        | Artist.item_key.in_(select(Album.artist_item_key).where(*theirs))
        | Artist.item_key.in_(select(func.unnest(Album.other_artist_keys)).where(*theirs))
    )


VARIOUS = {"various artists", "various", "va"}
