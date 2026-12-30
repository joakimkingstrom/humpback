"""The client of a library of Humpback's own (humpback.own_library): its pictures, its
files, its play queues and playlists, its ratings.

It has the pictures: an item's `thumb` is `/own/<sha1>`, a cover the music folder's scan
found in the files (embedded, or cover.jpg and artist.jpg beside them) and kept under
DATA_DIR.

It has the files: a track's `part_key` is `/own/part/<when the file changed>/<its path>`, and
the file comes from the media service (humpback.media), the one container that has the
music folder, in byte ranges. Playing, converting and previews read it from there.

And it has the play queues (humpback.own_queues) and each person's playlists
(humpback.own_playlists), answered in the shape Plex answered in (the player's routes were
written for that). What the player tells it (the timeline) is where plays are counted
(humpback.own_plays). A rating needs nothing sent anywhere: Humpback's own record of it is
the rating.

A Plex server's client (humpback.plex.server.PlexClient) is a different thing: it only
reads, for what's brought over."""

from __future__ import annotations

import asyncio
import io
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
from PIL import Image

from humpback import cover_words, media, own_playlists, own_plays, own_queues
from humpback.config import Settings
from humpback.db import get_sessionmaker
from humpback.errors import LibraryError
from humpback.history.duplicates import mark_duplicates
from humpback.tags.pictures import (
    THUMB_PX,
    PictureError,
    cover_path,
    keep_cover,
    original_size,
    prepare,
    thumbnail,
)

if TYPE_CHECKING:
    from humpback.levels import Measured

CONNECTION = "own"  # a connection's `connection_kind` to a library of our own
PICTURE = re.compile(r"^/own/([0-9a-f]{40})$")
# A picture a paired server has, of something it shares (humpback.federation.shared): kept
# here like our own once it's been fetched.
PEER_PICTURE = re.compile(r"^/own/p(\d+)/([0-9a-f]{40})$")
FULL = 1000  # from this size up, a picture is given as large as it's kept
POSTER = re.compile(r"^/playlists/(\d+)/composite(?:/\d+)?$")
PART = re.compile(r"^/own/part/\d+(/.+)$")


def thumb(sha1: str) -> str:
    return f"/own/{sha1}"


def part_key(file_path: str, mtime: float) -> str:
    """A track's file, as its `part_key`: the file's path as the media service sees it, and
    when it last changed (so what's kept of it, a converted copy, is made again when it does)."""
    return f"/own/part/{int(mtime)}/{file_path.lstrip('/')}"


def _keep(data_dir: Path, data: bytes, sha1: str) -> None:
    """Keep a fetched picture as our own are kept: a small copy and a bigger one."""
    try:
        thumbnail(data_dir, data, sha1)
    except PictureError as exc:
        raise LibraryError("not an image Humpback can read", 404) from exc
    keep_cover(data_dir, data, sha1)


