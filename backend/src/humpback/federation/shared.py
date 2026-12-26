"""A paired server's library, shared with people here: the receiving side.

The other server's admin names a person here (humpback.federation.serving, there). That
person sees the offer and accepts it; from then on the friend's music is part of the library
they see, in search, browsing, playlists and queues, and for any Subsonic app.

- **A copy of the catalogue** is kept here (`sync`): the friend's artists, albums and tracks
  as rows of our own library, in a section of their own (SECTION), each under the key its
  identity has here (humpback.own_library). So an artist both servers have is one artist,
  and the friend's albums by them sit beside ours. It's fetched again only when the friend's
  library says it has changed.
- **When both have a track, ours is played**: a track the music folder has is left as it
  is, and counted as a double.
- **Only those it's shared with see it**: each has their own rows for the friend's items
  (as for everything else they can see), and the section among theirs.
- **Playing** (`link`): a track with no file here is played straight from the friend's
  server, with a link this server asked it for on the listener's behalf. No music passes
  through this server, and none is kept.
- **Plays and ratings stay here**: they're on the listener's rows, as for our own music.

A person accepts at most MOST_LIBRARIES libraries: fixed here, not a setting.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import notifications, own_library
from humpback.db.models import (
    Album,
    Artist,
    ItemTag,
    Library,
    LibraryConnection,
    LibrarySection,
    Peer,
    PeerLibrary,
    PeerShare,
    SharedItem,
    Track,
    TrackAnalysis,
    User,
    UserItemState,
)
from humpback.db.models.base import utcnow
from humpback.federation import pairing, signing
from humpback.federation.keys import OurKey
from humpback.federation.pairing import PairingError
from humpback.sync.parse import core_title, normalise_artist, normalise_title
from humpback.sync.runner import upsert_items

log = logging.getLogger(__name__)

SECTION = "shared"
TITLE = "Shared with you"
# Where a friend's copy of a recording we have ourselves goes (on another release, say): out
# of sight, ours shown and played instead. Seen only in that friend's library on its own.
HIDDEN = "shared-hidden"
FRIENDS = (SECTION, HIDDEN)
# How far apart two copies' lengths may be and still be the same recording, when there's no
# recording id to tell.
SAME_LENGTH_MS = 3000
MOST_LIBRARIES = 10
MOST_PEOPLE = 5000  # names a paired server shows, at most
CHUNK = 1000
MOST_ITEMS = 2_000_000  # (a catalogue past this isn't a friend's library)
_SHA1 = r"^[0-9a-f]{40}$"
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{1,400}\.[0-9a-f]{64}$")


class TooMany(Exception):
    """The person has accepted as many libraries as they can."""


def picture(peer_id: int, sha1: str) -> str:
    """A shared item's picture, as its `thumb`: which server has it, and its SHA-1 there."""
    return f"/own/p{peer_id}/{sha1}"


# --- what the other server says (taken strictly: it's someone else's data) ----------------


class _Item(BaseModel):
    key: int = Field(gt=0)
    identity: str = Field(min_length=1, max_length=600)
    title: str = Field(min_length=1, max_length=1000)
    mbid: str | None = Field(default=None, max_length=64)
    picture: str | None = Field(default=None, pattern=_SHA1)
    added_at: dt.datetime | None = None


class _ArtistIn(_Item):
    genres: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("genres", mode="before")
    @classmethod
    def _first_genres(cls, value: object) -> object:
        """The first 50, from a server that gives more (one from before it gave at most 50:
        Various Artists can have hundreds), rather than the whole page refused."""
        return value[:50] if isinstance(value, list) else value


class _AlbumIn(_ArtistIn):
    artist: int
    year: int | None = Field(default=None, ge=1000, le=2999)
    released: dt.date | None = None
    label: str | None = Field(default=None, max_length=500)
    tracks: int | None = Field(default=None, ge=0, le=100_000)


class _TrackIn(_Item):
    album: int
    artist: int
    disc: int | None = Field(default=None, ge=0, le=10_000)
    number: int | None = Field(default=None, ge=0, le=100_000)
    duration_ms: int | None = Field(default=None, ge=0, le=7 * 24 * 3600 * 1000)
    track_artist: str | None = Field(default=None, max_length=1000)
    suffix: str | None = Field(default=None, pattern=r"^[a-z0-9]{1,8}$")


