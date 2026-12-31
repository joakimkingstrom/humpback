"""Library → Edit → Tags, the tag editor: the music folders as folders, and the files chosen
(a folder, albums, artists or files) with every tag in them. Server owners only, like the
other file pages. Edits go through POST /files/edits, as every other edit does.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import and_, func, or_, select, text

from humpback import music_folders
from humpback.api.deps import DbDep, UserDep
from humpback.api.routes.artwork import owner_connection
from humpback.api.schemas import (
    EditorFileOut,
    EditorFillFileOut,
    EditorFillOut,
    EditorFolderOut,
    EditorFoldersOut,
    EditorReadIn,
    EditorReadOut,
    EditorSelectionIn,
    EditorSelectionOut,
)
from humpback.db.models import Library, MediaFile, Track
from humpback.tags import fill
from humpback.tags.read import LIST_FIELDS, TEXT_FIELDS
from humpback.worker import enqueue_every_tag

router = APIRouter(prefix="/api/libraries/{library_id}/files/editor", tags=["files"])

# The most files one selection sends (the page says when there are more).
MOST = 2000


def _starting(prefix: str) -> str:
    """A LIKE pattern for paths starting with `prefix` (its own % and _ taken as they are)."""
    return prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


async def _server(db: DbDep, user: UserDep, library_id: int) -> Library:
    conn = await owner_connection(db, user, library_id)
    server = await db.get(Library, conn.library_id)
    assert server is not None
    return server


@router.get("/folders", response_model=EditorFoldersOut)
async def folders(
    library_id: int,
    db: DbDep,
    user: UserDep,
    folder_id: int | None = None,
    path: str = "",
) -> EditorFoldersOut:
    """The folders in one: with no folder named, the music folders themselves. Made from the
    files the scan found (a folder with no music in it isn't listed)."""
    server = await _server(db, user, library_id)
    shut = await music_folders.locked(db, server)
    if folder_id is None and not path:
        out = []
        for folder in await music_folders.of(db, server.id):
            count = await db.scalar(
                select(func.count()).where(
                    MediaFile.library_id == server.id, MediaFile.folder_id == folder.id
                )
            )
            out.append(
                EditorFolderOut(
                    folder_id=folder.id,
                    path="",
                    name=folder.path,
                    files=count or 0,
                    read_only=folder.id in shut,
                )
            )
        return EditorFoldersOut(folders=out, files=0)
    if folder_id not in {f.id for f in await music_folders.of(db, server.id)}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That music folder isn't in the library.")
    prefix = f"{path.strip('/')}/" if path.strip("/") else ""
    rows = await db.execute(
        text(
            """
            SELECT split_part(substr(path, :n), '/', 1) AS name, count(*) AS files,
                   bool_or(strpos(substr(path, :n), '/') > 0) AS folder
            FROM media_files
            WHERE library_id = :sid AND folder_id = :fid AND path LIKE :like ESCAPE '\\'
            GROUP BY 1
            ORDER BY lower(split_part(substr(path, :n), '/', 1))
            """
        ),
        {
            "sid": server.id,
            "fid": folder_id,
            "n": len(prefix) + 1,
            "like": _starting(prefix) if prefix else "%",
        },
    )
    found, here = [], 0
    for name, count, is_folder in rows:
        if is_folder:
            found.append(
                EditorFolderOut(
                    folder_id=folder_id,
                    path=prefix + name,
                    name=name,
                    files=count,
                    read_only=folder_id in shut,
                )
            )
        else:
            here += count
    return EditorFoldersOut(folders=found, files=here)


def _scanned(tags: dict[str, Any]) -> dict[str, list[str]]:
    """The scan's own fields as the editor's (for a file whose every tag isn't read yet)."""
    out: dict[str, list[str]] = {}
    for field in TEXT_FIELDS:
        if tags.get(field) is not None:
            out[field] = [str(tags[field])]
    for field in LIST_FIELDS:
        if tags.get(field):
            out[field] = [str(v) for v in tags[field]]
    return out


async def _chosen(
    db: DbDep, server: Library, body: EditorSelectionIn
) -> tuple[list[MediaFile], bool]:
    """The files chosen (at most MOST), in folder and path order, and whether there are more."""
    conditions: list[Any] = []
    for folder in body.folders:
        prefix = folder.path.strip("/")
        prefix = f"{prefix}/" if prefix else ""
        in_folder = [MediaFile.folder_id == folder.folder_id]
        if prefix:
            in_folder.append(MediaFile.path.like(_starting(prefix), escape="\\"))
        if not folder.deep:
            in_folder.append(func.strpos(func.substr(MediaFile.path, len(prefix) + 1), "/") == 0)
        conditions.append(and_(*in_folder))
    tracks = []
    if body.album_keys:
        tracks.append(Track.album_item_key.in_(body.album_keys))
    if body.artist_keys:
        tracks.append(Track.artist_item_key.in_(body.artist_keys))
    if tracks:
        conditions.append(
            MediaFile.item_key.in_(
                select(Track.item_key).where(Track.library_id == server.id, or_(*tracks))
            )
        )
    if body.track_keys:
        conditions.append(MediaFile.item_key.in_(body.track_keys))
    if body.file_ids:
        conditions.append(MediaFile.id.in_(body.file_ids))
    if not conditions:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a folder, albums, or files.")
    files = list(
        await db.scalars(
            select(MediaFile)
            .where(MediaFile.library_id == server.id, or_(*conditions))
            .order_by(MediaFile.folder_id, MediaFile.path)
            .limit(MOST + 1)
        )
    )
    more = len(files) > MOST
    return files[:MOST], more


@router.post("/selection", response_model=EditorSelectionOut)
async def selection(
    library_id: int, body: EditorSelectionIn, db: DbDep, user: UserDep
) -> EditorSelectionOut:
    """The files chosen, with their tags: folders' (and those in them, with `deep`), albums',
    artists' (the files that are their tracks), tracks' or files by id. In folder and path order."""
    server = await _server(db, user, library_id)
    shut = await music_folders.locked(db, server)
    files, more = await _chosen(db, server, body)
    out = []
    for media in files:
        every = media.all_tags
        out.append(
            EditorFileOut(
                file_id=media.id,
                folder_id=media.folder_id,
                path=media.path,
                format=media.format,
                duration_ms=media.duration_ms,
                item_key=media.item_key,
                error=media.error,
                read_only=media.folder_id in shut,
                family=every.get("family") if every else None,
                known=every.get("known") or {} if every else _scanned(media.tags or {}),
                other=every.get("other") or {} if every else {},
                complete=every is not None,
            )
        )
    return EditorSelectionOut(
        files=out, more=more, unread=sum(1 for f in out if not f.complete and not f.error)
    )


@router.post("/fill", response_model=EditorFillOut)
async def fill_in(
    library_id: int, body: EditorSelectionIn, db: DbDep, user: UserDep
) -> EditorFillOut:
    """What the library knows about the files chosen that their tags don't say, field by
    field (ratings: yours). Nothing is written: the editor offers these as changes."""
    server = await _server(db, user, library_id)
    files, _more = await _chosen(db, server, body)
    offered = await fill.offers(db, server.id, files, user.id)
    return EditorFillOut(
        files=[EditorFillFileOut(file_id=k, values=v) for k, v in offered.items()],
        fields=list(fill.FIELDS),
        identity=sorted(fill.IDENTITY),
    )


@router.post("/read", response_model=EditorReadOut)
async def read(library_id: int, body: EditorReadIn, db: DbDep, user: UserDep) -> EditorReadOut:
    """Have the worker read every tag of these files (those whose every tag isn't read yet:
    files the scan read before it kept them all). Ask for the selection again to see them."""
    server = await _server(db, user, library_id)
    ids = list(
        await db.scalars(
            select(MediaFile.id).where(
                MediaFile.library_id == server.id,
                MediaFile.id.in_(body.file_ids),
                MediaFile.all_tags.is_(None),
                MediaFile.error.is_(None),
            )
        )
    )
    if ids:
        await enqueue_every_tag(server.id, ids)
    return EditorReadOut(queued=len(ids))
