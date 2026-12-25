"""The plugin index: a list of plugins someone keeps, by default Humpback's own repository
(github.com/joakimkingstrom/humpback-plugins), set with PLUGIN_INDEX_URL. Each entry names
its file beside the index and the file's SHA-256, so what's added is exactly what the index
lists, and an update shows as a new SHA-256. Adding and updating are an admin's click;
nothing changes by itself. The worker looks once a day and tells the admins of updates."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urljoin

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from humpback.plugins.manifest import Kind, ManifestError, Pictures
from humpback.plugins.manifest import read as read_manifest

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from humpback.config import Settings

# (What `humpback plugin index` needs is only pydantic, as `humpback plugin check`: it runs
# from Humpback's base install, with no database or HTTP packages. Those are imported where
# they're used.)

FORMAT = 1
MOST = 500  # entries read from an index
INDEX_MOST = 1024 * 1024  # bytes
FRESH_FOR = 600.0  # seconds an index is kept before it's fetched again
UPDATE = "plugin-update:"  # + the plugin's id (a `stuck` notification, for admins)

_ID = r"[a-z0-9][a-z0-9-]{1,38}[a-z0-9]"


class IndexProblem(Exception):
    """The index can't be used, or doesn't list what was asked for."""


class Entry(BaseModel):
    """A plugin the index lists: what an admin sees before adding it, and its file, pinned."""

    model_config = ConfigDict(frozen=True)  # (fields a later format adds are left out)

    id: str = Field(pattern=f"^{_ID}$")
    file: str = Field(pattern=f"^plugins/{_ID}\\.json$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    name: str = Field(min_length=1, max_length=120)
    version: str = Field(min_length=1, max_length=20)
    author: str = Field(min_length=1, max_length=120)
    about: str = Field(default="", max_length=300)
    kind: Kind
    pictures: Pictures | None = None
    by: Literal["artist", "place", "album", "track", "all"]
    hosts: list[str] = Field(min_length=1, max_length=5)
    key: bool = False  # it needs a key of the admin's own


def build(folder: Path) -> dict[str, Any]:
    """An index of the plugins in `folder`/plugins (each `<id>.json`), as index.json holds it:
    what the index repository's check compares with the index.json it has. Raises
    ManifestError naming the first file that isn't a plugin Humpback can use."""
    listed = []
    for path in sorted((folder / "plugins").glob("*.json")):
        try:
            m, sha = read_manifest(path.read_bytes())
        except ManifestError as exc:
            raise ManifestError(f"plugins/{path.name}: {exc}") from exc
        if m.id != path.stem:
            raise ManifestError(f'plugins/{path.name}: its id is "{m.id}", so {m.id}.json.')
        entry = Entry(
            id=m.id,
            file=f"plugins/{path.name}",
            sha256=sha,
            name=m.name,
            version=m.version,
            author=m.author,
            about=m.about,
            kind=m.kind,
            pictures=m.answer.pictures,
            by=m.ask.by,
            hosts=m.hosts,
            key=m.key is not None,
        )
        listed.append(entry.model_dump(exclude_none=True))
    return {"humpback_plugin_index": FORMAT, "plugins": listed}


_kept: dict[str, tuple[float, list[Entry]]] = {}


def url_of(settings: Settings) -> str | None:
    return settings.plugin_index_url.strip() or None


def read(body: bytes) -> list[Entry]:
    """An index's entries. One this version can't read (a kind it doesn't know) is left out;
    an index that isn't one at all raises IndexProblem."""
    try:
        data: Any = json.loads(body)
    except ValueError as exc:
        raise IndexProblem("The plugin index isn't JSON.") from exc
    if not isinstance(data, dict) or data.get("humpback_plugin_index") != FORMAT:
        raise IndexProblem(f'It isn\'t a plugin index ("humpback_plugin_index": {FORMAT}).')
    listed = data.get("plugins")
    if not isinstance(listed, list):
        raise IndexProblem('The plugin index has no "plugins" list.')
    out: list[Entry] = []
    seen: set[str] = set()
    for item in listed[:MOST]:
        try:
            entry = Entry.model_validate(item)
        except ValidationError:
            continue
        if entry.id in seen or entry.file != f"plugins/{entry.id}.json":
            continue
        seen.add(entry.id)
        out.append(entry)
    return out


async def entries(settings: Settings, *, fresh: bool = False) -> list[Entry]:
    """What the index lists (kept for ten minutes unless `fresh`). Raises IndexProblem or
    DownloadError; there being no index (PLUGIN_INDEX_URL empty) is an empty list."""
    url = url_of(settings)
    if url is None:
        return []
    kept = _kept.get(url)
    if not fresh and kept is not None and time.monotonic() - kept[0] < FRESH_FOR:
        return kept[1]
    from humpback.plugins.download import download

    found = read(await download(url, INDEX_MOST, "The plugin index"))
    _kept[url] = (time.monotonic(), found)
    return found


def file_url(settings: Settings, entry: Entry) -> str:
    """Where an entry's file is: beside the index."""
    url = url_of(settings)
    assert url is not None
    return urljoin(url, entry.file)


async def fetch(settings: Settings, plugin_id: str) -> tuple[Entry, bytes, str]:
    """A plugin from the index, as it lists it now: its entry, its file (the SHA-256 checked)
    and where it was. Raises IndexProblem or DownloadError."""
    if url_of(settings) is None:
        raise IndexProblem("This server has no plugin index.")
    entry = next((e for e in await entries(settings, fresh=True) if e.id == plugin_id), None)
    if entry is None:
        raise IndexProblem("The plugin index doesn't list that plugin.")
    from humpback.plugins.download import download

    url = file_url(settings, entry)
    body = await download(url)
    if hashlib.sha256(body).hexdigest() != entry.sha256:
        raise IndexProblem(
            "The plugin's file isn't the one the index lists. The index may have just "
            "changed: try again in a few minutes."
        )
    return entry, body, url


async def tell_of_updates(db: AsyncSession, settings: Settings) -> int:
    """Tell the admins of each added plugin the index has another version of (once, until
    it's updated or removed). An index that can't be read changes nothing. Returns how many
    there are. Committed."""
    from humpback import notifications
    from humpback.plugins import store
    from humpback.plugins.download import DownloadError

    rows = await store.listed(db)
    if not rows or url_of(settings) is None:
        return 0
    try:
        listed = {e.id: e for e in await entries(settings, fresh=True)}
    except IndexProblem, DownloadError:
        return 0
    told = 0
    for row in rows:
        entry = listed.get(row.id)
        if entry is None or entry.sha256 == row.sha256:
            await notifications.unstuck(db, f"{UPDATE}{row.id}")
            continue
        try:
            name = store.manifest_of(row).name
        except ValueError:
            name = entry.name
        await notifications.stuck(
            db,
            f"{UPDATE}{row.id}",
            f"An update for {name}",
            f"Version {entry.version} is in the plugin index. Nothing changes until you "
            "update it in Settings → Services → Plugins.",
            store.LINK,
            level="info",
        )
        told += 1
    await db.commit()
    return told
