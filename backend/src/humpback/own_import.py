"""Bringing over what people have on a Plex library to the library of Humpback's own: the
one-off step from Plex to standing alone.

Both libraries are in the same tables, so nothing is asked of Plex: the last sync's mirror is
read. A track here is the Plex track with the same file (where the music folder was for Plex
is worked out from the files: `prefixes`), or failing that the one track with the same
artist, album and title. Albums and artists follow their tracks.

For each person with both libraries, what they had there comes here: the rating (unless
they've rated it here since), the play and skip counts (the higher of the two) and when it
was last played. Nothing is taken away, here or there, so it can be run again: after a sync
of Plex, or once more files have been read.

The plays themselves need no bringing over: the listening history is one for all sources,
and matches whichever library has the track.

Playlists are the one thing asked of Plex itself, since they're kept there and not in the
mirror: each person's audio playlists are read with their own connection, and made here with
the tracks that are here too, in the same order. One whose name the person already has here
is left alone, so this too can be run again. Someone whose Plex can't be reached is skipped.

Radio stations people made for the Plex library come over as well: the same station on
this library, with what it plays from (an artist, an album, a track) and what it leaves out
(artists, genres, styles, moods) pointed at the same things here. One that plays from
something that isn't here, or from one of Humpback's playlists (those are each library's
own), is left behind; so is one whose name the person already has here. The ready-made
stations aren't copied: every library gets its own.

Each artist's similar artists come over as Plex has them in the mirror (the names it
lists), for the artists that are here too.

What Plex knew about the music comes over too (`about_from_plex`,
`popularity_from_plex`): how popular each track is, each album's and
artist's styles and moods, the artists' countries, what kind of release an album is, the
artists' biographies and the albums' reviews, and (`facts_from_plex`) when everything was
added to the library, each album's record label (where the tags have none) and its critic
rating. The files' tags hold
neither, so the styles and moods are added to the library's own and left alone when the
folder is read again, and the kinds are kept in `brought_release_types` and put on wherever
no lookup has given one (humpback.take_in).

Artists' pictures come over too, afterwards (the worker's `bring_plex_pictures`, since it's a
request or two to Plex for every artist): the artist's own picture and the large one behind
their page. They're kept with Humpback's data, by their SHA-1 like every other picture, and
which artist has which is in `own_artist_pictures`, so reading the music folder again keeps
them. An artist.jpg in the folder comes first.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import logging
from collections import Counter
from typing import Any

import httpx
from sqlalchemy import and_, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_playlists
from humpback.config import Settings
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import (
    Album,
    Artist,
    BroughtFact,
    BroughtReleaseType,
    ItemTag,
    Library,
    LibraryConnection,
    OwnArtistPicture,
    OwnPlaylist,
    RadioStation,
    SimilarArtist,
    Tag,
    Track,
    UserItemState,
)
from humpback.errors import LibraryError
from humpback.library_client import thumb as thumb_of
from humpback.plex.server import client_for
from humpback.security.crypto import DecryptionError
from humpback.sync.parse import normalise_title
from humpback.sync.popularity import recompute_popularity
from humpback.tags.pictures import PictureError, keep_cover, prepare, thumbnail

PLAYLIST_PX = 1000  # a playlist's picture, as it's brought over

log = logging.getLogger(__name__)

CHUNK = 20000
_RATINGS = """
        user_rating = COALESCE(o.user_rating, p.user_rating),
        last_rated_at = CASE WHEN o.user_rating IS NULL THEN p.last_rated_at
                             ELSE o.last_rated_at END"""
_PLAYS = """
        view_count = GREATEST(o.view_count, p.view_count),
        skip_count = GREATEST(o.skip_count, p.skip_count),
        last_viewed_at = GREATEST(o.last_viewed_at, p.last_viewed_at)"""


def _copy(ratings: bool, plays: bool, *, mine: bool = False) -> Any:
    """Bring the ratings, the play counts, or both, of the tracks paired: everyone's, or
    (`mine`) one person's, `:user`."""
    sets = ",".join(part for part, wanted in ((_RATINGS, ratings), (_PLAYS, plays)) if wanted)
    has = " OR ".join(
        part
        for part, wanted in (
            ("p.user_rating IS NOT NULL", ratings),
            ("p.view_count > 0 OR p.skip_count > 0", plays),
        )
        if wanted
    )
    return text(
        f"""
    UPDATE user_item_state o SET{sets}
    FROM unnest(CAST(:theirs AS bigint[]), CAST(:ours AS bigint[])) AS m(theirs, ours)
    JOIN user_item_state p ON p.library_id = :plex AND p.item_key = m.theirs
    WHERE o.library_id = :own AND o.item_key = m.ours AND o.user_id = p.user_id
      AND ({has}){" AND p.user_id = :user" if mine else ""}
    """
    )


