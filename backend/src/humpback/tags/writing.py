"""Writing what the library knows into the music files by itself: when, and which fields.

The person chooses when (Settings → Metadata): only when asked ("Write now", or the tag
editor's "Fill in from the library"), after each scan and lookup, or on a schedule (daily or
weekly, at an hour of their own time zone). And, field by field, whether a field is written
at all, into empty tags only, or over what a file says too. Fields that say which track,
album or artist a file is are never written by themselves (humpback.tags.fill.IDENTITY).

What's written is worked out as the editor's "Fill in from the library" does
(humpback.tags.fill), for every file in the folders whose files may be changed, and recorded
as one change set: in the history, undoable and stoppable like any other edit. Ratings are
those of the person who chose the settings. One more field is a picture: the cover chosen here
for an album (humpback.own_pictures), embedded in its files at `MAX_PX` (`PICTURE`).
"""

from __future__ import annotations

import asyncio
import dataclasses
import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import music_folders, notifications
from humpback.db.instance import get_instance_value, put_instance_value
from humpback.db.models import Library, MediaFile, TagChange, TagChangeSet, Track
from humpback.tags import fill
from humpback.tags.pictures import MAX_PX, PictureError, cover_file, prepare, sha1
from humpback.tags.read import COVERS_READER
from humpback.tags.write import stored

KEY = "tags.writing"
LAST_KEY = "tags.writing.last"

When = Literal["demand", "after", "schedule"]
WHEN: tuple[When, ...] = ("demand", "after", "schedule")
MODES = ("fill", "overwrite")
# The cover chosen here for an album, embedded in its files (off unless chosen).
PICTURE = "picture"
# What may be written by itself: everything filled in but what says which track it is, and
# the chosen cover.
FIELDS = (*(f for f in fill.FIELDS if f not in fill.IDENTITY), PICTURE)
DEFAULT: dict[str, Any] = {
    "when": "demand",
    "every": "day",
    "weekday": 0,  # Monday
    "hour": 3,
    "tz": "UTC",
    "fields": {
        "date": "fill",
        "genre": "fill",
        "label": "fill",
        "musicbrainz_albumtype": "fill",
        "originalartist": "fill",
        "musicbrainz_originalartistid": "fill",
    },
    "by": None,
}
CHUNK = 2000
# A file job a run at most: the next run goes on from there.
MOST = 50_000


async def settings(db: AsyncSession) -> dict[str, Any]:
    return DEFAULT | (await get_instance_value(db, KEY) or {})


async def set_settings(db: AsyncSession, value: dict[str, Any]) -> dict[str, Any]:
    """Store new settings (only what's given changes). Raises ValueError for what can't be."""
    now = await settings(db)
    out = now | {k: v for k, v in value.items() if v is not None}
    if out["when"] not in WHEN:
        raise ValueError(f"Unknown when: {out['when']!r}")
    if out["every"] not in ("day", "week"):
        raise ValueError("Every day or every week.")
    if not (0 <= int(out["hour"]) <= 23 and 0 <= int(out["weekday"]) <= 6):
        raise ValueError("Not an hour of a day of the week.")
    try:
        ZoneInfo(str(out["tz"]))
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Unknown time zone {out['tz']!r}.") from exc
    for field, mode in out["fields"].items():
        if field not in FIELDS or mode not in MODES:
            raise ValueError(f"{field} can't be written by itself as {mode!r}.")
    await put_instance_value(db, KEY, out)
    return out


def due(chosen: dict[str, Any], now: dt.datetime, last: dt.datetime | None) -> bool:
    """On a schedule: whether this is the hour (and day) chosen, in the person's time zone,
    and it hasn't run in it already."""
    if chosen["when"] != "schedule":
        return False
    local = now.astimezone(ZoneInfo(chosen["tz"]))
    if local.hour != int(chosen["hour"]):
        return False
    if chosen["every"] == "week" and local.weekday() != int(chosen["weekday"]):
        return False
    return last is None or now - last > dt.timedelta(hours=2)


async def last_run(db: AsyncSession) -> dict[str, Any] | None:
    return await get_instance_value(db, LAST_KEY)


@dataclass
class Repeats:
    """What an automatic write left out because it's been written (or failed) before: `stuck`,
    the ones whose last change was that same value, so it didn't stay or couldn't be written
    (not ones changed back since, by an undo or an edit)."""

    left_out: int = 0
    stuck: list[tuple[str, str]] = dataclasses.field(default_factory=list)  # (field, path)