class _LibraryIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    version: str = Field(min_length=1, max_length=64)
    artists: int = Field(ge=0)
    albums: int = Field(ge=0)
    tracks: int = Field(ge=0)


class _SharesIn(BaseModel):
    library: _LibraryIn | None = None
    people: list[str] = Field(default_factory=list, max_length=1000)


async def _get(
    http: httpx.AsyncClient, me: OurKey, peer: Peer, path: str, query: str = "", person: str = ""
) -> Any:
    """A signed GET's JSON answer, or PairingError saying why there's none. A server that
    said it was busy isn't asked until its time is up: what's fetched this way (who shares
    what, a catalogue, the analysis) can wait."""
    if pairing.waiting(peer):
        raise pairing.busy(peer)
    headers = signing.sign(
        me.private,
        me.id,
        method="GET",
        path=path,
        query=query,
        to=peer.key_id,
        person=person or None,
    )
    began = time.monotonic()
    try:
        got = await http.get(
            f"{peer.address}{path}{'?' + query if query else ''}",
            headers=headers,
            timeout=pairing.TIMEOUT * 2,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        raise PairingError(f"{peer.name} couldn't be reached.") from exc
    pairing.timed(peer, (time.monotonic() - began) * 1000, len(got.content))
    if pairing.told_to_wait(peer, got):
        raise pairing.busy(peer)
    if got.status_code != 200:
        raise PairingError(_said(got) or f"{peer.name} answered {got.status_code}.")
    peer.last_reached_at = utcnow()
    try:
        return got.json()
    except ValueError as exc:
        raise PairingError(f"{peer.name} gave an answer that can't be read.") from exc


def _said(answer: httpx.Response) -> str | None:
    try:
        detail = answer.json().get("detail")
    except ValueError, AttributeError:
        return None
    return str(detail)[:300] if isinstance(detail, str) else None


# --- who's there -------------------------------------------------------------------------------


async def their_people(http: httpx.AsyncClient, me: OurKey, peer: Peer) -> list[str] | None:
    """The names a paired server's people sign in with there, when it shows them to this
    server (None: it doesn't, or couldn't be asked)."""
    try:
        said = await _get(http, me, peer, "/federation/people")
    except PairingError:
        return None
    people = said.get("people") if isinstance(said, dict) else None
    if not isinstance(people, list):
        return None
    return sorted({str(p)[:255] for p in people if isinstance(p, str) and p}, key=str.lower)[
        :MOST_PEOPLE
    ]


async def known_person(http: httpx.AsyncClient, me: OurKey, peer: Peer, name: str) -> bool | None:
    """Whether someone at a paired server signs in with this name there (None: it couldn't
    be asked, or doesn't say: a server from before it could)."""
    try:
        said = await _get(
            http, me, peer, "/federation/people/known", query=urlencode({"name": name})
        )
    except PairingError:
        return None
    known = said.get("known") if isinstance(said, dict) else None
    return known if isinstance(known, bool) else None


# --- offers, accepting and leaving ----------------------------------------------------------


async def offers(db: AsyncSession, http: httpx.AsyncClient, me: OurKey, peer: Peer) -> int:
    """Ask a paired server which of our people its library is shared with, and keep that:
    new offers made, and those it has taken back ended (with what they showed). How many of
    our people it's shared with. The caller commits."""
    try:
        said = _SharesIn.model_validate(await _get(http, me, peer, "/federation/shares"))
    except ValidationError as exc:
        raise PairingError(f"{peer.name} gave an answer that can't be read.") from exc
    names = {name.lower() for name in said.people}
    users = (
        list(
            await db.scalars(
                select(User).where(func.lower(User.username).in_(names)).order_by(User.id)
            )
        )
        if names and said.library
        else []
    )
    library = await db.get(PeerLibrary, peer.id)
    if said.library is not None:
        if library is None:
            library = PeerLibrary(peer_id=peer.id, name=said.library.name)
            db.add(library)
        library.name, library.version = said.library.name, said.library.version
        library.checked_at = utcnow()
    have = {
        share.user_id: share
        for share in await db.scalars(select(PeerShare).where(PeerShare.peer_id == peer.id))
    }
    for user in users:
        if user.id not in have:
            db.add(PeerShare(peer_id=peer.id, user_id=user.id))
    ended = [share for user_id, share in have.items() if user_id not in {u.id for u in users}]
    for share in ended:
        await db.delete(share)
    await db.flush()
    if ended:
        await settle(db)
    else:
        await notifications.tell_of_offers(db, utcnow())
    return len(users)


async def accepted(db: AsyncSession, user_id: int) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(PeerShare)
            .where(PeerShare.user_id == user_id, PeerShare.accepted_at.is_not(None))
        )
    ) or 0


