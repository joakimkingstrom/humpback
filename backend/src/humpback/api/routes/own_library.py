"""A library of Humpback's own (humpback.own_library): which folder it's read from, a
scan of it, and how much it holds. Admins only, and nobody's shown the library itself yet."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import artist_jpg, cover_jpg, music_folders, own_import, own_library, take_in
from humpback.api.deps import AdminDep, DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.schemas import (
    MusicFolderIn,
    MusicFolderOut,
    MusicFolderSettingsIn,
    OwnImportIn,
    OwnImportLastOut,
    OwnImportOut,
    OwnLibraryIn,
    OwnLibraryOut,
    OwnScheduleIn,
)
from humpback.api.schemas.library import (
    IMPORT_PARTS,
    OwnImportMineIn,
    OwnImportMineOut,
    OwnImportUnpairedOut,
    OwnImportUnpairedTrack,
    OwnSettingsIn,
)
from humpback.db.models import FileScan, Library, LibraryConnection, MediaFile

router = APIRouter(prefix="/api/own-library", tags=["own library"])
ACTIVE = ("queued", "running")


async def _out(db: AsyncSession, server: Library | None) -> OwnLibraryOut:
    if server is None:
        return OwnLibraryOut(cover_px=await own_library.cover_px(db))
    scans = list(
        await db.scalars(
            select(FileScan)
            .where(FileScan.library_id == server.id, FileScan.kind == "scan")
            .order_by(FileScan.id.desc())
            .limit(5)
        )
    )
    # (The one being read, rather than one waiting behind it.)
    scan = next((s for s in scans if s.status == "running"), None) or next(iter(scans), None)
    # Folders a scan that hasn't started yet will read (None: all of them).
    waiting = {s.folder_id for s in scans if s.status == "queued"}
    files = dict(
        (
            await db.execute(
                select(MediaFile.folder_id, func.count())
                .where(MediaFile.library_id == server.id)
                .group_by(MediaFile.folder_id)
            )
        ).all()
    )
    scanned = await music_folders.last_scans(db, server.id)
    return OwnLibraryOut(
        folder=server.local_path_prefix,
        folders=[
            MusicFolderOut(
                id=f.id,
                name=f.name,
                path=f.path,
                files=files.get(f.id, 0),
                tag_editing=f.tag_editing,
                tag_arrivals=f.tag_arrivals,
                scan_auto=f.scan_auto,
                quick_auto=f.quick_auto,
                new_music=f.new_music,
                scanned_at=scanned.get(f.id),
                waiting=f.id in waiting or None in waiting,
            )
            for f in await music_folders.of(db, server.id)
        ],
        scan_every=await own_library.scan_every(db),
        name=server.name,
        **await own_library.counts(db, server.id),
        cover_px=await own_library.cover_px(db),
        artist_pictures="plex" if await own_library.plex_pictures_first(db) else "folder",
        picture_pick=await own_library.picture_pick(db),
        shuffle_every=await own_library.shuffle_every(db),
        artist_jpg=await artist_jpg.last(db),
        cover_jpg=await cover_jpg.last(db),
        scan_status=scan.status if scan else None,
        scan_error=scan.error if scan else None,
        scanned_at=scan.finished_at if scan else None,
        scan_progress=scan.progress if scan and scan.status in ACTIVE else {},
        tags_only=await own_library.read_quickly(db, server.id) is not None,
    )


async def _scanning(db: AsyncSession, server: Library) -> bool:
    active = await db.scalar(
        select(FileScan.id)
        .where(
            FileScan.library_id == server.id, FileScan.kind == "scan", FileScan.status.in_(ACTIVE)
        )
        .limit(1)
    )
    return active is not None


async def _scan(
    db: AsyncSession, server: Library, folder_id: int | None = None, *, behind: bool = False
) -> None:
    """Queue a scan of every folder (or of one), unless one is under way; `behind`, it waits
    for that one instead (the worker reads one at a time). The first is quick: the tags
    alone, to build the library from (the rest is read by the next)."""
    from humpback.worker import enqueue_file_scan

    if behind:
        # (A scan of every folder that hasn't started yet reads this one too.)
        if await db.scalar(
            select(FileScan.id)
            .where(
                FileScan.library_id == server.id,
                FileScan.kind == "scan",
                FileScan.status == "queued",
                FileScan.folder_id.is_(None),
            )
            .limit(1)
        ):
            return
    elif await _scanning(db, server):
        return
    quick = await own_library.nothing_read(db, server.id)
    scan = FileScan(
        library_id=server.id,
        folder_id=folder_id,
        status="queued",
        params={"quick": True} if quick else {},
    )
    db.add(scan)
    await db.commit()
    await db.refresh(scan)
    await enqueue_file_scan(scan)


@router.get("", response_model=OwnLibraryOut)
async def the_library(db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """The library of Humpback's own, if one has been set up: its folder, how much it
    holds, and how its last scan went."""
    return await _out(db, await own_library.find(db))


@router.put("", response_model=OwnLibraryOut)
async def set_up(body: OwnLibraryIn, db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Set the library up (or point it at another folder), and scan it: the worker reads the
    files' tags and builds the library from them."""
    try:
        server = await own_library.ensure(db, body.folder, body.name)
    except music_folders.NotAFolder as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    if body.cover_px is not None:
        await own_library.set_cover_px(db, body.cover_px)
    if body.artist_pictures is not None:
        await own_library.set_artist_pictures(db, body.artist_pictures)
    await db.commit()
    await _scan(db, server)
    return await _out(db, server)


