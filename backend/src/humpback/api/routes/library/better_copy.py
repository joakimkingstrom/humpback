"""A better copy of an album, through Lidarr (see humpback.better_copy): how good the copy
Lidarr has is, the better ones its indexers have, and asking it to look by itself."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Response, status

from humpback import better_copy, lidarr
from humpback.api.deps import DbDep, HttpDep, SettingsDep, UserDep
from humpback.api.ratelimit import rate_limit
from humpback.api.routes.libraries import get_connection
from humpback.api.routes.library.base import router
from humpback.api.routes.library.liner import _files, _tracks
from humpback.api.routes.lidarr import _release_out
from humpback.api.schemas import LidarrCopyOut, LidarrDownloadOut, LidarrReleaseOut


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
    return LidarrCopyOut(
        state=copy.state,
        album_id=album_id,
        qualities=copy.qualities(),
        profile=str(copy.profile.get("name") or "") or None if copy.profile else None,
        aim=better_copy.aim(copy.profile) if copy.profile else None,
        wanted=copy.wanted(),
        downloading=downloading,
    )


@router.get(
    "/library/albums/{item_key}/better-copy/releases",
    response_model=list[LidarrReleaseOut],
    dependencies=[rate_limit("lidarr-releases", limit=20, window=60)],
)
async def better_releases(
    library_id: int, item_key: int, db: DbDep, user: UserDep, found: LidarrDep
) -> list[LidarrReleaseOut]:
    """The copies of the album Lidarr's indexers have that are better than its files, the
    best first (slow: Lidarr asks them all). One is downloaded with POST /api/lidarr/releases,
    and put in place of the old files when it arrives."""
    copy = await _look(db, user, found, library_id, item_key)
    album_id = _found(copy)
    try:
        releases = await found.client.releases(album_id)
    except lidarr.LidarrError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    better = [r for r in releases if r.get("guid") and copy.better(r)]
    better.sort(key=lambda r: (-copy.place(r), -(r.get("seeders") or 0), -(r.get("size") or 0)))
    return [_release_out(r) for r in better]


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