def _same(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


async def _written_before(
    db: AsyncSession, file_ids: list[int]
) -> dict[tuple[int, str], tuple[set[str], str]]:
    """Per file and field: the values written or tried before, and the last one."""
    out: dict[tuple[int, str], tuple[set[str], str]] = {}
    rows = await db.execute(
        select(TagChange.media_file_id, TagChange.field, TagChange.new_value)
        .where(
            TagChange.media_file_id.in_(file_ids),
            TagChange.status.in_(("applied", "failed")),
        )
        .order_by(TagChange.id)
    )
    for file_id, name, value in rows:
        tried, _ = out.get((file_id, name), (set(), ""))
        tried.add(_same(value))
        out[(file_id, name)] = (tried, _same(value))
    return out


async def plan(
    db: AsyncSession,
    library: Library,
    chosen: dict[str, Any],
    by: int | None = None,
    data_dir: Path | None = None,
    repeats: Repeats | None = None,
) -> list[dict[str, Any]]:
    """The changes the settings make: per file, each field switched on whose tag is empty (or,
    overwriting, says something else), in the folders whose files may be changed. Ratings:
    `by`'s, else those of whoever chose the settings. Chosen covers need `data_dir` (where
    they're kept). With `repeats` (an automatic write): a value written or tried before isn't
    again, so one that doesn't stay in a file isn't written into it over and over."""
    modes = {f: m for f, m in chosen["fields"].items() if f in FIELDS and m in MODES}
    if not modes:
        return []
    shut = await music_folders.locked(db, library)
    covers = await _chosen_covers(db, library.id, data_dir) if PICTURE in modes else None
    out: list[dict[str, Any]] = []
    after = 0
    while len(out) < MOST:
        files = list(
            await db.scalars(
                select(MediaFile)
                .where(
                    MediaFile.library_id == library.id,
                    MediaFile.id > after,
                    MediaFile.error.is_(None),
                    MediaFile.item_key.is_not(None),
                )
                .order_by(MediaFile.id)
                .limit(CHUNK)
            )
        )
        if not files:
            break
        after = files[-1].id
        files = [f for f in files if f.folder_id not in shut]
        offered = await fill.offers(db, library.id, files, by or chosen.get("by"))
        found: list[dict[str, Any]] = []
        if PICTURE in modes and covers is not None:
            found += await _covers(db, library.id, files, covers, modes[PICTURE])
        for media in files:
            for field, new in offered.get(media.id, {}).items():
                mode = modes.get(field)
                old = stored(media, field)
                if mode is None or (mode == "fill" and old is not None):
                    continue
                found.append(
                    {
                        "media_file_id": media.id,
                        "folder_id": media.folder_id,
                        "path": media.path,
                        "item_key": media.item_key,
                        "field": field,
                        "old_value": old,
                        "new_value": new,
                        "status": "pending",
                    }
                )
        if repeats is not None and found:
            before = await _written_before(db, sorted({c["media_file_id"] for c in found}))
            fresh = []
            for c in found:
                tried, last = before.get((c["media_file_id"], c["field"]), (set(), ""))
                value = _same(c["new_value"])
                if value not in tried:
                    fresh.append(c)
                    continue
                repeats.left_out += 1
                if value == last:
                    repeats.stuck.append((c["field"], c["path"]))
            found = fresh
        out += found
        db.expunge_all()  # (a chunk's files aren't needed again)
    return out[:MOST]


@dataclass(frozen=True)
class _Cover:
    sha1: str  # the chosen picture
    written: str  # the picture a file has once it's embedded (made smaller, as JPEG)


def _embedded_as(data_dir: Path, digest: str) -> _Cover | None:
    try:
        data = cover_file(data_dir, digest).read_bytes()
        return _Cover(digest, sha1(prepare(data, MAX_PX)))
    except OSError, PictureError:
        return None


async def _chosen_covers(
    db: AsyncSession, library_id: int, data_dir: Path | None
) -> dict[int, _Cover]:
    """The covers chosen here, by album, with what a file has once one's embedded (so a file
    that has it already is left alone). None kept: none."""
    from humpback import own_pictures

    if data_dir is None:
        return {}
    chosen = await own_pictures.chosen(db, library_id, "album")
    digests = {thumb.removeprefix("/own/") for thumb in chosen.values()}
    made = await asyncio.to_thread(
        lambda: {d: c for d in digests if (c := _embedded_as(data_dir, d)) is not None}
    )
    return {
        album: made[thumb.removeprefix("/own/")]
        for album, thumb in chosen.items()
        if thumb.removeprefix("/own/") in made
    }


async def _covers(
    db: AsyncSession,
    library_id: int,
    files: list[MediaFile],
    covers: dict[int, _Cover],
    mode: str,
) -> list[dict[str, Any]]:
    """The chosen covers' changes for these files: into files with none (or, overwriting,
    another), never twice. Files scanned before covers were described are left out: what's
    in them isn't known."""
    keys = {f.item_key for f in files if f.item_key is not None}
    if not covers or not keys:
        return []
    rows = await db.execute(
        select(Track.item_key, Track.album_item_key).where(
            Track.library_id == library_id, Track.item_key.in_(keys)
        )
    )
    albums: dict[int, int | None] = {key: album for key, album in rows}
    out = []
    for media in files:
        album = albums.get(media.item_key) if media.item_key is not None else None
        cover = covers.get(album) if album is not None else None
        if cover is None or media.reader < COVERS_READER:
            continue
        current = (media.cover or {}).get("sha1") if media.has_cover else None
        if current in (cover.sha1, cover.written) or (mode == "fill" and current is not None):
            continue
        out.append(
            {
                "media_file_id": media.id,
                "folder_id": media.folder_id,
                "path": media.path,
                "item_key": media.item_key,
                "field": PICTURE,
                "old_value": current,
                "new_value": {"from": "chosen", "sha1": cover.sha1, "max_px": MAX_PX},
                "status": "pending",
            }
        )
    return out


async def busy(db: AsyncSession, library_id: int) -> bool:
    """A change set of the files waiting or being written: none is added beside it."""
    return (
        await db.scalar(
            select(TagChangeSet.id)
            .where(
                TagChangeSet.library_id == library_id,
                TagChangeSet.status.in_(("queued", "running")),
            )
            .limit(1)
        )
    ) is not None


async def _tell(db: AsyncSession, repeats: Repeats) -> None:
    """The admins are told of the tags that don't stay written, until none is left out."""
    if not repeats.stuck:
        await notifications.unstuck(db, "tags")
        return
    name, path = repeats.stuck[0]
    count = len(repeats.stuck)
    files = len({p for _, p in repeats.stuck})
    await notifications.stuck(
        db,
        "tags",
        "Some tags don't stay written",
        f"{count} {'tag' if count == 1 else 'tags'} in {files} "
        f"{'file' if files == 1 else 'files'} read differently after Humpback wrote them, or "
        f"couldn't be written. So they aren't written by themselves again. The first is in "
        f"{path} ({_NAMES.get(name, name)}). Write now (Settings → humpback.network → "
        "Metadata) tries them again.",
        "/settings/common/network/metadata",
        level="warning",
    )


async def write(
    db: AsyncSession, library: Library, user_id: int | None = None, data_dir: Path | None = None
) -> TagChangeSet | None:
    """Record what the settings would write as one change set (queue it with
    humpback.worker.enqueue_tag_changes). None: nothing to write, changing files is off, or
    another edit is still being written. `user_id`: someone asked ("Write now"); else it's
    written by itself."""
    if not library.tag_editing or await busy(db, library.id):
        return None
    chosen = await settings(db)
    repeats = Repeats() if user_id is None else None
    changes = await plan(db, library, chosen, user_id, data_dir, repeats)
    if repeats is not None:
        await _tell(db, repeats)
    now = dt.datetime.now(dt.UTC)
    if not changes:
        await put_instance_value(
            db, LAST_KEY, {"at": now.isoformat(), "set_id": None, "changes": 0}
        )
        await db.commit()
        return None
    files = len({c["media_file_id"] for c in changes})
    names = sorted({c["field"] for c in changes}, key=FIELDS.index)
    what = ", ".join(_NAMES.get(n, n) for n in names)
    change_set = TagChangeSet(
        library_id=library.id,
        user_id=user_id,
        kind="edit",
        description=(
            f"{'Written from the library' if user_id else 'Written automatically'}: {what} "
            f"({files} {'file' if files == 1 else 'files'})"
        ),
    )
    db.add(change_set)
    await db.flush()
    for c in changes:
        c["change_set_id"] = change_set.id
    for start in range(0, len(changes), CHUNK):
        await db.execute(insert(TagChange).values(changes[start : start + CHUNK]))
    await put_instance_value(
        db, LAST_KEY, {"at": now.isoformat(), "set_id": change_set.id, "changes": len(changes)}
    )
    await db.commit()
    return change_set


_NAMES = {
    "date": "dates",
    "genre": "genres",
    "label": "labels",
    "musicbrainz_albumtype": "release types",
    "originalartist": "original artists",
    "musicbrainz_originalartistid": "original artists' IDs",
    "rating": "ratings",
    PICTURE: "chosen covers",
}
