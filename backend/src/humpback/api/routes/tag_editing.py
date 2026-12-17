"""Library → Edit → Tags: albums whose files need a look, and MusicBrainz's best match for
each (so several albums can be fixed in a row). Server owners only, like the other file
pages; the edits themselves go through the album endpoints in files.py, one edit per album.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased

from humpback import music_folders, musicbrainz
from humpback.api.deps import DbDep, HttpDep, UserDep
from humpback.api.routes.artwork import owner_connection
from humpback.api.routes.files import _mb_error, differences
from humpback.api.schemas import (
    AlbumIssues,
    AlbumIssuesPage,
    ArrivalsCheckedIn,
    ArrivalsOut,
    ArrivalToCheck,
    MbBestOut,
    MbReleaseSummary,
    SkipAlbumsIn,
)
from humpback.db.models import (
    Album,
    Artist,
    ItemTag,
    MediaFile,
    SkippedAlbum,
    Tag,
    TagArrival,
    Track,
)
from humpback.tags import arrivals, release_match

router = APIRouter(prefix="/api/libraries/{library_id}/files", tags=["files"])

Issue = Literal["any", "differs", "no_mbid", "missing", "errors", "all"]
# Tags every song should have; one missing is worth a look.
NEEDED = ("title", "artist", "album", "tracknumber")
ROWS_AT_A_TIME = 2000
# Albums of new arrivals listed to check at most.
ARRIVALS_SHOWN = 100
SOURCES = ("lidarr", "tags", "sound", "search")


@dataclass
class _Counts:
    files: int = 0
    differs: int = 0
    no_mbid: int = 0
    missing: int = 0
    errors: int = 0
    fields: set[str] = field(default_factory=set)

    def has(self, issue: Issue) -> bool:
        if issue == "all":
            return True
        if issue == "any":
            return bool(self.differs or self.no_mbid or self.missing or self.errors)
        return bool(getattr(self, issue))


@router.get("/albums", response_model=AlbumIssuesPage)
async def album_issues(
    library_id: int,
    db: DbDep,
    user: UserDep,
    issue: Issue = "any",
    q: str | None = Query(default=None, max_length=200),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    skipped_within: int = Query(
        default=0,
        ge=0,
        le=3650,
        description="Leave out albums you skipped in a MusicBrainz lookup this many days ago "
        "or less (0: show them).",
    ),
) -> AlbumIssuesPage:
    """Albums with scanned files, and what's off about them: files whose tags differ from
    Plex's metadata, without a MusicBrainz release ID, missing a title, artist, album or
    track number, or that couldn't be read. Sorted by artist, then year."""
    conn = await owner_connection(db, user, library_id)
    sections = conn.music_section_keys

    # Each album's genres in Plex, as the album page compares them.
    genres: dict[int, list[str]] = defaultdict(list)
    for key, name in await db.execute(
        select(ItemTag.item_key, Tag.name)
        .join(Tag, Tag.id == ItemTag.tag_id)
        .join(
            Album,
            (Album.library_id == ItemTag.library_id) & (Album.item_key == ItemTag.item_key),
        )
        .where(ItemTag.library_id == conn.library_id, Tag.kind == "genre")
    ):
        genres[key].append(name)

    albums = {
        a.item_key: a
        for a in await db.scalars(
            select(Album).where(
                Album.library_id == conn.library_id, Album.section_key.in_(sections)
            )
        )
    }
    artists = dict(
        (
            await db.execute(
                select(Artist.item_key, Artist.title).where(
                    Artist.library_id == conn.library_id, Artist.section_key.in_(sections)
                )
            )
        ).all()
    )

    counts: dict[int, _Counts] = defaultdict(_Counts)
    track_artist = aliased(Artist)
    # Every file's tags are compared with Plex's: read a few thousand at a time, so the web
    # app answers other requests in between (it took a second in one go for 100,000 files).
    rows = await db.stream(
        select(
            Track.album_item_key,
            Track.title,
            Track.number,
            Track.disc,
            Track.original_title,
            track_artist.title,
            MediaFile.tags,
            MediaFile.error,
        )
        .join(
            MediaFile,
            (MediaFile.library_id == Track.library_id) & (MediaFile.item_key == Track.item_key),
        )
        .outerjoin(
            track_artist,
            (track_artist.library_id == Track.library_id)
            & (track_artist.item_key == Track.artist_item_key),
        )
        .where(Track.library_id == conn.library_id, Track.section_key.in_(sections))
        .execution_options(yield_per=ROWS_AT_A_TIME)
    )
    async for some in rows.partitions():
        for album_key, title, number, disc, original, artist_name, tags, error in some:
            album = albums.get(album_key) if album_key is not None else None
            if album is None:
                continue
            c = counts[album.item_key]
            c.files += 1
            if error:
                c.errors += 1
                continue
            tags = tags or {}
            plex = {
                "title": title,
                "artist": original or artist_name,
                "album": album.title,
                "albumartist": artists.get(album.artist_item_key)
                if album.artist_item_key
                else None,
                "track": number,
                "disc": disc,
                "year": album.year,
                "genre": genres.get(album.item_key, []),
            }
            diff = differences(plex, tags)
            if diff:
                c.differs += 1
                c.fields.update(diff)
            if not tags.get("musicbrainz_albumid"):
                c.no_mbid += 1
            if any(not tags.get(f) for f in NEEDED):
                c.missing += 1

    skipped = dict(
        (
            await db.execute(
                select(SkippedAlbum.item_key, SkippedAlbum.skipped_at).where(
                    SkippedAlbum.user_id == user.id, SkippedAlbum.library_id == conn.library_id
                )
            )
        ).all()
    )
    since = dt.datetime.now(dt.UTC) - dt.timedelta(days=skipped_within)
    needle = (q or "").strip().lower()
    found = []
    skipped_hidden = 0
    for key, c in counts.items():
        album = albums[key]
        artist = artists.get(album.artist_item_key) if album.artist_item_key else None
        if needle and needle not in album.title.lower() and needle not in (artist or "").lower():
            continue
        if not c.has(issue):
            continue
        if skipped_within and (when := skipped.get(key)) is not None and when >= since:
            skipped_hidden += 1
            continue
        found.append((album, artist, c))
    found.sort(
        key=lambda x: ((x[1] or "").lower(), x[0].year or 9999, x[0].title.lower(), x[0].item_key)
    )

    not_in_plex = await db.scalar(
        select(func.count()).where(
            MediaFile.library_id == conn.library_id,
            MediaFile.item_key.is_(None),
            MediaFile.error.is_(None),
        )
    )
    totals = {
        name: sum(1 for c in counts.values() if c.has(name))
        for name in ("any", "differs", "no_mbid", "missing", "errors")
    }
    return AlbumIssuesPage(
        items=[
            AlbumIssues(
                item_key=album.item_key,
                title=album.title,
                year=album.year,
                thumb=album.thumb,
                artist_item_key=album.artist_item_key,
                artist_title=artist,
                files=c.files,
                differs=c.differs,
                differing_fields=sorted(c.fields),
                no_mbid=c.no_mbid,
                missing=c.missing,
                errors=c.errors,
                skipped_at=skipped.get(album.item_key),
            )
            for album, artist, c in found[offset : offset + limit]
        ],
        total=len(found),
        offset=offset,
        limit=limit,
        albums=len(counts),
        counts=totals,
        not_in_plex=not_in_plex or 0,
        skipped_hidden=skipped_hidden,
    )