async def accept(db: AsyncSession, share: PeerShare) -> None:
    """Take the library that was offered. It shows once its catalogue has been fetched
    (`sync`), or at once if someone else here already has it."""
    if share.accepted_at is not None:
        return
    if await accepted(db, share.user_id) >= MOST_LIBRARIES:
        raise TooMany(f"You have {MOST_LIBRARIES} shared libraries, the most. Leave one first.")
    share.accepted_at = utcnow()
    await db.flush()
    await settle(db)


async def leave(db: AsyncSession, share: PeerShare) -> None:
    """Stop having the library (it stays offered, to take again)."""
    share.accepted_at = None
    await db.flush()
    await settle(db)


async def slow_tracks(db: AsyncSession, library_id: int) -> set[int]:
    """Friends' tracks that only slow servers have (none of our own): stations and DJs leave
    them out, so a station doesn't stall on one. They still play when chosen."""
    slow = [peer.id for peer in await db.scalars(select(Peer)) if pairing.slow(peer)]
    if not slow:
        return set()
    quick = select(SharedItem.item_key).where(
        SharedItem.library_id == library_id,
        SharedItem.kind == "track",
        SharedItem.peer_id.not_in(slow),
    )
    keys = await db.scalars(
        select(SharedItem.item_key)
        .join(
            Track,
            (Track.library_id == SharedItem.library_id) & (Track.item_key == SharedItem.item_key),
        )
        .where(
            SharedItem.library_id == library_id,
            SharedItem.kind == "track",
            SharedItem.peer_id.in_(slow),
            Track.section_key == SECTION,
            SharedItem.item_key.not_in(quick),
        )
    )
    return set(keys)


_DOUBLES = """
    SELECT t.item_key FROM tracks t
    JOIN tracks o ON o.library_id = t.library_id AND o.mbid = t.mbid
    WHERE t.library_id = :sid AND t.section_key IN (:shared, :hidden)
      AND o.section_key NOT IN (:shared, :hidden)
    UNION
    SELECT t.item_key FROM tracks t
    JOIN tracks o
      ON o.library_id = t.library_id AND o.artist_key = t.artist_key
     AND o.title_norm = t.title_norm
    WHERE t.library_id = :sid AND t.section_key IN (:shared, :hidden)
      AND o.section_key NOT IN (:shared, :hidden)
      AND (t.mbid IS NULL OR o.mbid IS NULL OR o.mbid = t.mbid)
      AND abs(o.duration_ms - t.duration_ms) <= :near
"""
_ALBUM_HIDDEN = """(
    EXISTS (SELECT 1 FROM tracks c WHERE c.library_id = i.library_id
            AND c.album_item_key = i.item_key AND c.section_key = :hidden)
    AND NOT EXISTS (SELECT 1 FROM tracks c WHERE c.library_id = i.library_id
                    AND c.album_item_key = i.item_key AND c.section_key <> :hidden))"""
_ARTIST_HIDDEN = """(
    (EXISTS (SELECT 1 FROM tracks c WHERE c.library_id = i.library_id
             AND c.artist_item_key = i.item_key AND c.section_key = :hidden)
     OR EXISTS (SELECT 1 FROM albums c WHERE c.library_id = i.library_id
                AND c.artist_item_key = i.item_key AND c.section_key = :hidden))
    AND NOT EXISTS (SELECT 1 FROM tracks c WHERE c.library_id = i.library_id
                    AND c.artist_item_key = i.item_key AND c.section_key <> :hidden)
    AND NOT EXISTS (SELECT 1 FROM albums c WHERE c.library_id = i.library_id
                    AND c.artist_item_key = i.item_key AND c.section_key <> :hidden))"""


