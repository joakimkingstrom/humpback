"""Identifying music files by sound (server owners): which files need it, starting the worker
job, the matches it found, and writing a chosen match's tags (previewed, as one edit)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.sql.elements import ColumnElement

from humpback import music_folders
from humpback.api.deps import DbDep, SettingsDep, UserDep
from humpback.api.routes.artwork import owner_connection
from humpback.api.routes.files import ACTIVE, _editable, _queue, _scan_out
from humpback.api.schemas import (
    FileScanOut,
    IdentifyApplyIn,
    IdentifyFileChanges,
    IdentifyIn,
    IdentifyPreviewOut,
    IdentifyStatusOut,
    IdentityChoice,
    MbFieldChange,
    MbReleaseSummary,
    TagChangeSetOut,
    UnknownFileOut,
    UnknownFilesOut,
    UnknownFolder,
    UnknownKind,
)
from humpback.db.instance import get_acoustid_api_key
from humpback.db.models import FileScan, MediaFile, TagChange, TagChangeSet, Track
from humpback.tags.identify import file_key, find, suggest, values
from humpback.tags.mbapply import plan_file
from humpback.tags.read import unread_fields
from humpback.tags.write import clean
from humpback.worker import enqueue_identify

router = APIRouter(prefix="/api/libraries/{library_id}/files", tags=["files"])
LISTED = 200
MAX_FILES = 5000


def _unknown(library_id: int, kind: UnknownKind) -> list[ColumnElement[bool]]:
    tag = MediaFile.tags
    conditions: list[ColumnElement[bool]] = [
        MediaFile.library_id == library_id,
        MediaFile.error.is_(None),
    ]
    if kind == "missing":
        conditions.append(
            or_(
                tag["title"].astext.is_(None),
                tag["artist"].astext.is_(None),
                tag["album"].astext.is_(None),
            )
        )
    elif kind == "unmatched":
        conditions.append(MediaFile.item_key.is_(None))
    else:
        conditions.append(tag["musicbrainz_trackid"].astext.is_(None))
    return conditions


def _current(media: MediaFile) -> dict[str, Any] | None:
    """The file's identity, if it's still about the file as it is."""
    identity = media.identity
    return identity if identity and identity.get("key") == file_key(media) else None


def _status(identity: dict[str, Any] | None) -> Literal["new", "identified", "no_match", "error"]:
    if identity is None or ("results" not in identity and not identity.get("error")):
        return "new"
    if identity.get("error"):
        return "error"
    return "identified" if identity["results"] else "no_match"


def _popular(files: list[MediaFile]) -> dict[str, int]:
    """How many of these files each release has (to suggest one release for an album)."""
    counts: dict[str, int] = {}
    for media in files:
        seen = {
            rel["id"]
            for result in (_current(media) or {}).get("results") or []
            for rec in result["recordings"]
            for rel in rec["releases"]
        }
        for release_id in seen:
            counts[release_id] = counts.get(release_id, 0) + 1
    return counts


def _folder() -> Any:
    """A file's folder (its path up to the last slash; '' for files right in the music folder)."""
    return func.coalesce(func.substring(MediaFile.path, r"^(.*)/[^/]*$"), "")


