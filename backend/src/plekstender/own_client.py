"""What stands where a Plex server's client does, for a library of Plekstender's own
(plekstender.own_library): the code that asks "the server" for something gets it from
Plekstender itself where it has it, and a plain "not there" where it doesn't (yet).

So far it has the pictures: an item's `thumb` is `/own/<sha1>`, a cover the music folder's scan
found in the files (embedded, or cover.jpg and artist.jpg beside them) and kept under
DATA_DIR. Everything else Plex would be asked (playing, rating, playlists on the server,
what sounds alike) answers as a server that doesn't have it, which every caller already
copes with: it's what a Plex server that's away looks like."""

from __future__ import annotations

import asyncio
import io
import re
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from plekstender.config import Settings
from plekstender.plex.server import PlexServerClient
from plekstender.plex.tv import PlexError
from plekstender.tags.pictures import THUMB_PX, cover_path, prepare

CONNECTION = "own"  # a connection's `connection_kind` to a library of our own
PICTURE = re.compile(r"^/own/([0-9a-f]{40})$")
FULL = 1000  # from this size up, a picture is given as large as it's kept


def thumb(sha1: str) -> str:
    return f"/own/{sha1}"


class OwnClient(PlexServerClient):
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        super().__init__(settings, http, "", "")

    async def _request(self, path: str, **_: Any) -> httpx.Response:
        raise PlexError("This library isn't on a Plex server", 404)

    def _picture(self, path: str, size: int) -> Path:
        found = PICTURE.match(path)
        file = cover_path(self._settings.data_dir, found[1], size) if found else None
        if file is None:
            raise PlexError("No such picture", 404)
        return file

    async def photo(self, path: str, size: int) -> tuple[bytes, str]:
        """The picture at about `size` pixels: the small copy when that's enough; at the
        largest size asked for anywhere (FULL and up), the kept copy as it is, however large
        the admin has them kept; in between, the kept copy made smaller, so a page of covers
        isn't a page of full-size pictures."""
        file = self._picture(path, size)
        data = await asyncio.to_thread(file.read_bytes)
        if THUMB_PX < size < FULL:
            data = await asyncio.to_thread(prepare, data, size)
        return data, "image/jpeg"

    async def image(self, path: str, max_bytes: int = 40 * 1024 * 1024) -> bytes:
        return await asyncio.to_thread(self._picture(path, FULL).read_bytes)

    async def image_size(self, path: str, max_bytes: int = 4 * 1024 * 1024) -> tuple[int, int]:
        data = await self.image(path)
        try:
            with Image.open(io.BytesIO(data)) as picture:
                return picture.size
        except Exception as exc:  # Pillow raises many kinds for broken images
            raise PlexError("not an image Plekstender can read") from exc