async def hide_doubles(db: AsyncSession, library_id: int) -> None:
    """A friend's copy of a recording we have ourselves (the same recording id; or, without
    one, the same artist and title and about as long) is hidden, ours shown instead; and
    their albums and artists with nothing else left. Shown again when ours goes. The caller
    commits."""
    names = {"sid": library_id, "shared": SECTION, "hidden": HIDDEN, "near": SAME_LENGTH_MS}
    await db.execute(
        text(
            f"""
            WITH doubles AS ({_DOUBLES})
            UPDATE tracks t SET section_key = d.section_key
            FROM (
                SELECT i.item_key,
                       CASE WHEN i.item_key IN (SELECT item_key FROM doubles)
                            THEN :hidden ELSE :shared END AS section_key
                FROM tracks i
                WHERE i.library_id = :sid AND i.section_key IN (:shared, :hidden)
            ) d
            WHERE t.library_id = :sid AND t.item_key = d.item_key
              AND t.section_key <> d.section_key
            """  # noqa: S608 - (constant SQL)
        ),
        names,
    )
    # An album, then an artist, with only hidden tracks (and albums) left: hidden too.
    for table, hide in (("albums", _ALBUM_HIDDEN), ("artists", _ARTIST_HIDDEN)):
        await db.execute(
            text(
                f"""
                UPDATE {table} i
                SET section_key = CASE WHEN {hide} THEN :hidden ELSE :shared END
                WHERE i.library_id = :sid AND i.section_key IN (:shared, :hidden)
                  AND i.section_key <> CASE WHEN {hide} THEN :hidden ELSE :shared END
                """  # noqa: S608 - (the table and condition are the ones named here)
            ),
            names,
        )
    # (What people have on them follows: some lists go by it.)
    for table in ("artists", "albums", "tracks"):
        await db.execute(
            text(
                f"""
                UPDATE user_item_state s SET section_key = i.section_key
                FROM {table} i
                WHERE s.library_id = :sid AND i.library_id = s.library_id
                  AND i.item_key = s.item_key AND s.section_key IN (:shared, :hidden)
                  AND s.section_key <> i.section_key
                """  # noqa: S608 - (the table is one of the three named here)
            ),
            names,
        )


def _keys(conn: LibraryConnection, on: bool) -> list[str]:
    """The connection's sections with the friends' in (`on`) or out: the hidden copies too
    in one friend's library on its own, which is all of what they have."""
    keys = [key for key in conn.music_section_keys if key not in FRIENDS]
    if not on:
        return keys
    return [*keys, *FRIENDS] if conn.shared_peer_id is not None else [*keys, SECTION]


def view(conn: LibraryConnection) -> str:
    """What someone sees of the libraries shared with them: "all" (theirs and the shared
    ones, as one library), "mine" (only their own server's), or "none" (nothing's shared)."""
    if SECTION in conn.music_section_keys:
        return "all"
    return "mine" if conn.without_shared else "none"


class NotYours(LookupError):
    """No library of that friend's is shared with them (and taken)."""


async def friends(db: AsyncSession, user_id: int) -> set[int]:
    """The pairings whose libraries the person has taken."""
    return set(
        await db.scalars(
            select(PeerShare.peer_id).where(
                PeerShare.user_id == user_id, PeerShare.accepted_at.is_not(None)
            )
        )
    )


async def show(
    db: AsyncSession, conn: LibraryConnection, on: bool, friend: int | None = None
) -> bool:
    """Everything, only one's own server's music, or (`friend`, with `on`) one friend's
    library on its own: the shared libraries stay accepted either way. False when nothing is
    shared with them; NotYours for a friend whose library they haven't. The caller commits."""
    if view(conn) == "none":
        return False
    if on and friend is not None and friend not in await friends(db, conn.user_id):
        raise NotYours("That library isn't shared with you.")
    conn.shared_peer_id = friend if on else None
    conn.without_shared = not on
    conn.music_section_keys = _keys(conn, on)
    await db.flush()
    return True