async def _tracks(db: AsyncSession, library_id: int) -> list[Any]:
    rows = await db.execute(
        select(
            Track.item_key,
            Track.file_path,
            Track.artist_key,
            Track.title_norm,
            Album.title,
            Track.album_item_key,
            Track.artist_item_key,
        )
        .outerjoin(
            Album,
            and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
        )
        .where(Track.library_id == library_id)
    )
    return list(rows.all())


def _named(row: Any) -> tuple[str, str, str]:
    return (row[2] or "", normalise_title(row[4] or ""), row[3] or "")


# How much of a file's path has to be the same for it to be the same file: the last
# folders and the file's name (artist/album/track, as music folders are laid out).
TAIL = 3


def _tail(path: str) -> str:
    return "/".join(path.replace("\\", "/").split("/")[-TAIL:])


def prefixes(theirs: list[Any], ours: list[Any]) -> tuple[str | None, str | None]:
    """Where the music folder was there, and where it is here: worked out from files whose
    last folders and names are the same on both sides (the pair most of them agree on)."""
    here: dict[str, str | None] = {}
    for row in ours:
        if row[1]:
            tail = _tail(row[1])
            here[tail] = None if tail in here else row[1]  # (said twice: can't be told)
    seen: Counter[tuple[str, str]] = Counter()
    for row in theirs:
        mine = here.get(_tail(row[1])) if row[1] else None
        if not mine:
            continue
        a, b = row[1].replace("\\", "/").split("/"), mine.split("/")
        same = 0
        while same < min(len(a), len(b)) and a[-1 - same] == b[-1 - same]:
            same += 1
        seen["/".join(a[: len(a) - same]), "/".join(b[: len(b) - same])] += 1
        if sum(seen.values()) >= 2000:
            break
    if not seen:
        return None, None
    (there, mine_), _ = seen.most_common(1)[0]
    return there or "/", mine_ or "/"


def pair(plex: Library, theirs: list[Any], ours: list[Any]) -> dict[int, int]:
    """Plex's track → ours: by the file, else by the names where that's one track on each
    side. Where the music folder was for Plex, and where it is here, is the server's folder
    mapping when it has one, else worked out from the files (`prefixes`)."""
    by_path = {row[1]: row[0] for row in ours if row[1]}
    there, here = plex.library_path_prefix, plex.local_path_prefix
    if not (there and here):
        there, here = prefixes(theirs, ours)
    pairs: dict[int, int] = {}
    for row in theirs:
        path = row[1]
        if path and there and here and path.startswith(there.rstrip("/") + "/"):
            path = here.rstrip("/") + path[len(there.rstrip("/")) :]
        if path in by_path:
            pairs[row[0]] = by_path[path]
    taken = set(pairs.values())
    names_here = Counter(_named(row) for row in ours)
    names_there = Counter(_named(row) for row in theirs)
    by_name = {_named(row): row[0] for row in ours if row[0] not in taken}
    for row in theirs:
        name = _named(row)
        if row[0] in pairs or not all(name) or names_here[name] != 1 or names_there[name] != 1:
            continue
        if name in by_name:
            pairs[row[0]] = by_name[name]
    return pairs


def _parents(
    pairs: dict[int, int], theirs: list[Any], ours: list[Any], column: int
) -> dict[int, int]:
    """Plex's album (or artist) → ours: the one most of its paired tracks are on."""
    ours_of = {row[0]: row[column] for row in ours}
    votes: dict[int, Counter[int]] = {}
    for row in theirs:
        mine = ours_of.get(pairs.get(row[0], -1))
        if row[column] is not None and mine is not None:
            votes.setdefault(row[column], Counter())[mine] += 1
    return {parent: counted.most_common(1)[0][0] for parent, counted in votes.items()}