class LibraryClient:
    def __init__(
        self, settings: Settings, http: httpx.AsyncClient, library_id: int = 0, user_id: int = 0
    ) -> None:
        self._settings = settings
        self._http = http
        self._library_id = library_id
        self._user_id = user_id
        # Where the person asking is playing (the timeline's route says): kept with a play.
        self.where: own_plays.Where | None = None

    def _picture(self, path: str, size: int) -> Path:
        found = PICTURE.match(path)
        file = cover_path(self._settings.data_dir, found[1], size) if found else None
        poster = POSTER.match(path)
        if poster:  # a playlist's image
            file = own_playlists.poster_path(self._settings.data_dir, int(poster[1]))
            file = file if file.is_file() else None
        if file is None:
            raise LibraryError("No such picture", 404)
        return file

    async def _ours(self, path: str) -> str:
        """`path`, as one of our own pictures: one a paired server has is fetched from it the
        first time it's asked for, and kept."""
        found = PEER_PICTURE.match(path)
        if not found:
            return path
        sha1 = found[2]
        if cover_path(self._settings.data_dir, sha1, FULL) is None:
            from humpback.db.models import Peer
            from humpback.federation import keys, shared
            from humpback.federation.pairing import PairingError
            from humpback.security.crypto import token_cipher

            async with get_sessionmaker()() as db:
                peer = await db.get(Peer, int(found[1]))
                me = await keys.ours(db, token_cipher(self._settings))
                await db.commit()
            if peer is None:
                raise LibraryError("No such picture", 404)
            try:
                data = await shared.fetch_picture(self._http, me, peer, sha1)
            except PairingError as exc:
                raise LibraryError(str(exc), 404) from exc
            await asyncio.to_thread(_keep, self._settings.data_dir, data, sha1)
        return thumb(sha1)

    async def photo(self, path: str, size: int) -> tuple[bytes, str]:
        """The picture at about `size` pixels: the small copy when that's enough; at the
        largest size asked for anywhere (FULL and up), the kept copy as it is, however large
        the admin has them kept; in between, the kept copy made smaller, so a page of covers
        isn't a page of full-size pictures. A covered cover is drawn from it."""
        if found := cover_words.COVERED.match(path):
            return await self._covered(found[1], size), "image/jpeg"
        path = await self._ours(path)
        file = self._picture(path, size)
        data = await asyncio.to_thread(file.read_bytes)
        if THUMB_PX < size < FULL or (size < FULL and POSTER.match(path)):
            data = await asyncio.to_thread(prepare, data, size)
        return data, "image/jpeg"

    async def _covered(self, digest: str, size: int) -> bytes:
        """A cover with its words hidden (never with them showing: none, when it isn't known
        where they are)."""
        async with get_sessionmaker()() as db:
            boxes = await cover_words.covered(db, digest)
        if boxes is None:
            raise LibraryError("No such picture", 404)
        file = self._picture(thumb(digest), max(size, THUMB_PX + 1))
        data = await asyncio.to_thread(file.read_bytes)
        return await asyncio.to_thread(
            lambda: cover_words.hide(prepare(data, min(size, FULL)), boxes)
        )

    async def image(self, path: str, max_bytes: int = 40 * 1024 * 1024) -> bytes:
        return await asyncio.to_thread(self._picture(await self._ours(path), FULL).read_bytes)

    async def image_size(self, path: str, max_bytes: int = 4 * 1024 * 1024) -> tuple[int, int]:
        """The picture's own size: as it is in the files, not as kept (a 3000 px cover is
        kept at 1000 unless the admin chose otherwise)."""
        found = PICTURE.match(await self._ours(path))
        if found and (size := original_size(self._settings.data_dir, found[1])) is not None:
            return size
        data = await self.image(path)
        try:
            with Image.open(io.BytesIO(data)) as picture:
                return picture.size
        except Exception as exc:  # Pillow raises many kinds for broken images
            raise LibraryError("not an image Humpback can read") from exc

    # --- the files ------------------------------------------------------------------------

    def stream_part(
        self, part_key: str, *, byte_range: str | None = None, player: str | None = None
    ) -> Any:
        """The track's file from the media service, as a streaming response (an async context
        manager), whole or the bytes `byte_range` (a Range header) asks for."""
        found = PART.match(part_key)
        if not found or ".." in part_key:
            raise LibraryError("not a music file's path")
        headers = {"Accept-Encoding": "identity"}
        if byte_range:
            headers["Range"] = byte_range
        return self._http.stream(
            "GET",
            media.signed_url(self._settings, found[1]),
            headers=headers,
            timeout=httpx.Timeout(60.0, connect=10.0),
            follow_redirects=False,
        )

    async def levels(
        self, item_key: int, points: int = 128, *, again: bool = False
    ) -> Measured | None:
        """A track's loudness along it, and how its intro and ending go, read from its own
        file the first time it's asked for and kept (humpback.levels); with `again`, read
        again whatever's kept. None when it has no file, or it can't be read."""
        from humpback import levels
        from humpback.db.models import Track

        async with get_sessionmaker()() as db:
            track = await db.get(Track, (self._library_id, item_key))
            part = track.part_key if track is not None else None
        found = PART.match(part) if part else None
        if not part or not found or ".." in part:
            return None
        return await levels.of_file(self._settings, self, part, again=again)

    # --- play queues (humpback.own_queues) -----------------------------------------------

    async def create_play_queue(
        self, uri: str, *, shuffle: bool = False, start_key: int | None = None, player: str
    ) -> dict[str, Any]:
        async with get_sessionmaker()() as db:
            made = await own_queues.create(
                db, self._library_id, self._user_id, uri, shuffle=shuffle, start_key=start_key
            )
            await db.commit()
            return made

    async def play_queue(
        self, queue_id: int, *, center: int | None = None, window: int = 30, player: str
    ) -> dict[str, Any]:
        async with get_sessionmaker()() as db:
            return await own_queues.read(
                db, self._library_id, self._user_id, queue_id, center=center, window=window
            )

    async def play_queue_add(
        self, queue_id: int, uri: str, *, after: int | None = None, player: str
    ) -> dict[str, Any]:
        async with get_sessionmaker()() as db:
            out = await own_queues.add(
                db, self._library_id, self._user_id, queue_id, uri, after=after
            )
            await db.commit()
            return out

    async def play_queue_move(
        self, queue_id: int, item_id: int, *, after: int | None, player: str
    ) -> dict[str, Any]:
        async with get_sessionmaker()() as db:
            out = await own_queues.move(
                db, self._library_id, self._user_id, queue_id, item_id, after=after
            )
            await db.commit()
            return out

    async def play_queue_shuffle(self, queue_id: int, on: bool, *, player: str) -> dict[str, Any]:
        async with get_sessionmaker()() as db:
            out = await own_queues.shuffle(db, self._library_id, self._user_id, queue_id, on)
            await db.commit()
            return out

    async def play_queue_remove(self, queue_id: int, item_id: int, *, player: str) -> None:
        async with get_sessionmaker()() as db:
            await own_queues.remove(db, self._library_id, self._user_id, queue_id, item_id)
            await db.commit()

    async def timeline(self, params: dict[str, Any], *, player: str) -> None:
        """What the player is doing: which item is playing, and a play once it's one."""
        queue_id, item_id = params.get("playQueueID"), params.get("playQueueItemID")
        if not isinstance(queue_id, int) or not isinstance(item_id, int):
            return
        async with get_sessionmaker()() as db:
            started = await own_plays.told(
                db,
                self._library_id,
                self._user_id,
                queue_id,
                item_id,
                time_ms=int(params.get("time") or 0),
                duration_ms=int(params.get("duration") or 0),
                heard_at=await own_plays.placed(db, self._settings, self._library_id, self.where),
            )
            await db.commit()
            if started is None:
                return
            await mark_duplicates(db, self._user_id, started)
            await db.commit()
        from humpback.worker import enqueue_listen_counts, enqueue_listenbrainz

        await enqueue_listenbrainz([self._user_id])
        await enqueue_listen_counts([self._user_id])

    # --- playlists (humpback.own_playlists) ------------------------------------------------

    async def create_playlist(self, title: str, machine_id: str, item_keys: list[int]) -> int:
        async with get_sessionmaker()() as db:
            key = await own_playlists.create(db, self._library_id, self._user_id, title, item_keys)
            await db.commit()
            return key

    async def add_to_playlist(self, key: int, machine_id: str, item_keys: list[int]) -> None:
        async with get_sessionmaker()() as db:
            await own_playlists.add(db, self._library_id, self._user_id, key, item_keys)
            await db.commit()

    async def audio_playlists(self) -> list[dict[str, Any]]:
        async with get_sessionmaker()() as db:
            return await own_playlists.listed(db, self._library_id, self._user_id)

    async def playlist_item_keys(self, key: int) -> list[int]:
        async with get_sessionmaker()() as db:
            return await own_playlists.track_keys(db, self._library_id, self._user_id, key)

    async def clear_playlist(self, key: int) -> None:
        async with get_sessionmaker()() as db:
            await own_playlists.clear(db, self._library_id, self._user_id, key)
            await db.commit()

    async def rename_playlist(self, key: int, title: str, summary: str | None) -> None:
        async with get_sessionmaker()() as db:
            await own_playlists.rename(db, self._library_id, self._user_id, key, title, summary)
            await db.commit()

    async def delete_playlist(self, key: int) -> None:
        async with get_sessionmaker()() as db:
            await own_playlists.delete(
                db, self._library_id, self._user_id, key, self._settings.data_dir
            )
            await db.commit()

    async def upload_poster(self, item_key: int, image: bytes) -> None:
        """A playlist's image (an artist's or album's goes by humpback.own_pictures)."""
        async with get_sessionmaker()() as db:
            await own_playlists.pictured(db, self._library_id, self._user_id, item_key)
            file = own_playlists.poster_path(self._settings.data_dir, item_key)
            await asyncio.to_thread(file.parent.mkdir, parents=True, exist_ok=True)
            await asyncio.to_thread(file.write_bytes, image)
            await db.commit()

    # --- ratings ----------------------------------------------------------------------------

    async def rate(self, item_key: int, rating: float | None) -> None:
        """Nothing to tell anyone: the caller's own record of the rating is the rating."""