async def settle(db: AsyncSession) -> None:
    """Make what people see match what's shared with them: the friend's items shown to
    those who've accepted them, taken from those who no longer have them, the section in
    each person's libraries or out of them, and items no paired server has any more removed.
    The caller commits."""
    # (The offers' notifications too: one for each new offer, put away once it's taken, and
    # gone with the offer.)
    await notifications.tell_of_offers(db, utcnow())
    own = await own_library.find(db)
    if own is None:
        return
    sid = own.id
    # Sources that nobody here uses any more: a pairing's copy goes with its last share.
    used = select(PeerShare.peer_id).where(PeerShare.accepted_at.is_not(None))
    await db.execute(delete(SharedItem).where(SharedItem.peer_id.not_in(used)))
    # A friend's copy of what we have ourselves, out of sight.
    await hide_doubles(db, sid)
    # Shown to those it's shared with...
    for table, kind in (("artists", "artist"), ("albums", "album"), ("tracks", "track")):
        await db.execute(
            text(
                f"""
                INSERT INTO user_item_state
                    (user_id, library_id, item_key, item_type, section_key, view_count,
                     skip_count, seen_at)
                SELECT DISTINCT ps.user_id, i.library_id, i.item_key, :kind, i.section_key,
                       0, 0, now()
                FROM {table} i
                JOIN shared_items si
                  ON si.library_id = i.library_id AND si.item_key = i.item_key
                JOIN peer_shares ps ON ps.peer_id = si.peer_id AND ps.accepted_at IS NOT NULL
                WHERE i.library_id = :sid AND i.section_key IN (:section, :hidden)
                ON CONFLICT (user_id, library_id, item_key) DO UPDATE
                    SET section_key = EXCLUDED.section_key
                    WHERE user_item_state.section_key <> EXCLUDED.section_key
                """  # noqa: S608 - (the table is one of the three named here)
            ),
            {"sid": sid, "kind": kind, "section": SECTION, "hidden": HIDDEN},
        )
    # ...and to nobody else: someone who left, or whose share was taken back. (What they had
    # on those items goes with them.)
    await db.execute(
        text(
            """
            DELETE FROM user_item_state s
            WHERE s.library_id = :sid AND s.section_key IN (:section, :hidden)
              AND EXISTS (
                SELECT 1 FROM shared_items si
                WHERE si.library_id = s.library_id AND si.item_key = s.item_key)
              AND NOT EXISTS (
                SELECT 1 FROM shared_items si
                JOIN peer_shares ps ON ps.peer_id = si.peer_id AND ps.accepted_at IS NOT NULL
                WHERE si.library_id = s.library_id AND si.item_key = s.item_key
                  AND ps.user_id = s.user_id)
            """
        ),
        {"sid": sid, "section": SECTION, "hidden": HIDDEN},
    )
    # Items no paired server has any more. (A rating or plays someone has on one stay, as
    # for our own music: it's the same item if it comes back.)
    for model in (Track, Album, Artist):
        sourced = select(SharedItem.item_key).where(SharedItem.library_id == sid)
        gone = (
            model.library_id == sid,
            model.section_key.in_(FRIENDS),
            model.item_key.not_in(sourced),
        )
        stale = select(model.item_key).where(*gone)
        await db.execute(
            delete(ItemTag).where(ItemTag.library_id == sid, ItemTag.item_key.in_(stale))
        )
        if model is Track:  # (its sound analysis came from that server too)
            await db.execute(
                delete(TrackAnalysis).where(
                    TrackAnalysis.library_id == sid, TrackAnalysis.item_key.in_(stale)
                )
            )
        await db.execute(
            delete(UserItemState).where(
                UserItemState.library_id == sid,
                UserItemState.item_key.in_(stale),
                UserItemState.user_rating.is_(None),
                UserItemState.view_count == 0,
                UserItemState.skip_count == 0,
            )
        )
        await db.execute(delete(model).where(*gone))
    # The section, for those with something in it.
    section = insert(LibrarySection).values(library_id=sid, section_key=SECTION, title=TITLE)
    await db.execute(section.on_conflict_do_nothing())
    having = set(
        await db.scalars(select(PeerShare.user_id).where(PeerShare.accepted_at.is_not(None)))
    )
    for conn in await db.scalars(
        select(LibraryConnection).where(LibraryConnection.library_id == sid)
    ):
        if conn.user_id not in having:
            conn.without_shared = False  # (nothing to leave out: the next one shared shows)
        if conn.shared_peer_id is not None and conn.shared_peer_id not in await friends(
            db, conn.user_id
        ):
            conn.shared_peer_id = None  # (that friend's gone: everything again)
        if conn.my_library_on and conn.user_id in having:
            conn.without_shared = True  # (My library never has a friend's music in it)
        keys = _keys(conn, conn.user_id in having and not conn.without_shared)
        if keys != list(conn.music_section_keys):
            conn.music_section_keys = keys
    # Catalogues nobody here has any more.
    await db.execute(
        delete(PeerLibrary).where(PeerLibrary.peer_id.not_in(select(PeerShare.peer_id)))
    )
    await db.flush()


