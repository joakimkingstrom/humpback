"""Artwork in the music files (server owners): embedded covers and folder images (cover.jpg,
artist.jpg). Reading them is the worker's (scans); these routes show what it found and make
edits that the worker applies (resized to what players can show; undo puts pictures back)."""

from __future__ import annotations

from collections import Counter
from pathlib import PurePosixPath
from typing import Any

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import false, func, insert, or_, select

from humpback import own_library
from humpback.api.deps import DbDep, SettingsDep, UserDep
from humpback.api.routes.artwork import owner_connection
from humpback.api.routes.files import _editable, _queue, _sets_out
from humpback.api.schemas import (
    AlbumArtworkOut,
    ArtworkSummaryOut,
    EmbedCoverIn,
    EmbeddedCoverOut,
    FolderCoverIn,
    FolderImageOut,
    ShrinkCoversIn,
    TagChangeSetOut,
)
from humpback.db.models import Album, FolderImage, MediaFile, TagChange, TagChangeSet, Track
from humpback.music_folders import within
from humpback.tags.pictures import EMBEDDABLE, MAX_BYTES, MAX_PX, needs_shrinking, thumbnail_path
from humpback.worker import enqueue_tag_changes

router = APIRouter(prefix="/api/libraries/{library_id}/files", tags=["files"])


def noun(n: int, word: str) -> str:
    return word if n == 1 else f"{word}s"


@router.get("/pictures/{sha1}.jpg")
async def picture(
    library_id: int, sha1: str, db: DbDep, user: UserDep, settings: SettingsDep
) -> Response:
    """A cover's thumbnail (made by the worker when it saw the picture)."""
    await owner_connection(db, user, library_id)
    path = thumbnail_path(settings.data_dir, sha1)
    if path is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such picture")
    return Response(
        path.read_bytes(),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )


async def _album(db: DbDep, library_id: int, album_key: int) -> tuple[Album, list[MediaFile]]:
    album = await db.get(Album, (library_id, album_key))
    if album is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Album not found")
    files = list(
        await db.scalars(
            select(MediaFile)
            .join(
                Track,
                (Track.library_id == MediaFile.library_id) & (Track.item_key == MediaFile.item_key),
            )
            .where(
                MediaFile.library_id == library_id,
                Track.album_item_key == album_key,
                MediaFile.error.is_(None),
            )
            .order_by(MediaFile.path)
        )
    )
    return album, files


def _album_place(files: list[MediaFile]) -> tuple[int | None, str] | None:
    """Where most of the album's songs are (where its cover.jpg goes): the music folder,
    and the folder in it."""
    folders = Counter((f.folder_id, str(PurePosixPath(f.path).parent)) for f in files)
    return folders.most_common(1)[0][0] if folders else None


def _album_folder(files: list[MediaFile]) -> str | None:
    place = _album_place(files)
    return place[1] if place else None


@router.get("/albums/{album_key}/artwork", response_model=AlbumArtworkOut)
async def album_artwork(
    library_id: int, album_key: int, db: DbDep, user: UserDep
) -> AlbumArtworkOut:
    conn = await owner_connection(db, user, library_id)
    album, files = await _album(db, conn.library_id, album_key)
    covers: dict[str, dict[str, Any]] = {}
    counts: Counter[str] = Counter()
    for f in files:
        if f.cover:
            covers.setdefault(f.cover["sha1"], f.cover)
            counts[f.cover["sha1"]] += 1
    folders = {str(PurePosixPath(f.path).parent) for f in files}
    # The album's folders, and the folders above them (disc folders: CD1, CD2).
    places = folders | ({str(PurePosixPath(f).parent) for f in folders} - {"."})
    # (In which music folder each is: the same path can be in two.)
    homes = {(f.folder_id, str(PurePosixPath(f.path).parent)) for f in files}
    homes |= {
        (m, str(PurePosixPath(f).parent))
        for m, f in homes
        if PurePosixPath(f).parent != PurePosixPath(".")
    }
    images: list[FolderImage] = []
    if places:
        in_places = or_(
            *(
                ~FolderImage.path.contains("/")  # the music folder itself
                if p == "."
                else func.lower(FolderImage.path).like(f"{p.lower()}/%")
                for p in places
            )
        )
        images = list(
            await db.scalars(
                select(FolderImage)
                .where(FolderImage.library_id == conn.library_id, in_places)
                .order_by(FolderImage.path)
            )
        )
    images = [i for i in images if (i.folder_id, str(PurePosixPath(i.path).parent)) in homes]
    limit = await _limit(db)
    return AlbumArtworkOut(
        songs=len(files),
        without_cover=sum(1 for f in files if not f.cover),
        covers=[
            EmbeddedCoverOut(
                **{k: c.get(k) for k in ("sha1", "mime", "bytes", "width", "height")},
                files=counts[sha],
                oversized=needs_shrinking(c, limit),
            )
            for sha, c in sorted(covers.items(), key=lambda kv: -counts[kv[0]])
        ],
        folder_images=[FolderImageOut.model_validate(i, from_attributes=True) for i in images],
        folder=_album_folder(files),
        plex_poster=bool(album.thumb),
    )