@router.put("/settings", response_model=OwnLibraryOut)
async def set_settings(body: OwnSettingsIn, db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """The size covers are kept at, and which artist's picture comes first. Both are applied
    at the end of a scan, after the files are read: one under way picks them up; otherwise
    one is started (it reads only new and changed files)."""
    server = await _library(db)
    changed = False
    if body.cover_px is not None and body.cover_px != await own_library.cover_px(db):
        await own_library.set_cover_px(db, body.cover_px)
        changed = True
    if body.artist_pictures is not None:
        first = "plex" if await own_library.plex_pictures_first(db) else "folder"
        if body.artist_pictures != first:
            await own_library.set_artist_pictures(db, body.artist_pictures)
            changed = True
    await db.commit()
    if changed:
        await _scan(db, server)  # (nothing while one is under way: that one applies them)
    return await _out(db, server)


class PicturePickIn(BaseModel):
    pick: Literal["popular", "random", "shuffle"] | None = None
    every: Literal["visit", "hour", "day", "week", "month"] | None = Field(
        default=None, description="How often shuffle picks again."
    )
    again: bool = Field(
        default=False, description="Pick again now, for every artist nobody here chose for."
    )


@router.put("/picture-pick", response_model=OwnLibraryOut)
async def set_picture_pick(body: PicturePickIn, db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """How an artist's pictures are picked where nobody here chose them, how often shuffle
    picks again, or pick again now. Headers follow the next time a page opens, round
    pictures within the hour; nothing is scanned."""
    await own_library.set_picture_pick(db, body.pick, body.every, body.again)
    await db.commit()
    if body.pick is not None or body.again:
        from humpback.worker import enqueue_round_pictures

        await enqueue_round_pictures()
    return await _out(db, await own_library.find(db))


@router.post("/scan", response_model=OwnLibraryOut)
async def scan(db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Scan the folder again: new and changed files are read, and the library follows."""
    server = await own_library.find(db)
    if server is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No library of its own yet")
    await _scan(db, server)
    return await _out(db, server)


async def _library(db: AsyncSession) -> Library:
    server = await own_library.find(db)
    if server is None or not server.local_path_prefix:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No library of its own yet")
    return server


@router.post("/artist-pictures", response_model=OwnLibraryOut, status_code=status.HTTP_202_ACCEPTED)
async def write_artist_pictures(db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Write every artist's current picture as artist.jpg in their folder (the worker does
    it; artists whose artist.jpg is that picture already are left alone)."""
    from humpback.worker import enqueue_artist_pictures

    server = await _library(db)
    await artist_jpg.asked(db)
    await db.commit()
    await enqueue_artist_pictures(server.id)
    return await _out(db, server)


@router.post("/album-covers", response_model=OwnLibraryOut, status_code=status.HTTP_202_ACCEPTED)
async def write_album_covers(db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Write every cover chosen here as cover.jpg in its album's folder (the worker does it;
    albums whose cover.jpg is that picture already are left alone, and so are albums whose
    files aren't in one folder)."""
    from humpback.worker import enqueue_album_covers

    server = await _library(db)
    await cover_jpg.asked(db)
    await db.commit()
    await enqueue_album_covers(server.id)
    return await _out(db, server)


@router.post("/folders", response_model=OwnLibraryOut, status_code=status.HTTP_201_CREATED)
async def add_folder(body: MusicFolderIn, db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Another music folder for the library, read straight away, or after the scan under
    way. It joins the same library: an artist with albums in two folders is one artist."""
    server = await _library(db)
    try:
        folder = await music_folders.add(db, server, body.path, body.name)
    except music_folders.NotAFolder as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    folder_id = folder.id
    await db.commit()
    await _scan(db, server, folder_id, behind=True)
    return await _out(db, server)


@router.post("/folders/{folder_id}/scan", response_model=OwnLibraryOut)
async def scan_folder(folder_id: int, db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Scan one folder again (the library follows, as after a scan of them all)."""
    server = await _library(db)
    if folder_id not in {f.id for f in await music_folders.of(db, server.id)}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such folder")
    await _scan(db, server, folder_id)
    return await _out(db, server)


@router.put("/folders/{folder_id}", response_model=OwnLibraryOut)
async def folder_settings(
    folder_id: int, body: MusicFolderSettingsIn, db: DbDep, _: AdminDep
) -> OwnLibraryOut:
    """A folder's own settings: whether its files may be changed (tags, moves, pictures and
    lyrics beside the music), whether what arrives in it is tagged by itself, whether the
    scheduled scan reads it, and whether the actions on import run for what's new in it."""
    server = await _library(db)
    if body.first and await _scanning(db, server):
        raise HTTPException(status.HTTP_409_CONFLICT, "Wait for the scan to finish first.")
    moved = False
    try:
        if body.name is not None:
            await music_folders.rename(db, server, folder_id, body.name)
        if body.first:
            moved = await music_folders.make_first(db, server, folder_id)
        if body.tag_editing is not None:
            await music_folders.allow_changes(db, server, folder_id, body.tag_editing)
        if body.tag_arrivals is not None:
            await music_folders.tag_arrivals(db, server, folder_id, body.tag_arrivals)
        if body.scan_auto is not None:
            await music_folders.scan_automatically(db, server, folder_id, body.scan_auto)
        if body.quick_auto is not None:
            await music_folders.quick_scans(db, server, folder_id, body.quick_auto)
        if body.new_music is not None:
            await music_folders.act_on_new(db, server, folder_id, body.new_music)
    except music_folders.NotAFolder as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    await db.commit()
    if moved:
        await _scan(db, server)
    return await _out(db, server)


@router.put("/schedule", response_model=OwnLibraryOut)
async def schedule(body: OwnScheduleIn, db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """How often the folders scanned automatically are scanned (the worker looks every five
    minutes for the ones that are due)."""
    server = await _library(db)
    await own_library.set_scan_every(db, body.scan_every)
    await db.commit()
    return await _out(db, server)


@router.delete("/folders/{folder_id}", response_model=OwnLibraryOut)
async def remove_folder(folder_id: int, db: DbDep, _: AdminDep) -> OwnLibraryOut:
    """Take a folder out of the library. Its files stay where they are; its tracks leave the
    library (their ratings and play counts are kept, for when the folder comes back)."""
    server = await _library(db)
    if await _scanning(db, server):
        raise HTTPException(status.HTTP_409_CONFLICT, "Wait for the scan to finish first.")
    try:
        await music_folders.remove(db, server, folder_id)
    except music_folders.NotAFolder as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await db.commit()
    await _scan(db, server)
    return await _out(db, server)


@router.post("/import/{library_id}", response_model=OwnImportOut)
async def import_from_plex(
    library_id: int,
    db: DbDep,
    settings: SettingsDep,
    http: HttpDep,
    _: AdminDep,
    body: OwnImportIn | None = None,
) -> OwnImportOut:
    """Bring over everyone's ratings and play counts from a Plex server's library (as last
    synced) to the library of Humpback's own, their playlists (read from Plex now), the
    radio stations they made, each artist's similar artists, and what Plex knew about the
    music (styles, moods, kinds of release). Artists' pictures follow,
    fetched by the worker. Only the parts asked for, when some are named. Takes nothing
    away (an artist's similar artists are replaced by Plex's), so it can be run again."""
    parts = set((body or OwnImportIn()).parts)
    own = await own_library.find(db)
    plex = await db.get(Library, library_id)
    if own is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Set the music folder up first")
    if plex is None or plex.kind != "plex":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such Plex server")
    found, tracks, matched = await own_import.from_plex(
        db, own, plex, ratings="ratings" in parts, plays="plays" in parts
    )
    playlists = (
        await own_import.playlists_from_plex(db, settings, http, own, plex, tracks)
        if "playlists" in parts
        else 0
    )
    stations = (
        await own_import.stations_from_plex(db, own, plex, matched) if "stations" in parts else 0
    )
    similar = (
        await own_import.similar_from_plex(db, own, plex, matched) if "similar" in parts else 0
    )
    about = await own_import.about_from_plex(db, own, plex, matched) if "about" in parts else 0
    if "about" in parts:
        await own_import.facts_from_plex(db, own, plex, matched)
    popular = (
        await own_import.popularity_from_plex(db, own, plex, tracks) if "about" in parts else 0
    )
    people = list(
        await db.scalars(
            select(LibraryConnection.user_id).where(LibraryConnection.library_id == own.id)
        )
    )
    pictures = len(await own_import.pictures_to_bring(db, own, plex)) if "pictures" in parts else 0
    came = OwnImportOut(
        **found,
        playlists=playlists,
        stations=stations,
        similar=similar,
        about=about,
        popular=popular,
        pictures=pictures,
        parts=[p for p in IMPORT_PARTS if p in parts],
    )
    await own_import.remember(db, plex, came.model_dump())
    await db.commit()
    if about:
        await take_in.settle(db, own)  # (the kinds of release, put on the albums)
    from humpback.worker import enqueue_listen_counts, enqueue_plex_pictures

    await enqueue_listen_counts(people)
    if pictures:
        await enqueue_plex_pictures(plex.id)
    return came


@router.post("/import/{library_id}/mine", response_model=OwnImportMineOut)
async def import_mine_from_plex(
    library_id: int, db: DbDep, user: UserDep, body: OwnImportMineIn | None = None
) -> OwnImportMineOut:
    """Bring over your own ratings and play counts from a Plex server you've connected (as
    last synced for you) to the library of Humpback's own. For anyone; nobody else's are
    touched, and nothing else comes (the pictures, the texts and the rest are the admin's
    to bring). Takes nothing away, so it can be run again."""
    parts = set((body or OwnImportMineIn()).parts)
    own = await own_library.find(db)
    plex = await db.get(Library, library_id)
    if own is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There's no music folder here yet")
    connected = plex is not None and await db.scalar(
        select(LibraryConnection.id).where(
            LibraryConnection.user_id == user.id, LibraryConnection.library_id == library_id
        )
    )
    if plex is None or plex.kind != "plex" or not connected:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such Plex server")
    found, _, _ = await own_import.from_plex(
        db, own, plex, ratings="ratings" in parts, plays="plays" in parts, user_id=user.id
    )
    await db.commit()
    from humpback.worker import enqueue_listen_counts

    await enqueue_listen_counts([user.id])
    return OwnImportMineOut(**found)


@router.get("/import/{library_id}/unpaired", response_model=OwnImportUnpairedOut)
async def unpaired_from_plex(
    library_id: int,
    db: DbDep,
    _: AdminDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> OwnImportUnpairedOut:
    """The Plex library's tracks that couldn't be paired with a track here (as things are
    now), in the files' order: what a rating, a play count or a place in a playlist didn't
    come over for."""
    own = await own_library.find(db)
    plex = await db.get(Library, library_id)
    if own is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Set the music folder up first")
    if plex is None or plex.kind != "plex":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such Plex server")
    left = await own_import.unpaired(db, own, plex)
    return OwnImportUnpairedOut(
        total=len(left),
        items=[OwnImportUnpairedTrack(**row) for row in left[offset : offset + limit]],
    )


@router.get("/import", response_model=OwnImportLastOut | None)
async def last_import(db: DbDep, _: AdminDep) -> OwnImportLastOut | None:
    """The last time things were brought over from Plex (None: never), and whether the
    artists' pictures have all been fetched since."""
    last = await own_import.remembered(db)
    return OwnImportLastOut.model_validate(last) if last else None


# --- where this server is (humpback.history.home_address) ---------------------------------


class HomeAddressOut(BaseModel):
    """Where this server is, for placing plays on the home network on the listens map."""

    address: str | None = Field(description="The address used: the admin's, else looked up.")
    manual: bool = Field(description="An admin set it: it isn't looked up.")
    place: str | None = Field(default=None, description="Where that is, as the IP database says.")
    looked_up_at: str | None = Field(default=None, description="When it was last looked up.")


class HomeAddressIn(BaseModel):
    address: str | None = Field(
        default=None, max_length=64, description="A public IP address; None: look it up."
    )


async def _home(db: AsyncSession, settings: SettingsDep) -> HomeAddressOut:
    from humpback.history import home_address
    from humpback.history.geo import geo_lookup

    state = await home_address.kept(db)
    address = state.get("manual") or state.get("found")
    place = geo_lookup(settings).place(address) if address else None
    return HomeAddressOut(
        address=address,
        manual=bool(state.get("manual")),
        place=place.text if place else None,
        looked_up_at=state.get("at"),
    )


@router.get("/home-address", response_model=HomeAddressOut)
async def home_address_now(db: DbDep, settings: SettingsDep, _: AdminDep) -> HomeAddressOut:
    """Where this server is: its public address, and the place it's in."""
    return await _home(db, settings)


@router.put("/home-address", response_model=HomeAddressOut)
async def set_home_address(
    body: HomeAddressIn, db: DbDep, settings: SettingsDep, http: HttpDep, _: AdminDep
) -> HomeAddressOut:
    """Set the address by hand (it then isn't looked up), or go back to looking it up (none
    given: looked up straight away)."""
    from humpback.history import home_address

    try:
        await home_address.set_manual(db, body.address)
    except home_address.NotAnAddress as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await db.commit()
    if not body.address:
        await home_address.refresh(db, http, now=True)
    return await _home(db, settings)