@router.get("/unknown", response_model=UnknownFilesOut)
async def unknown_files(
    library_id: int,
    db: DbDep,
    user: UserDep,
    kind: Annotated[UnknownKind, Query()] = "missing",
    folder: Annotated[str | None, Query(max_length=2000)] = None,
    music_folder: int | None = None,
) -> UnknownFilesOut:
    """Files missing tags, not in Plex, or without a MusicBrainz ID, by the folders they're
    in, with what identifying them by sound found: the files of one folder, when asked for
    (`folder`, in the music folder `music_folder` where the library has several), else
    none."""
    conn = await owner_connection(db, user, library_id)
    # (Named only where there are several: with one, a folder's path says it all.)
    named = {f.id: f.name for f in await music_folders.of(db, conn.library_id)}
    if len(named) < 2:
        named = {}
    conditions = _unknown(conn.library_id, kind)
    total = await db.scalar(select(func.count()).select_from(MediaFile).where(*conditions)) or 0
    in_folder = _folder()
    folders = [
        UnknownFolder(folder=name, files=n, music_folder=root, music_folder_name=named.get(root))
        for root, name, n in (
            await db.execute(
                select(MediaFile.folder_id, in_folder, func.count())
                .where(*conditions)
                .group_by(MediaFile.folder_id, in_folder)
                .order_by(in_folder, MediaFile.folder_id)
            )
        ).all()
    ]
    files = (
        list(
            await db.scalars(
                select(MediaFile)
                .where(
                    *conditions,
                    in_folder == folder,
                    MediaFile.folder_id.is_not_distinct_from(music_folder),
                )
                .order_by(MediaFile.path)
                .limit(LISTED)
            )
        )
        if folder is not None
        else []
    )
    popular = _popular(files)
    out = []
    for media in files:
        identity = _current(media)
        tags = media.tags or {}
        picked = suggest(identity, tags, popular)
        out.append(
            UnknownFileOut(
                file_id=media.id,
                path=media.path,
                in_plex=media.item_key is not None,
                duration_ms=media.duration_ms,
                tags={k: tags[k] for k in ("title", "artist", "album", "track") if k in tags},
                status=_status(identity),
                error=(identity or {}).get("error"),
                results=(identity or {}).get("results") or [],
                suggestion=IdentityChoice(
                    file_id=media.id, recording_id=picked[0], track_id=picked[2]
                )
                if picked
                else None,
            )
        )
    return UnknownFilesOut(total=total, folders=folders, files=out)


async def _identify_status(db: DbDep, library_id: int, configured: bool) -> IdentifyStatusOut:
    recent = list(
        await db.scalars(
            select(FileScan)
            .where(FileScan.library_id == library_id, FileScan.kind == "identify")
            .order_by(FileScan.id.desc())
            .limit(5)
        )
    )
    return IdentifyStatusOut(
        configured=configured,
        active=_scan_out(next((j for j in recent if j.status in ACTIVE), None)),
        last=_scan_out(next((j for j in recent if j.status not in ACTIVE), None)),
    )


@router.get("/identify", response_model=IdentifyStatusOut)
async def identify_status(
    library_id: int, db: DbDep, user: UserDep, settings: SettingsDep
) -> IdentifyStatusOut:
    conn = await owner_connection(db, user, library_id)
    key, _ = await get_acoustid_api_key(db, settings)
    return await _identify_status(db, conn.library_id, key is not None)


@router.post("/identify", response_model=FileScanOut, status_code=status.HTTP_201_CREATED)
async def start_identify(
    library_id: int, body: IdentifyIn, db: DbDep, user: UserDep, settings: SettingsDep
) -> FileScanOut:
    """Identify files by sound (in the worker): a kind of unknown file, picked files, or an
    album's. Files identified before are only looked up again when asked."""
    conn = await owner_connection(db, user, library_id)
    key, _ = await get_acoustid_api_key(db, settings)
    if key is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Add an AcoustID application key first (Settings → Services).",
        )
    query = select(MediaFile).where(MediaFile.library_id == conn.library_id)
    if body.kind is not None:
        query = query.where(*_unknown(conn.library_id, body.kind))
    elif body.album_key is not None:
        query = query.join(
            Track,
            (Track.library_id == MediaFile.library_id) & (Track.item_key == MediaFile.item_key),
        ).where(Track.album_item_key == body.album_key, MediaFile.error.is_(None))
    elif body.file_ids:
        query = query.where(MediaFile.id.in_(body.file_ids))
    else:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Which files?")
    files = list(await db.scalars(query.order_by(MediaFile.path).limit(MAX_FILES * 4)))
    ids = [f.id for f in files if body.again or _status(_current(f)) in ("new", "error")]
    if not ids:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "These files have been identified.")
    active = await db.scalar(
        select(FileScan).where(
            FileScan.library_id == conn.library_id,
            FileScan.kind == "identify",
            FileScan.status.in_(ACTIVE),
        )
    )
    if active is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Files are being identified already.")
    job = FileScan(
        library_id=conn.library_id,
        kind="identify",
        params={"file_ids": ids[:MAX_FILES], "again": body.again},
        status="queued",
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    await enqueue_identify(job)
    out = _scan_out(job)
    assert out is not None
    return out


async def _plan_identity(
    db: DbDep, library_id: int, body: IdentifyApplyIn
) -> list[tuple[MediaFile, dict[str, Any]]]:
    files = {
        m.id: m
        for m in await db.scalars(
            select(MediaFile).where(
                MediaFile.library_id == library_id,
                MediaFile.id.in_({c.file_id for c in body.choices}),
            )
        )
    }
    fields = set[str](body.fields)
    out = []
    for choice in body.choices:
        media = files.get(choice.file_id)
        if media is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
        found = find(_current(media), choice.recording_id, choice.track_id)
        if found is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{media.path}: that isn't one of its matches (identify it again?).",
            )
        changes = plan_file(media.tags or {}, values(*found), fields)
        if changes:
            out.append((media, changes))
    return out


