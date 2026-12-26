"""A quality upgrade of an album, through Lidarr (see humpback.better_copy): how good the copy
Lidarr has is, the better ones its indexers have, choosing one (put in place by the worker when
Lidarr's profile won't), and asking Lidarr to look by itself."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Response, status
from sqlalchemy import func, select, update

from humpback import better_copy, lidarr
from humpback.api.deps import DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.base import router
from humpback.api.routes.library.liner import _files, _tracks
from humpback.api.routes.lidarr import _release_out
from humpback.api.schemas import (
    LidarrCopyOut,
    LidarrDownloadOut,
    LidarrUpgradeGrabIn,
    LidarrUpgradeOut,
    LidarrUpgradeReleaseOut,
)
from humpback.db.models import QualityUpgrade


async def _lidarr(db: DbDep, user: UserDep, settings: SettingsDep, http: HttpDep) -> lidarr.Lidarr:
    """The connected Lidarr, for an admin (as Lidarr's other buttons)."""
    found = await lidarr.connected(db, settings, http)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lidarr isn't connected.")
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only admins can use Lidarr here.")
    return found


LidarrDep = Annotated[lidarr.Lidarr, Depends(_lidarr)]


async def _look(
    db: DbDep, user: UserDep, found: lidarr.Lidarr, library_id: int, item_key: int
) -> better_copy.Copy:
    conn = await get_connection(db, user, library_id)
    tracks = await _tracks(db, user.id, conn, item_key)
    files = await _files(db, conn.library_id, [t.item_key for t in tracks])
    try:
        return await better_copy.look(found.client, list(files.values()))
    except lidarr.LidarrError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


def _found(copy: better_copy.Copy) -> int:
    """Lidarr's album id, when its files are these (else 409, saying why not)."""
    if copy.state != "found" or copy.album is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "unknown": "The files have no MusicBrainz tags to find the album by in Lidarr.",
                "absent": "Lidarr doesn't have this album.",
                "no_files": "Lidarr has this album, but none of its files.",
                "elsewhere": "Lidarr's files for this album are somewhere else.",
            }.get(copy.state, "Lidarr doesn't have this album."),
        )
    return int(copy.album["id"])


@router.get("/library/albums/{item_key}/better-copy", response_model=LidarrCopyOut)
async def album_copy(
    library_id: int, item_key: int, db: DbDep, user: UserDep, found: LidarrDep
) -> LidarrCopyOut:
    """How good Lidarr's copy of the album is: the files' quality, what Lidarr's quality
    profile aims for, and what's downloading for it."""
    copy = await _look(db, user, found, library_id, item_key)
    album_id = int(copy.album["id"]) if copy.album else None
    downloading: list[LidarrDownloadOut] = []
    if copy.state == "found" and album_id is not None:
        try:
            queue = await found.client.queue(album_id)
        except lidarr.LidarrError:
            queue = []  # (what's downloading is extra: the rest is still worth showing)
        downloading = [
            LidarrDownloadOut(
                title=str(q.get("title") or ""),
                quality=better_copy.quality_of(q)[1],
                state=better_copy.download_state(q),
                progress=better_copy.progress(q),
            )
            for q in queue
            if q.get("albumId") in (None, album_id)
        ]
    upgrades = (
        (
            await db.scalars(
                select(QualityUpgrade)
                .where(
                    QualityUpgrade.library_id == library_id,
                    QualityUpgrade.album_key == item_key,
                    QualityUpgrade.state.in_(("waiting", "importing"))
                    | (QualityUpgrade.updated_at > func.now() - better_copy.SHOWN),
                )
                .order_by(QualityUpgrade.created_at.desc(), QualityUpgrade.id.desc())
                .limit(3)
            )
        ).all()
        if copy.state == "found"
        else []
    )
    return LidarrCopyOut(
        state=copy.state,
        album_id=album_id,
        qualities=copy.qualities(),
        profile=str(copy.profile.get("name") or "") or None if copy.profile else None,
        aim=better_copy.aim(copy.profile) if copy.profile else None,
        wanted=copy.wanted(),
        downloading=downloading,
        upgrades=[
            LidarrUpgradeOut(title=u.title, quality=u.quality, state=u.state, note=u.note)
            for u in upgrades
        ],
    )


@router.get(
    "/library/albums/{item_key}/better-copy/releases",
    response_model=list[LidarrUpgradeReleaseOut],
    dependencies=[rate_limit("lidarr-releases", limit=20, window=60)],
)
async def better_releases(
    library_id: int, item_key: int, db: DbDep, user: UserDep, found: LidarrDep
) -> list[LidarrUpgradeReleaseOut]:
    """The copies of the album Lidarr's indexers have that are better than its files by their
    format, the best first (slow: Lidarr asks them all). Those Lidarr turns down for anything
    but their quality (another edition, say) are left out. One is chosen with
    POST …/better-copy/grab."""
    copy = await _look(db, user, found, library_id, item_key)
    album_id = _found(copy)
    try:
        releases = await found.client.releases(album_id)
    except lidarr.LidarrError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    better = [
        r for r in releases if r.get("guid") and copy.better(r) and better_copy.only_quality(r)
    ]
    better.sort(
        key=lambda r: (
            tuple(-n for n in better_copy.format_rank(better_copy.quality_of(r)[1])),
            -(r.get("seeders") or 0),
            -(r.get("size") or 0),
        )
    )
    return [
        LidarrUpgradeReleaseOut(**_release_out(r).model_dump(), profile_takes=copy.profile_takes(r))
        for r in better
    ]


@router.post(
    "/library/albums/{item_key}/better-copy/grab",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[rate_limit("lidarr-grab", limit=30, window=60)],
)
async def grab_better_copy(
    library_id: int,
    item_key: int,
    body: LidarrUpgradeGrabIn,
    db: DbDep,
    user: UserDep,
    found: LidarrDep,
) -> Response:
    """Have Lidarr download one of the better copies found. It's kept until it's in place: when
    Lidarr's profile doesn't rank it above the files, Lidarr holds the download back, and the
    worker has Lidarr import it anyway (and then stops Lidarr watching the album, which would
    swap it back). A copy chosen before for the album, not in place yet, is given up on."""
    copy = await _look(db, user, found, library_id, item_key)
    album_id = _found(copy)
    try:
        await found.client.grab(body.guid, body.indexer_id)
    except lidarr.LidarrError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    await db.execute(
        update(QualityUpgrade)
        .where(
            QualityUpgrade.library_id == library_id,
            QualityUpgrade.album_key == item_key,
            QualityUpgrade.state == "waiting",
        )
        .values(state="failed", note="Another copy was chosen.", updated_at=func.now())
    )
    db.add(
        QualityUpgrade(
            library_id=library_id,
            album_key=item_key,
            lidarr_album_id=album_id,
            user_id=user.id,
            title=body.title,
            quality=body.quality,
            state="waiting",
        )
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/library/albums/{item_key}/better-copy/search",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[rate_limit("lidarr-add", limit=60, window=60)],
)
async def search_better_copy(
    library_id: int, item_key: int, db: DbDep, user: UserDep, found: LidarrDep
) -> Response:
    """Have Lidarr look for a better copy by itself (while the files are below what its
    profile aims for): the album is monitored, so later ones come by themselves too."""
    copy = await _look(db, user, found, library_id, item_key)
    album_id = _found(copy)
    if not copy.wanted():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Lidarr's files are as good as its quality profile aims for: choose a copy instead.",
        )
    try:
        if not (copy.album or {}).get("monitored"):
            await found.client.monitor(album_id)
        await found.client.search(album_id)
    except lidarr.LidarrError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