# --- the catalogue --------------------------------------------------------------------------


async def _all(
    http: httpx.AsyncClient, me: OurKey, peer: Peer, person: str, kind: str, shape: Any
) -> list[Any]:
    out: list[Any] = []
    after = 0
    while True:
        said = await _get(
            http, me, peer, "/federation/catalogue", f"kind={kind}&after={after}", person
        )
        try:
            items = [shape.model_validate(item) for item in said["items"]]
        except (ValidationError, KeyError, TypeError) as exc:
            raise PairingError(f"{peer.name} gave a catalogue that can't be read.") from exc
        if not items:
            return out
        if items[0].key <= after or len(out) + len(items) > MOST_ITEMS:
            raise PairingError(f"{peer.name} gave a catalogue that can't be read.")
        out.extend(items)
        after = max(item.key for item in items)


async def _sections(db: AsyncSession, model: Any, sid: int, keys: list[int]) -> dict[int, str]:
    out: dict[int, str] = {}
    for start in range(0, len(keys), CHUNK * 5):
        out.update(
            dict(
                (
                    await db.execute(
                        select(model.item_key, model.section_key).where(
                            model.library_id == sid,
                            model.item_key.in_(keys[start : start + CHUNK * 5]),
                        )
                    )
                ).all()
            )
        )
    return out