@router.post("/identify/preview", response_model=IdentifyPreviewOut)
async def identify_preview(
    library_id: int, body: IdentifyApplyIn, db: DbDep, user: UserDep
) -> IdentifyPreviewOut:
    """The tags the chosen matches would change (nothing is written)."""
    conn = await owner_connection(db, user, library_id)
    planned = await _plan_identity(db, conn.library_id, body)
    return IdentifyPreviewOut(
        files=[
            IdentifyFileChanges(
                file_id=media.id,
                path=media.path,
                changes=[
                    MbFieldChange(
                        field=f,
                        old_unknown=f in unread_fields(media.reader),
                        old_value=clean(f, (media.tags or {}).get(f)),
                        new_value=v,
                    )
                    for f, v in changes.items()
                ],
            )
            for media, changes in planned
        ],
        changes=sum(len(c) for _, c in planned),
    )


@router.post("/identify/apply", response_model=TagChangeSetOut, status_code=status.HTTP_201_CREATED)
async def identify_apply(
    library_id: int, body: IdentifyApplyIn, db: DbDep, user: UserDep
) -> TagChangeSetOut:
    """Write the chosen matches' tags, as one edit (undo it from the history)."""
    conn, server = await _editable(db, user, library_id)
    planned = await _plan_identity(db, conn.library_id, body)
    if not planned:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The files already have these tags.")
    changes = [
        TagChange(
            media_file_id=media.id,
            path=media.path,
            item_key=media.item_key,
            field=field,
            old_value=clean(field, (media.tags or {}).get(field)),
            new_value=value,
        )
        for media, planned_changes in planned
        for field, value in planned_changes.items()
    ]
    count = len(planned)
    return await _queue(
        db,
        TagChangeSet(
            library_id=server.id,
            user_id=user.id,
            kind="edit",
            description=f"Identified by sound: {count} {'file' if count == 1 else 'files'}",
        ),
        changes,
    )


@router.get("/albums/{album_key}/musicbrainz/suggested", response_model=list[MbReleaseSummary])
async def suggested_releases(
    library_id: int, album_key: int, db: DbDep, user: UserDep
) -> list[MbReleaseSummary]:
    """The releases the album's files were identified on (by sound), most files first."""
    conn = await owner_connection(db, user, library_id)
    files = list(
        await db.scalars(
            select(MediaFile)
            .join(
                Track,
                (Track.library_id == MediaFile.library_id) & (Track.item_key == MediaFile.item_key),
            )
            .where(MediaFile.library_id == conn.library_id, Track.album_item_key == album_key)
        )
    )
    counts = _popular(files)
    releases: dict[str, dict[str, Any]] = {}
    for media in files:
        for result in (_current(media) or {}).get("results") or []:
            for rec in result["recordings"]:
                for rel in rec["releases"]:
                    releases.setdefault(rel["id"], rel)
    ranked = sorted(releases.values(), key=lambda r: (-counts[r["id"]], r["date"] or "9999"))
    return [
        MbReleaseSummary(
            id=r["id"],
            score=round(100 * counts[r["id"]] / len(files)),
            title=r["title"],
            artist=r["artist"],
            date=r["date"],
            country=r["country"],
            formats=r["format"] or "",
            track_count=r["track_count"],
            label=None,
            catalog_number=None,
            type=None,
            status=None,
            disambiguation=None,
            barcode=None,
        )
        for r in ranked[:10]
    ]