# How sure a proposal must be to be accepted with the others ("a clear match").
@router.post("/albums/{album_key}/musicbrainz/best", response_model=MbBestOut)
async def best_release(
    library_id: int, album_key: int, db: DbDep, user: UserDep, http: HttpDep
) -> MbBestOut:
    """MusicBrainz's most likely release for an album's files, and whether it's a clear
    match: every file matched to a track of a release with as many tracks, found by the
    release ID already in the files, by sound (most files), or by a near-certain search.
    Nothing is written."""
    conn = await owner_connection(db, user, library_id)
    if await db.get(Album, (conn.library_id, album_key)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    try:
        best = await release_match.best(db, http, conn.library_id, album_key)
    except release_match.NoFiles as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No scanned files for this album (scan the folder first)."
        ) from exc
    except musicbrainz.MusicBrainzError as exc:
        raise _mb_error(exc) from exc
    return MbBestOut(
        release=(
            MbReleaseSummary.model_validate(best.release, from_attributes=True)
            if best.release
            else None
        ),
        source="tags" if best.source == "lidarr" else best.source,
        files=best.files,
        matched=best.matched,
        changes=best.changes,
        clear=best.clear,
        note=best.note,
    )


@router.post("/albums/skipped", status_code=status.HTTP_204_NO_CONTENT)
async def skip_albums(library_id: int, body: SkipAlbumsIn, db: DbDep, user: UserDep) -> Response:
    """Remember that you looked these albums up and skipped them (now), so the list can
    leave them out for a while."""
    conn = await owner_connection(db, user, library_id)
    now = dt.datetime.now(dt.UTC)
    stmt = insert(SkippedAlbum).values(
        [
            {"user_id": user.id, "library_id": conn.library_id, "item_key": k, "skipped_at": now}
            for k in sorted(set(body.album_keys))
        ]
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "library_id", "item_key"],
            set_={"skipped_at": stmt.excluded.skipped_at},
        )
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/albums/skipped/{album_key}", status_code=status.HTTP_204_NO_CONTENT)
async def unskip_album(library_id: int, album_key: int, db: DbDep, user: UserDep) -> Response:
    """Forget that you skipped an album: it's listed again."""
    conn = await owner_connection(db, user, library_id)
    await db.execute(
        delete(SkippedAlbum).where(
            SkippedAlbum.user_id == user.id,
            SkippedAlbum.library_id == conn.library_id,
            SkippedAlbum.item_key == album_key,
        )
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- new arrivals (humpback.tags.arrivals) ------------------------------------------------------


@router.get("/arrivals", response_model=ArrivalsOut)
async def new_arrivals(library_id: int, db: DbDep, user: UserDep) -> ArrivalsOut:
    """What's arrived in the folders whose arrivals are tagged: how many files are waiting,
    how many were tagged lately, and the albums left to check (most recent first)."""
    conn = await owner_connection(db, user, library_id)
    folders = {f.id: f for f in await music_folders.of(db, conn.library_id)}
    counts = dict(
        (
            await db.execute(
                select(TagArrival.state, func.count())
                .where(TagArrival.library_id == conn.library_id)
                .group_by(TagArrival.state)
            )
        ).all()
    )
    rows = list(
        await db.scalars(
            select(TagArrival)
            .where(TagArrival.library_id == conn.library_id, TagArrival.state == "check")
            .order_by(TagArrival.found_at.desc(), TagArrival.id)
            .limit(ARRIVALS_SHOWN * 50)
        )
    )
    groups: dict[tuple[int | None, str], list[TagArrival]] = {}
    for row in rows:
        place = "" if row.album_key else str(PurePosixPath(row.path).parent)
        groups.setdefault((row.album_key, f"{row.folder_id}:{place}"), []).append(row)
    keys = {k for k, _ in groups if k is not None}
    albums = {
        a.item_key: a
        for a in await db.scalars(
            select(Album).where(Album.library_id == conn.library_id, Album.item_key.in_(keys))
        )
    }
    artists = {
        a.item_key: a.title
        for a in await db.scalars(
            select(Artist).where(
                Artist.library_id == conn.library_id,
                Artist.item_key.in_({a.artist_item_key for a in albums.values()}),
            )
        )
    }
    out = []
    for (album_key, _), group in list(groups.items())[:ARRIVALS_SHOWN]:
        first = group[0]
        folder = folders.get(first.folder_id)
        album = albums.get(album_key) if album_key is not None else None
        out.append(
            ArrivalToCheck(
                album_key=album.item_key if album else None,
                artist=artists.get(album.artist_item_key or 0) if album else None,
                title=album.title if album else str(PurePosixPath(first.path).parent),
                folder=f"{folder.name} ({folder.path})" if folder else "",
                files=len(group),
                note=first.note,
                release_id=first.release_id,
                source=first.source if first.source in SOURCES else None,
                found_at=min(r.found_at for r in group),
                ids=[r.id for r in group],
            )
        )
    return ArrivalsOut(
        folders=sum(1 for f in folders.values() if arrivals.is_on(f)),
        waiting=int(counts.get("waiting", 0)),
        tagged=int(counts.get("tagged", 0)),
        check=out,
    )


@router.post("/arrivals/checked", status_code=status.HTTP_204_NO_CONTENT)
async def arrivals_checked(
    library_id: int, body: ArrivalsCheckedIn, db: DbDep, user: UserDep
) -> Response:
    """Mark new arrivals as checked: they leave the list."""
    conn = await owner_connection(db, user, library_id)
    await db.execute(
        update(TagArrival)
        .where(
            TagArrival.library_id == conn.library_id,
            TagArrival.id.in_(body.ids),
            TagArrival.state == "check",
        )
        .values(state="done", updated_at=func.now())
    )
    await arrivals.tell(db, conn.library_id)  # (none left: the notification is resolved)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