async def sync(
    db: AsyncSession,
    http: httpx.AsyncClient,
    me: OurKey,
    peer: Peer,
    own: Library,
    person: str,
) -> dict[str, int]:
    """Fetch a paired server's catalogue (on `person`'s behalf: one of ours it's shared
    with) and make our copy match it. Commits. Returns the counts."""
    started = utcnow()
    took = time.monotonic()
    artists: list[_ArtistIn] = await _all(http, me, peer, person, "artist", _ArtistIn)
    albums: list[_AlbumIn] = await _all(http, me, peer, person, "album", _AlbumIn)
    tracks: list[_TrackIn] = await _all(http, me, peer, person, "track", _TrackIn)
    sid, pid = own.id, peer.id

    # Our keys for their items, by identity: the item we have, or a new one.
    artist_keys = await own_library._keys(
        db, sid, "artist", list(dict.fromkeys(a.identity for a in artists))
    )
    album_keys = await own_library._keys(
        db, sid, "album", list(dict.fromkeys(a.identity for a in albums))
    )
    track_keys = await own_library._keys(
        db, sid, "track", list(dict.fromkeys(t.identity for t in tracks))
    )
    artist_of = {a.key: a for a in artists}
    album_of = {a.key: a for a in albums}
    # (An album or a track whose artist or album wasn't listed is left out.)
    albums = [a for a in albums if a.artist in artist_of]
    tracks = [t for t in tracks if t.album in album_of and t.artist in artist_of]

    ours_artists = await _sections(db, Artist, sid, list(artist_keys.values()))
    ours_albums = await _sections(db, Album, sid, list(album_keys.values()))
    ours_tracks = await _sections(db, Track, sid, list(track_keys.values()))

    def theirs(have: dict[int, str], key: int) -> bool:
        """Whether the row is ours to write: new, or one a paired server gave."""
        return have.get(key, SECTION) in FRIENDS

    def common(key: int, item: _Item) -> dict[str, Any]:
        return {
            "library_id": sid,
            "item_key": key,
            "section_key": SECTION,
            "mbid": item.mbid,
            "title": item.title,
            "added_at": item.added_at or started,
            "last_seen_at": started,
            "thumb": picture(pid, item.picture) if item.picture else None,
        }

    artist_rows = {
        artist_keys[a.identity]: common(artist_keys[a.identity], a)
        | {"name_key": normalise_artist(a.title)}
        for a in artists
        if theirs(ours_artists, artist_keys[a.identity])
    }
    album_rows = {
        album_keys[a.identity]: common(album_keys[a.identity], a)
        | {
            "artist_item_key": artist_keys[artist_of[a.artist].identity],
            "year": a.year,
            "released": a.released,
            "studio": a.label,
            "track_count": a.tracks,
            "title_norm": normalise_title(a.title),
        }
        for a in albums
        if theirs(ours_albums, album_keys[a.identity])
    }
    track_rows: dict[int, dict[str, Any]] = {}
    doubles = 0
    for t in tracks:
        key = track_keys[t.identity]
        if not theirs(ours_tracks, key):
            doubles += 1
            continue
        album_artist = artist_of[t.artist].title
        track_rows[key] = common(key, t) | {
            "album_item_key": album_keys[album_of[t.album].identity],
            "artist_item_key": artist_keys[artist_of[t.artist].identity],
            "disc": t.disc,
            "number": t.number,
            "duration_ms": t.duration_ms,
            "original_title": t.track_artist,
            "title_norm": normalise_title(t.title),
            "title_core": core_title(t.title),
            "artist_key": normalise_artist(t.track_artist or album_artist),
            "file_path": None,
            "part_key": None,
            "file_size": None,
        }
        if track_rows[key]["thumb"] is None:
            cover = album_of[t.album].picture
            track_rows[key]["thumb"] = picture(pid, cover) if cover else None
    for model, rows in (
        (Artist, list(artist_rows.values())),
        (Album, list(album_rows.values())),
        (Track, list(track_rows.values())),
    ):
        for start in range(0, len(rows), CHUNK):
            await upsert_items(db, model, rows[start : start + CHUNK])
    await own_library._genres(
        db,
        sid,
        {
            artist_keys[a.identity]: set(a.genres)
            for a in artists
            if artist_keys[a.identity] in artist_rows
        }
        | {
            album_keys[a.identity]: set(a.genres)
            for a in albums
            if album_keys[a.identity] in album_rows
        },
    )

    # Which of our items this server has (all it listed: a track we have ourselves too, so
    # that it's known as a double), and those it no longer has.
    sources = (
        [(artist_keys[a.identity], "artist", a.key, None) for a in artists]
        + [(album_keys[a.identity], "album", a.key, None) for a in albums]
        + [(track_keys[t.identity], "track", t.key, t.suffix) for t in tracks]
    )
    seen: set[int] = set()
    values = []
    for key, kind, remote, suffix in sources:
        if key in seen:  # (two of theirs with one identity: the first stands for it)
            continue
        seen.add(key)
        values.append(
            {
                "library_id": sid,
                "item_key": key,
                "peer_id": pid,
                "kind": kind,
                "remote_key": remote,
                "suffix": suffix,
                "seen_at": started,
            }
        )
    for start in range(0, len(values), CHUNK * 2):
        stmt = insert(SharedItem).values(values[start : start + CHUNK * 2])
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["library_id", "item_key", "peer_id"],
                set_={
                    "kind": stmt.excluded.kind,
                    "remote_key": stmt.excluded.remote_key,
                    "suffix": stmt.excluded.suffix,
                    "seen_at": stmt.excluded.seen_at,
                },
            )
        )
    await db.execute(
        delete(SharedItem).where(SharedItem.peer_id == pid, SharedItem.seen_at < started)
    )
    library = await db.get(PeerLibrary, pid)
    if library is not None:
        library.artists, library.albums = len(artists), len(albums)
        library.tracks, library.doubles = len(tracks), doubles
        library.synced_version, library.synced_at = library.version, started
        library.problem = None
    await settle(db)
    await db.commit()
    log.info(
        "%s's library: %s artists, %s albums, %s tracks (%s we have ourselves), in %.1f s",
        peer.name, len(artists), len(albums), len(tracks), doubles, time.monotonic() - took,
    )  # fmt: skip
    return {
        "artists": len(artists),
        "albums": len(albums),
        "tracks": len(tracks),
        "doubles": doubles,
    }