async def from_plex(
    db: AsyncSession,
    own: Library,
    plex: Library,
    *,
    ratings: bool = True,
    plays: bool = True,
    user_id: int | None = None,
) -> tuple[dict[str, int], dict[int, int], dict[int, int]]:
    """Bring over what people have on `plex`'s library: their ratings, their play counts, or
    both (neither: only the pairing is worked out). `user_id`: one person's only. Returns how
    much matched and how many
    ratings and play counts came over; which track there is which here (for the playlists);
    and the same for every item, albums and artists too (for the stations). The caller
    commits."""
    theirs, ours = await _tracks(db, plex.id), await _tracks(db, own.id)
    tracks = pair(plex, theirs, ours)
    matched = {
        **tracks,
        **_parents(tracks, theirs, ours, 5),
        **_parents(tracks, theirs, ours, 6),
    }
    before = await _carried(db, own.id, user_id)
    keys = list(matched.items())
    if not (ratings or plays):
        keys = []
    copy = _copy(ratings or not plays, plays, mine=user_id is not None)
    who = {} if user_id is None else {"user": user_id}
    for start in range(0, len(keys), CHUNK):
        part = keys[start : start + CHUNK]
        await db.execute(
            copy,
            {
                "theirs": [k for k, _ in part],
                "ours": [k for _, k in part],
                "plex": plex.id,
                "own": own.id,
                **who,
            },
        )
    after = await _carried(db, own.id, user_id)
    counts = {
        "tracks": len(theirs),
        "matched": len(tracks),
        "ratings": after[0] - before[0],
        "played": after[1] - before[1],
    }
    return counts, tracks, matched


async def unpaired(db: AsyncSession, own: Library, plex: Library) -> list[dict[str, Any]]:
    """Plex's tracks with no track here (as `pair` has it now): the artist, the album, the
    title and the file as Plex names them, in the files' order."""
    theirs, ours = await _tracks(db, plex.id), await _tracks(db, own.id)
    pairs = pair(plex, theirs, ours)
    left = [row[0] for row in theirs if row[0] not in pairs]
    if not left:
        return []
    out: list[dict[str, Any]] = []
    for start in range(0, len(left), CHUNK):
        rows = await db.execute(
            select(Artist.title, Album.title, Track.title, Track.file_path)
            .outerjoin(
                Album,
                and_(Album.library_id == Track.library_id, Album.item_key == Track.album_item_key),
            )
            .outerjoin(
                Artist,
                and_(
                    Artist.library_id == Track.library_id,
                    Artist.item_key == Track.artist_item_key,
                ),
            )
            .where(Track.library_id == plex.id, Track.item_key.in_(left[start : start + CHUNK]))
        )
        out += [
            {"artist": artist, "album": album, "title": title, "path": path}
            for artist, album, title, path in rows
        ]
    out.sort(key=lambda r: (r["path"] or "", r["artist"] or "", r["album"] or "", r["title"]))
    return out