@router.post(
    "/albums/{album_key}/artwork/embed",
    response_model=TagChangeSetOut,
    status_code=status.HTTP_201_CREATED,
)
async def embed_cover(
    library_id: int, album_key: int, body: EmbedCoverIn, db: DbDep, user: UserDep
) -> TagChangeSetOut:
    """Put one cover in every song of the album (resized for players), as one edit."""
    conn, server = await _editable(db, user, library_id)
    album, files = await _album(db, conn.library_id, album_key)
    if body.source == "folder":
        place = _album_place(files)
        image = await db.scalar(
            select(FolderImage).where(
                within(FolderImage, conn.library_id, place[0] if place else None),
                FolderImage.path == body.path,
            )
        )
        if image is None or image.sha1 is None or image.error:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "That folder image isn't known (scan again)."
            )
        source: dict[str, Any] = {"from": "folder", "path": image.path, "sha1": image.sha1}
        what = PurePosixPath(image.path).name
    else:
        if not album.thumb:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "The library has no cover for this album."
            )
        source = {"from": "plex", "thumb": album.thumb}
        what = "the library's cover"
    targets = [f for f in files if PurePosixPath(f.path).suffix.lower() in EMBEDDABLE]
    if not targets:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "None of these files can hold a cover.")
    changes = [
        TagChange(
            media_file_id=f.id,
            path=f.path,
            item_key=f.item_key,
            field="picture",
            old_value=(f.cover or {}).get("sha1"),
            new_value={**source, "max_px": body.max_px},
        )
        for f in targets
    ]
    n = len(changes)
    return await _queue(
        db,
        TagChangeSet(
            library_id=server.id,
            user_id=user.id,
            kind="edit",
            description=f"Embedded {what} in {n} {noun(n, 'track')} ({body.max_px} px)",
        ),
        changes,
    )


@router.post(
    "/albums/{album_key}/artwork/folder",
    response_model=TagChangeSetOut,
    status_code=status.HTTP_201_CREATED,
)
async def folder_cover(
    library_id: int, album_key: int, body: FolderCoverIn, db: DbDep, user: UserDep
) -> TagChangeSetOut:
    """Save a cover.jpg (or folder.jpg) in the album's folder, as an edit (undo removes it, or
    puts back the one it replaced)."""
    conn, server = await _editable(db, user, library_id)
    album, files = await _album(db, conn.library_id, album_key)
    place = _album_place(files)
    if place is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No scanned files for this album.")
    folder_id, folder = place
    if body.source == "embedded":
        holder = next((f for f in files if (f.cover or {}).get("sha1") == body.sha1), None)
        if holder is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No track has that cover (scan again).")
        source: dict[str, Any] = {"from": "embedded", "path": holder.path, "sha1": body.sha1}
        what = "the tracks' cover"
    else:
        if not album.thumb:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "The library has no cover for this album."
            )
        source = {"from": "plex", "thumb": album.thumb}
        what = "the library's cover"
    path = str(PurePosixPath(folder) / body.name)
    existing = await db.scalar(
        select(FolderImage).where(
            within(FolderImage, conn.library_id, folder_id), FolderImage.path == path
        )
    )
    change = TagChange(
        media_file_id=None,
        folder_id=folder_id,
        path=path,
        item_key=files[0].item_key,
        field="image",
        old_value=existing.sha1 if existing else None,
        new_value=source,
    )
    return await _queue(
        db,
        TagChangeSet(
            library_id=server.id,
            user_id=user.id,
            kind="edit",
            description=f"Saved {what} as {path}",
        ),
        [change],
    )