async def refresh(
    db: AsyncSession,
    http: httpx.AsyncClient,
    me: OurKey,
    peer: Peer,
    *,
    always: bool = False,
    data_dir: Path | None = None,
) -> dict[str, int] | None:
    """One paired server, brought up to date: who it's shared with, then its catalogue if
    someone here has accepted it and it has changed (or `always`), then its tracks' sound
    analysis (with `data_dir`: where the numbers are kept; asked for each time, since tracks
    go on being analysed without the library changing). Commits. None: no catalogue was
    fetched."""
    peer_id, name = peer.id, peer.name
    try:
        await offers(db, http, me, peer)
        await db.commit()
        person = await db.scalar(
            select(User.username)
            .join(PeerShare, PeerShare.user_id == User.id)
            .where(PeerShare.peer_id == peer.id, PeerShare.accepted_at.is_not(None))
            .order_by(PeerShare.accepted_at)
        )
        library = await db.get(PeerLibrary, peer.id)
        own = await own_library.find(db)
        if person is None or library is None or own is None:
            return None
        done = None
        if always or library.version != library.synced_version:
            done = await sync(db, http, me, peer, own, person)
        if data_dir is not None:
            from humpback.federation import analysis

            try:
                await analysis.fetch(db, http, me, peer, own, person, data_dir)
            except PairingError as exc:
                # (The library itself is fine: what's been fetched stays, the rest is asked
                # for again at the next look.)
                await db.rollback()
                log.info("%s's analysis: %s", name, exc)
        return done
    except PairingError as exc:
        await db.rollback()
        library = await db.get(PeerLibrary, peer_id)
        if library is not None:
            library.problem = str(exc)
            library.checked_at = utcnow()
            await db.commit()
        log.info("%s's shared library: %s", name, exc)
        return None


# --- playing --------------------------------------------------------------------------------


async def source(
    db: AsyncSession, user_id: int, library_id: int, item_key: int
) -> tuple[Peer, SharedItem] | None:
    """Where a track with no file here is played from, for this person: a paired server
    that has it and shares its library with them."""
    found = (
        await db.execute(
            select(Peer, SharedItem)
            .join(SharedItem, SharedItem.peer_id == Peer.id)
            .join(PeerShare, PeerShare.peer_id == Peer.id)
            .where(
                SharedItem.library_id == library_id,
                SharedItem.item_key == item_key,
                SharedItem.kind == "track",
                PeerShare.user_id == user_id,
                PeerShare.accepted_at.is_not(None),
            )
            .order_by(Peer.id)
        )
    ).first()
    return (found[0], found[1]) if found else None


# Links not long given out, to hand out again: a player asks for a track many times over
# (in ranges, as it seeks). In this process only.
_links: dict[tuple[int, str, int, str | None], tuple[str, float]] = {}
_LINK_KEPT = 600.0


async def link(
    http: httpx.AsyncClient,
    me: OurKey,
    peer: Peer,
    person: str,
    remote_key: int,
    target: str | None,
) -> tuple[str, bool]:
    """The address `person` plays the track from, on the paired server (PairingError: why
    not), and whether it was asked for just now (a player asks for a track many times over:
    the first is the play)."""
    known = (peer.id, person.lower(), remote_key, target)
    now = time.monotonic()
    for key in [k for k, (_, until) in _links.items() if until < now]:
        del _links[key]
    if known in _links:
        return _links[known][0], False
    try:
        got = await pairing.ask(
            http,
            me,
            peer,
            "POST",
            "/federation/stream",
            payload={"track": remote_key, "target": target},
            person=person,
        )
    except httpx.HTTPError as exc:
        raise PairingError(f"{peer.name} couldn't be reached.") from exc
    token = None
    if got.status_code == 200:
        try:
            token = got.json().get("token")
        except ValueError, AttributeError:
            token = None
    if not isinstance(token, str) or not _TOKEN.match(token):
        raise PairingError(_said(got) or f"{peer.name} answered {got.status_code}.")
    address = f"{peer.address}/federation/play/{token}"
    _links[known] = (address, now + _LINK_KEPT)
    return address, True


def forget_links(peer_id: int | None = None) -> None:
    for key in [k for k in _links if peer_id is None or k[0] == peer_id]:
        del _links[key]


async def fetch_picture(http: httpx.AsyncClient, me: OurKey, peer: Peer, sha1: str) -> bytes:
    """A picture of a shared item, from the paired server that has it."""
    headers = signing.sign(
        me.private, me.id, method="GET", path=f"/federation/picture/{sha1}", to=peer.key_id
    )
    try:
        got = await http.get(
            f"{peer.address}/federation/picture/{sha1}",
            headers=headers,
            timeout=pairing.TIMEOUT * 2,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        raise PairingError(f"{peer.name} couldn't be reached.") from exc
    if got.status_code != 200 or len(got.content) > 40 * 1024 * 1024:
        raise PairingError(f"{peer.name} has no such picture.")
    return got.content