async def _playlist_picture(
    db: AsyncSession,
    settings: Settings,
    client: Any,
    own: Library,
    user_id: int,
    key: int,
    playlist: dict[str, Any],
) -> bool:
    """A Plex playlist's picture, kept as the one here's: the one chosen for it in Plex, else
    the one Plex made of its covers. Whether there was one (none is no reason to stop)."""
    path = str(playlist.get("thumb") or playlist.get("composite") or "")
    if not path:
        return False
    try:
        data, _ = await client.photo(path, PLAYLIST_PX)
        jpeg = await asyncio.to_thread(prepare, data, PLAYLIST_PX, 2_000_000)
    except (LibraryError, httpx.HTTPError, PictureError) as exc:
        log.info("no picture for playlist %s from Plex: %s", key, exc)
        return False
    file = own_playlists.poster_path(settings.data_dir, key)
    await asyncio.to_thread(file.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(file.write_bytes, jpeg)
    await own_playlists.pictured(db, own.id, user_id, key)
    return True


async def playlists_from_plex(
    db: AsyncSession,
    settings: Settings,
    http: httpx.AsyncClient,
    own: Library,
    plex: Library,
    tracks: dict[int, int],
) -> int:
    """Each person's Plex playlists, made here from the tracks that are here too (`tracks`:
    Plex's track → ours). Returns how many were made. The caller commits."""
    here = set(
        await db.scalars(
            select(LibraryConnection.user_id).where(LibraryConnection.library_id == own.id)
        )
    )
    theirs = await db.scalars(
        select(LibraryConnection).where(
            LibraryConnection.library_id == plex.id, LibraryConnection.connection_kind != "own"
        )
    )
    made = 0
    for conn in list(theirs):
        if conn.user_id not in here:
            continue
        # (Title → the playlist here, and whether it has a picture.)
        have = {
            title.casefold(): (key, pictured is not None)
            for title, key, pictured in await db.execute(
                select(OwnPlaylist.title, OwnPlaylist.id, OwnPlaylist.pictured_at).where(
                    OwnPlaylist.library_id == own.id, OwnPlaylist.user_id == conn.user_id
                )
            )
        }
        try:
            client = client_for(settings, http, conn)
            for playlist in await client.audio_playlists():
                title = str(playlist.get("title") or "").strip()
                if not title:
                    continue
                if here_already := have.get(title[:200].casefold()):
                    # (One that came before pictures did: it gets its picture now.)
                    if not here_already[1]:
                        await _playlist_picture(
                            db, settings, client, own, conn.user_id, here_already[0], playlist
                        )
                    continue
                keys = await client.playlist_item_keys(int(playlist["ratingKey"]))
                ours = [tracks[k] for k in keys if k in tracks]
                if not ours:
                    continue
                key = await own_playlists.create(db, own.id, conn.user_id, title, ours)
                summary = str(playlist.get("summary") or "").strip()
                if summary:
                    await own_playlists.rename(db, own.id, conn.user_id, key, title, summary)
                pictured = await _playlist_picture(
                    db, settings, client, own, conn.user_id, key, playlist
                )
                have[title[:200].casefold()] = (key, pictured)
                made += 1
        except (LibraryError, httpx.HTTPError, DecryptionError, KeyError, ValueError) as exc:
            log.warning("playlists of user %s not read from Plex: %s", conn.user_id, exc)
    return made


async def stations_from_plex(
    db: AsyncSession, own: Library, plex: Library, matched: dict[int, int]
) -> int:
    """Each person's own radio stations on the Plex library, made on this one (`matched`:
    an item's key there → its key here). Returns how many were made. The caller commits."""
    tags = {
        (kind, name.casefold()): tag_id
        for tag_id, kind, name in await db.execute(
            select(Tag.id, Tag.kind, Tag.name).where(Tag.library_id == own.id)
        )
    }
    mine = {
        conn.user_id: conn
        for conn in await db.scalars(
            select(LibraryConnection).where(LibraryConnection.library_id == own.id)
        )
    }
    theirs = await db.execute(
        select(RadioStation, LibraryConnection.user_id)
        .join(LibraryConnection, LibraryConnection.id == RadioStation.connection_id)
        .where(LibraryConnection.library_id == plex.id, RadioStation.ready_made.is_(None))
        .order_by(RadioStation.position, RadioStation.id)
    )
    have: dict[int, set[str]] = {}
    last: dict[int, int] = {}
    made = 0
    for station, user_id in theirs.all():
        conn = mine.get(user_id)
        if conn is None:
            continue
        if user_id not in have:
            rows = (
                await db.execute(
                    select(RadioStation.name, RadioStation.position).where(
                        RadioStation.connection_id == conn.id
                    )
                )
            ).all()
            have[user_id] = {name.casefold() for name, _ in rows}
            last[user_id] = max((position for _, position in rows), default=-1)
        if station.name.casefold() in have[user_id]:
            continue
        spec = dict(station.spec)
        source = dict(spec.get("source") or {})
        if source.get("kind") in ("artist", "album", "song"):
            here = matched.get(int(source.get("ref") or 0))
            if here is None:
                continue
            source["ref"] = here
        elif source.get("kind") == "playlist":
            continue
        left_out = []
        for item in spec.get("left_out") or []:
            if item.get("kind") == "artist":
                key = matched.get(int(item.get("key") or 0))
            else:
                key = tags.get((item.get("kind"), str(item.get("name") or "").casefold()))
            if key is not None:
                left_out.append({**item, "key": key})
        last[user_id] += 1
        db.add(
            RadioStation(
                connection_id=conn.id,
                name=station.name,
                picture=station.picture,
                picture_colours=station.picture_colours,
                spec={**spec, "source": source, "left_out": left_out},
                rules=dict(station.rules),
                position=last[user_id],
            )
        )
        have[user_id].add(station.name.casefold())
        made += 1
    return made


async def similar_from_plex(
    db: AsyncSession, own: Library, plex: Library, matched: dict[int, int]
) -> int:
    """Each artist's similar artists as Plex has them (the last sync's), for the artists that
    are here too: every name Plex lists, whether that artist is in this library or not (one
    that is links to it). An artist here is the one its tracks were paired with, else the
    one of the same name. What an artist had here is replaced. Returns how many artists got
    theirs."""
    named = {
        title.casefold(): key
        for key, title in await db.execute(
            select(Artist.item_key, Artist.title)
            .where(Artist.library_id == own.id)
            .order_by(Artist.item_key.desc())
        )
    }
    mine = set(named.values())
    by_name = {
        key: named[title.casefold()]
        for key, title in await db.execute(
            select(Artist.item_key, Artist.title).where(Artist.library_id == plex.id)
        )
        if title.casefold() in named
    }
    matched = by_name | {k: v for k, v in matched.items() if v in mine}
    rows = await db.execute(
        select(SimilarArtist.artist_item_key, SimilarArtist.name)
        .where(SimilarArtist.library_id == plex.id)
        .order_by(SimilarArtist.artist_item_key, SimilarArtist.position)
    )
    names: dict[int, list[str]] = {}
    for theirs, name in rows:
        ours = matched.get(theirs)
        if ours in mine and name not in names.setdefault(ours, []):
            names[ours].append(name)
    keys = sorted(names)
    for start in range(0, len(keys), CHUNK):
        part = keys[start : start + CHUNK]
        await db.execute(
            delete(SimilarArtist).where(
                SimilarArtist.library_id == own.id, SimilarArtist.artist_item_key.in_(part)
            )
        )
        new = [
            {"library_id": own.id, "artist_item_key": key, "position": at, "name": name}
            for key in part
            for at, name in enumerate(names[key])
        ]
        for some in range(0, len(new), 5000):
            await db.execute(insert(SimilarArtist).values(new[some : some + 5000]))
    # (Plex's own, from now on: not what the open network agreed on.)
    from humpback.federation import said

    await said.ours_now(db, own.id, said.SIMILAR, keys)
    return len(keys)


async def about_from_plex(
    db: AsyncSession, own: Library, plex: Library, matched: dict[int, int]
) -> int:
    """What Plex knew about the music, for the albums and artists that are here too (the
    last sync's, nothing is asked of Plex): their styles and moods and the artists'
    countries, added to what they have here, what kind of release each album is (Live,
    Compilation, EP…), kept apart (`brought_release_types`) and put on by humpback.take_in
    wherever no lookup has given a kind, and each artist's biography and album's review,
    where there's none here.
    Returns how many albums and artists got something. The caller commits, and has
    what's taken in applied again."""
    mine: set[int] = set()
    for model in (Album, Artist):
        mine |= set(await db.scalars(select(model.item_key).where(model.library_id == own.id)))
    got: set[int] = set()
    tags: dict[tuple[str, str], set[int]] = {}
    rows = await db.execute(
        select(ItemTag.item_key, Tag.kind, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .where(ItemTag.library_id == plex.id, Tag.kind.in_(("style", "mood", "country")))
    )
    for theirs, kind, name in rows:
        ours = matched.get(theirs)
        if ours in mine:
            tags.setdefault((kind, name), set()).add(ours)
    ids: dict[tuple[str, str], int] = {}
    named = sorted(tags)
    for start in range(0, len(named), 5000):
        values = insert(Tag).values(
            [
                {"library_id": own.id, "kind": kind, "name": name}
                for kind, name in named[start : start + 5000]
            ]
        )
        upsert = values.on_conflict_do_update(
            index_elements=["library_id", "kind", "name"], set_={"name": values.excluded.name}
        ).returning(Tag.kind, Tag.name, Tag.id)
        ids.update({(kind, name): id_ for kind, name, id_ in await db.execute(upsert)})
    links = [
        {"library_id": own.id, "item_key": key, "tag_id": ids[tag]}
        for tag, keys in tags.items()
        for key in sorted(keys)
    ]
    for start in range(0, len(links), 5000):
        await db.execute(
            insert(ItemTag).values(links[start : start + 5000]).on_conflict_do_nothing()
        )
    got |= {key for keys in tags.values() for key in keys}
    from humpback.federation import said

    for (kind, _), these in tags.items():
        if kind in ("style", "mood"):
            await said.ours_now(
                db, own.id, said.STYLES if kind == "style" else said.MOODS, sorted(these)
            )
    kinds: list[dict[str, Any]] = [
        {"library_id": own.id, "item_key": matched[theirs], "release_type": kind}
        for theirs, kind in await db.execute(
            select(Album.item_key, Album.release_type).where(
                Album.library_id == plex.id, Album.release_type != "Album"
            )
        )
        if matched.get(theirs) in mine
    ]
    # (Two of Plex's albums may be one here: one kind an album.)
    kinds = list({row["item_key"]: row for row in kinds}.values())
    for start in range(0, len(kinds), 5000):
        values = insert(BroughtReleaseType).values(kinds[start : start + 5000])
        await db.execute(
            values.on_conflict_do_update(
                index_elements=["library_id", "item_key"],
                set_={"release_type": values.excluded.release_type},
            )
        )
    got |= {int(row["item_key"]) for row in kinds}
    # Artists' biographies and albums' reviews, where there's none here.
    keys = [(theirs, ours) for theirs, ours in matched.items() if ours in mine]
    for table in ("albums", "artists"):
        for start in range(0, len(keys), CHUNK):
            part = keys[start : start + CHUNK]
            done = await db.execute(
                text(_TEXTS.format(table=table)),
                {
                    "theirs": [k for k, _ in part],
                    "ours": [k for _, k in part],
                    "plex": plex.id,
                    "own": own.id,
                },
            )
            got |= {int(row[0]) for row in done}
    return len(got)


_FACTS = text(
    """
    INSERT INTO brought_facts (library_id, item_key, added_at, label, critic_rating)
    SELECT :own, m.ours, min(p.added_at), max(p.label), max(p.critic_rating)
    FROM unnest(CAST(:theirs AS bigint[]), CAST(:ours AS bigint[])) AS m(theirs, ours)
    JOIN (
        SELECT item_key, added_at, NULL::text AS label, NULL::float AS critic_rating
          FROM artists WHERE library_id = :plex
        UNION ALL
        SELECT item_key, added_at, nullif(studio, ''), critic_rating
          FROM albums WHERE library_id = :plex
        UNION ALL
        SELECT item_key, added_at, NULL, NULL FROM tracks WHERE library_id = :plex
    ) p ON p.item_key = m.theirs
    GROUP BY m.ours
    HAVING min(p.added_at) IS NOT NULL OR max(p.label) IS NOT NULL
        OR max(p.critic_rating) IS NOT NULL
    ON CONFLICT (library_id, item_key) DO UPDATE SET
        added_at = COALESCE(excluded.added_at, brought_facts.added_at),
        label = COALESCE(excluded.label, brought_facts.label),
        critic_rating = COALESCE(excluded.critic_rating, brought_facts.critic_rating)
    """
)

# The brought facts put on the library's rows: the date added is Plex's (when it came into
# the library; the file's date is when the file was last written), the label only where
# the tags gave none, the critic rating as it is (nothing else gives one).
# (`table` is one of three names written here, never anything a person gave.)
_APPLY = """
    UPDATE {table} o SET added_at = b.added_at FROM brought_facts b
    WHERE o.library_id = :own AND b.library_id = :own AND b.item_key = o.item_key
      AND b.added_at IS NOT NULL AND o.added_at IS DISTINCT FROM b.added_at
"""
_APPLY_ALBUMS = text(
    """
    UPDATE albums o SET
        studio = COALESCE(nullif(o.studio, ''), b.label),
        critic_rating = COALESCE(b.critic_rating, o.critic_rating)
    FROM brought_facts b
    WHERE o.library_id = :own AND b.library_id = :own AND b.item_key = o.item_key
      AND (b.label IS NOT NULL OR b.critic_rating IS NOT NULL)
      AND (o.studio IS DISTINCT FROM COALESCE(nullif(o.studio, ''), b.label)
           OR o.critic_rating IS DISTINCT FROM COALESCE(b.critic_rating, o.critic_rating))
    """
)


async def apply_brought(db: AsyncSession, own_id: int) -> None:
    """What was brought over from Plex and is kept apart (`brought_facts`), put on the
    library's rows: after bringing it over, and after every read of the music folder
    (which makes the rows again from the files). The caller commits."""
    for table in ("artists", "albums", "tracks"):
        await db.execute(text(_APPLY.format(table=table)), {"own": own_id})
    await db.execute(_APPLY_ALBUMS, {"own": own_id})


async def facts_from_plex(
    db: AsyncSession, own: Library, plex: Library, matched: dict[int, int]
) -> int:
    """When each artist, album and track was added to Plex's library, and each album's
    record label and critic rating, for those that are here too (the last sync's). Two of
    Plex's items that are one here: the earlier date. Returns how many have something. The
    caller commits."""
    keys = list(matched.items())
    for start in range(0, len(keys), CHUNK):
        part = keys[start : start + CHUNK]
        await db.execute(
            _FACTS,
            {
                "theirs": [k for k, _ in part],
                "ours": [k for _, k in part],
                "plex": plex.id,
                "own": own.id,
            },
        )
    await apply_brought(db, own.id)
    return int(
        await db.scalar(
            select(func.count()).select_from(BroughtFact).where(BroughtFact.library_id == own.id)
        )
        or 0
    )


# (`table` is one of two names written here, never anything a person gave.)
_TEXTS = """
    UPDATE {table} o SET summary = p.summary
    FROM unnest(CAST(:theirs AS bigint[]), CAST(:ours AS bigint[])) AS m(theirs, ours)
    JOIN {table} p ON p.library_id = :plex AND p.item_key = m.theirs
    WHERE o.library_id = :own AND o.item_key = m.ours
      AND coalesce(p.summary, '') <> '' AND coalesce(o.summary, '') = ''
    RETURNING o.item_key
"""

_POPULARITY = text(
    """
    UPDATE tracks o SET popularity = p.popularity
    FROM unnest(CAST(:theirs AS bigint[]), CAST(:ours AS bigint[])) AS m(theirs, ours)
    JOIN tracks p ON p.library_id = :plex AND p.item_key = m.theirs
    WHERE o.library_id = :own AND o.item_key = m.ours
      AND p.popularity IS NOT NULL AND o.popularity IS DISTINCT FROM p.popularity
    """
)


async def popularity_from_plex(
    db: AsyncSession, own: Library, plex: Library, tracks: dict[int, int]
) -> int:
    """How popular Plex says each track is (Last.fm's listeners, as the last sync had
    them), for the tracks that are here too; the albums' and artists' are then worked out
    from their tracks, as they are for a Plex library (humpback.sync.popularity). The
    files hold no such number, so the library has none of its own, and reading the folder
    again leaves these alone. Returns how many tracks got one. The caller commits."""
    keys = list(tracks.items())
    got = 0
    for start in range(0, len(keys), CHUNK):
        part = keys[start : start + CHUNK]
        done = await db.execute(
            _POPULARITY,
            {
                "theirs": [k for k, _ in part],
                "ours": [k for _, k in part],
                "plex": plex.id,
                "own": own.id,
            },
        )
        got += max(0, getattr(done, "rowcount", 0) or 0)
    if got:
        await recompute_popularity(db, own.id)
    # (A number Plex has is this server's own from now on, whatever the network said.)
    from humpback.federation import said

    await said.ours_now(db, own.id, "popularity", [k for _, k in keys])
    return got


async def _carried(
    db: AsyncSession, library_id: int, user_id: int | None = None
) -> tuple[int, int]:
    """(ratings, items with plays) on the library: everyone's together, or one person's."""
    query = (
        select(text("count(user_rating)"), text("count(*) FILTER (WHERE view_count > 0)"))
        .select_from(UserItemState)
        .where(UserItemState.library_id == library_id)
    )
    if user_id is not None:
        query = query.where(UserItemState.user_id == user_id)
    row = (await db.execute(query)).one()
    return int(row[0]), int(row[1])


# --- artists' pictures ------------------------------------------------------------------

PORTRAIT_PX = 1500  # what Plex is asked for: the artist's picture…
BACKDROP_PX = 2000  # …and the large one behind their page
AT_ONCE = 4


IMPORT = "own_library.import"
"""The last time things were brought over from Plex: what came, and how the pictures are
doing. For the import's window, which can be left and come back to."""


async def remember(db: AsyncSession, plex: Library, came: dict[str, Any]) -> None:
    await put_instance_value(
        db,
        IMPORT,
        came
        | {
            "library_id": plex.id,
            "server_name": plex.name,
            "at": dt.datetime.now(dt.UTC).isoformat(),
            "pictures_fetched": 0,
            "pictures_done": not came.get("pictures"),
        },
    )


async def remembered(db: AsyncSession) -> dict[str, Any] | None:
    return await get_instance_value(db, IMPORT)


async def pictures_fetched(db: AsyncSession, plex_id: int, done: int) -> None:
    """The worker's done fetching: how many artists' pictures came."""
    last = await get_instance_value(db, IMPORT)
    if last and last.get("library_id") == plex_id:
        await put_instance_value(
            db, IMPORT, last | {"pictures_fetched": done, "pictures_done": True}
        )


async def pictures_to_bring(db: AsyncSession, own: Library, plex: Library) -> list[Any]:
    """The artists here whose pictures Plex has and we haven't brought yet: (our key, Plex's
    picture or None, Plex's large picture or None), only what's still to fetch."""
    theirs, ours = await _tracks(db, plex.id), await _tracks(db, own.id)
    artists = _parents(pair(plex, theirs, ours), theirs, ours, 6)
    there = {
        key: (thumb, art)
        for key, thumb, art in await db.execute(
            select(Artist.item_key, Artist.thumb, Artist.art).where(Artist.library_id == plex.id)
        )
    }
    have = {
        key: (thumb, art)
        for key, thumb, art in await db.execute(
            select(OwnArtistPicture.item_key, OwnArtistPicture.thumb, OwnArtistPicture.art).where(
                OwnArtistPicture.library_id == own.id
            )
        )
    }
    out: list[Any] = []
    taken: set[int] = set()
    for plex_key, own_key in sorted(artists.items()):
        thumb, art = there.get(plex_key, (None, None))
        had_thumb, had_art = have.get(own_key, (None, None))
        todo = (own_key, None if had_thumb else thumb, None if had_art else art)
        # (Two of Plex's artists that are one here: the first with anything is the one.)
        if own_key not in taken and (todo[1] or todo[2]):
            taken.add(own_key)
            out.append(todo)
    return out


async def pictures_from_plex(
    db: AsyncSession, settings: Settings, http: httpx.AsyncClient, own: Library, plex: Library
) -> int:
    """Bring over artists' pictures from Plex: each artist's own picture and the large one
    behind their page, for the artists that are here too. They're kept with Humpback's data
    (never in the music folder), and an artist.jpg in the folder still comes first unless
    Plex's were chosen to (own_library.plex_pictures_first). Only what
    hasn't been brought before is fetched, so it can be run again. How many artists got one."""
    from humpback import own_library

    owner = await db.scalar(
        select(LibraryConnection).where(
            LibraryConnection.library_id == plex.id, LibraryConnection.is_owner.is_(True)
        )
    ) or await db.scalar(select(LibraryConnection).where(LibraryConnection.library_id == plex.id))
    todo = await pictures_to_bring(db, own, plex)
    if owner is None or not todo:
        return 0
    try:
        client = client_for(settings, http, owner)
    except (LibraryError, DecryptionError) as exc:
        log.info("%s: its pictures can't be fetched (%s)", plex.name, exc)
        return 0
    px = await own_library.cover_px(db)
    plex_first = await own_library.plex_pictures_first(db)
    keeping = asyncio.Lock()

    async def fetch(path: str | None, size: int, keep_px: int) -> str | None:
        if not path:
            return None
        try:
            data, _ = await client.photo(path, size)
        except LibraryError, httpx.HTTPError:
            return None
        sha1 = hashlib.sha1(data, usedforsecurity=False).hexdigest()

        def keep() -> bool:
            try:
                thumbnail(settings.data_dir, data, sha1)
            except PictureError:
                return False
            return keep_cover(settings.data_dir, data, sha1, keep_px)

        # (One at a time: two artists can have the same picture, and so the same file.)
        async with keeping:
            return thumb_of(sha1) if await asyncio.to_thread(keep) else None

    done = 0
    for start in range(0, len(todo), AT_ONCE):
        part = todo[start : start + AT_ONCE]
        got = await asyncio.gather(
            *(fetch(thumb, PORTRAIT_PX, px) for _, thumb, _ in part),
            *(fetch(art, BACKDROP_PX, 0) for _, _, art in part),
        )
        for i, (key, _, _) in enumerate(part):
            thumb, art = got[i], got[len(part) + i]
            if not thumb and not art:
                continue
            done += 1
            row = insert(OwnArtistPicture).values(
                library_id=own.id, item_key=key, thumb=thumb, art=art
            )
            await db.execute(
                row.on_conflict_do_update(
                    index_elements=["library_id", "item_key"],
                    set_={
                        "thumb": func.coalesce(OwnArtistPicture.thumb, row.excluded.thumb),
                        "art": func.coalesce(OwnArtistPicture.art, row.excluded.art),
                    },
                )
            )
            # Shown at once (the next read of the folder keeps them: own_library.build).
            await db.execute(
                update(Artist)
                .where(Artist.library_id == own.id, Artist.item_key == key)
                .values(
                    thumb=func.coalesce(thumb, Artist.thumb)
                    if plex_first
                    else func.coalesce(Artist.thumb, thumb),
                    art=func.coalesce(Artist.art, art),
                )
            )
        await db.commit()
    return done