async def _limit(db: DbDep) -> int | None:
    """The size over which an embedded cover counts as too big: the size album covers are
    kept at (Settings → Library → Folders), and at least what most players take. None: covers
    are kept as they are, so none is too big."""
    px = await own_library.cover_px(db)
    return max(px, MAX_PX) if px else None


def _oversized(limit: int | None) -> Any:
    if limit is None:
        return false()
    width = MediaFile.cover["width"].as_integer()
    height = MediaFile.cover["height"].as_integer()
    size = MediaFile.cover["bytes"].as_integer()
    most = MAX_BYTES * 2 * (limit * limit) // (MAX_PX * MAX_PX)
    return or_(width > limit, height > limit, size > most)


@router.get("/artwork/summary", response_model=ArtworkSummaryOut)
async def artwork_summary(library_id: int, db: DbDep, user: UserDep) -> ArtworkSummaryOut:
    conn = await owner_connection(db, user, library_id)
    limit = await _limit(db)
    base = (MediaFile.library_id == conn.library_id, MediaFile.error.is_(None))
    songs, without, oversized = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(MediaFile.cover.is_(None)),
                func.count().filter(_oversized(limit)),
            ).where(*base)
        )
    ).one()
    song_folders = set(
        await db.scalars(
            select(
                func.concat(
                    MediaFile.folder_id, ":", func.regexp_replace(MediaFile.path, "/[^/]*$", "")
                )
            )
            .where(*base)
            .distinct()
        )
    )
    image_folders = set(
        await db.scalars(
            select(
                func.concat(
                    FolderImage.folder_id, ":", func.regexp_replace(FolderImage.path, "/[^/]*$", "")
                )
            ).where(FolderImage.library_id == conn.library_id, FolderImage.kind == "cover")
        )
    )
    return ArtworkSummaryOut(
        songs=songs,
        without_cover=without,
        oversized=oversized,
        oversized_px=limit,
        folders_without_cover=len(song_folders - image_folders),
    )


@router.post("/artwork/shrink", response_model=TagChangeSetOut, status_code=status.HTTP_201_CREATED)
async def shrink_covers(
    library_id: int, body: ShrinkCoversIn, db: DbDep, user: UserDep
) -> TagChangeSetOut:
    """Make every oversized embedded cover player-sized (one edit; undo puts them back)."""
    conn, server = await _editable(db, user, library_id)
    rows = (
        await db.execute(
            select(
                MediaFile.id,
                MediaFile.path,
                MediaFile.item_key,
                MediaFile.cover,
                MediaFile.folder_id,
            ).where(
                MediaFile.library_id == conn.library_id,
                MediaFile.error.is_(None),
                _oversized(await _limit(db)),
            )
        )
    ).all()
    if not rows:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No covers are too big.")
    change_set = TagChangeSet(
        library_id=server.id,
        user_id=user.id,
        kind="edit",
        description=f"Shrank {len(rows)} embedded {noun(len(rows), 'cover')} to {body.max_px} px",
    )
    db.add(change_set)
    await db.flush()
    values = [
        {
            "change_set_id": change_set.id,
            "media_file_id": file_id,
            "folder_id": folder_id,
            "path": path,
            "item_key": item_key,
            "field": "picture",
            "old_value": (cover or {}).get("sha1"),
            "new_value": {"from": "self", "max_px": body.max_px},
            "status": "pending",
        }
        for file_id, path, item_key, cover, folder_id in rows
    ]
    for start in range(0, len(values), 2000):
        await db.execute(insert(TagChange).values(values[start : start + 2000]))
    await db.commit()
    await enqueue_tag_changes(change_set)
    [out] = await _sets_out(db, [change_set])
    return out
