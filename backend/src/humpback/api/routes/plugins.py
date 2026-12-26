"""Plugins (humpback.plugins): admins add them (from the plugin index, an address or a file),
switch them on, give them their key, check them, update them from the index, and remove
them. Everyone can see which are on, to name what they found."""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, select

from humpback import notifications
from humpback.api.deps import AdminDep, DbDep, SettingsDep, UserDep
from humpback.api.schemas import (
    PluginAddressIn,
    PluginChangeIn,
    PluginCheckOut,
    PluginFileIn,
    PluginFromIndexIn,
    PluginIndexEntryOut,
    PluginIndexOut,
    PluginInUseOut,
    PluginKeyOut,
    PluginOut,
)
from humpback.db.models import (
    AboutText,
    AlbumRating,
    LiveSeen,
    LiveSettings,
    LiveShow,
    NewsFeed,
    Plugin,
    TrackLyrics,
)
from humpback.plugins import asking, index, kinds, run, store
from humpback.plugins.download import DownloadError, download
from humpback.plugins.manifest import ManifestError

router = APIRouter(prefix="/api/admin/plugins", tags=["admin"])
in_use_router = APIRouter(prefix="/api/about", tags=["about"])

# What a check asks about: a well-known album and artist, and a place when the admin has
# none of their own set for gigs.
CHECK_ALBUM = {
    "album.mbid": "b1392450-e666-3926-a536-22c65f834433",
    "album.title": "OK Computer",
    "artist.name": "Radiohead",
    "artist.mbid": "a74b1b7f-71a5-4011-9441-d0b5e4122711",
}
CHECK_ARTIST = {"artist.name": "Radiohead", "artist.mbid": "a74b1b7f-71a5-4011-9441-d0b5e4122711"}
CHECK_TRACK = {
    **CHECK_ARTIST,
    "track.title": "Karma Police",
    "track.mbid": "",  # (none to hand: a plugin asking by it finds nothing here)
    "track.duration_s": "264",
    "album.title": "OK Computer",
}
LONDON = (51.5074, -0.1278, 100)


def _out(row: Plugin) -> PluginOut:
    m = store.manifest_of(row)
    today = dt.datetime.now(dt.UTC).date()
    return PluginOut(
        id=row.id,
        name=m.name,
        version=m.version,
        author=m.author,
        about=m.about,
        homepage=m.homepage,
        kind=m.kind,
        pictures=m.answer.pictures,
        by=m.ask.by,
        hosts=m.hosts,
        attribution=m.attribution,
        key=PluginKeyOut(label=m.key.label, where=m.key.where) if m.key else None,
        has_key=bool(row.key_enc),
        on=row.on,
        origin=row.origin,
        origin_url=row.origin_url,
        sha256=row.sha256,
        may_pass_on=m.shared.may_pass_on,
        terms=m.shared.terms,
        added_at=row.added_at,
        asked_at=row.asked_at,
        error=row.error,
        used_today=row.used if row.used_on == today else 0,
        most_per_day=m.ask.most_per_day,
    )


async def _found(db: DbDep, plugin_id: str) -> Plugin:
    row = await db.get(Plugin, plugin_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "There's no such plugin.")
    return row


@router.get("", response_model=list[PluginOut])
async def plugins(db: DbDep, _: AdminDep) -> list[PluginOut]:
    out = []
    for row in await store.listed(db):
        try:
            out.append(_out(row))
        except ValueError:
            continue  # (one this version can't read any more)
    return out


def _failed(exc: DownloadError | index.IndexProblem) -> HTTPException:
    if isinstance(exc, DownloadError):
        return HTTPException(exc.status, str(exc))
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


async def _added(db: DbDep, body: bytes | str, origin: str, url: str | None) -> PluginOut:
    try:
        row = await store.add(db, body, origin, url)
    except ManifestError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await db.commit()
    await db.refresh(row)
    return _out(row)


@router.post("/address", response_model=PluginOut, status_code=status.HTTP_201_CREATED)
async def add_from_address(body: PluginAddressIn, db: DbDep, _: AdminDep) -> PluginOut:
    """A plugin from its address (off until it's switched on)."""
    url = body.url.strip()
    try:
        file = await download(url)
    except DownloadError as exc:
        raise _failed(exc) from exc
    return await _added(db, file, "address", url)


@router.post("/file", response_model=PluginOut, status_code=status.HTTP_201_CREATED)
async def add_from_file(body: PluginFileIn, db: DbDep, _: AdminDep) -> PluginOut:
    """A plugin from its file (off until it's switched on)."""
    return await _added(db, body.text, "file", None)


@router.get("/index", response_model=PluginIndexOut)
async def plugin_index(db: DbDep, settings: SettingsDep, _: AdminDep) -> PluginIndexOut:
    """What the plugin index lists (fetched at most every ten minutes), each with whether
    it's added here and whether the index has another version of it."""
    url = index.url_of(settings)
    try:
        listed = await index.entries(settings)
    except (DownloadError, index.IndexProblem) as exc:
        return PluginIndexOut(url=url, plugins=[], error=str(exc))
    added = {row.id: row.sha256 for row in await store.listed(db)}
    return PluginIndexOut(
        url=url,
        plugins=[
            PluginIndexEntryOut(
                **e.model_dump(exclude={"file"}),
                added=e.id in added,
                update=e.id in added and added[e.id] != e.sha256,
            )
            for e in listed
        ],
        error=None,
    )


@router.post("/index", response_model=PluginOut, status_code=status.HTTP_201_CREATED)
async def add_from_index(
    body: PluginFromIndexIn, db: DbDep, settings: SettingsDep, _: AdminDep
) -> PluginOut:
    """A plugin from the index, as it lists it now (off until it's switched on)."""
    try:
        _entry, file, url = await index.fetch(settings, body.id)
    except (DownloadError, index.IndexProblem) as exc:
        raise _failed(exc) from exc
    return await _added(db, file, "index", url)


@router.post("/{plugin_id}/update", response_model=PluginOut)
async def update_from_index(
    plugin_id: str, db: DbDep, settings: SettingsDep, _: AdminDep
) -> PluginOut:
    """The version the index lists now, in place of the one added (from the index or not).
    Its key and switch are kept; it's switched off if it now needs a key it hasn't got."""
    row = await _found(db, plugin_id)
    try:
        _entry, file, url = await index.fetch(settings, plugin_id)
        store.replace(row, file, "index", url)
    except (DownloadError, index.IndexProblem) as exc:
        raise _failed(exc) from exc
    except ManifestError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await notifications.unstuck(db, f"plugin:{plugin_id}")
    await notifications.unstuck(db, f"{index.UPDATE}{plugin_id}")
    await db.commit()
    if store.manifest_of(row).kind == "news" and row.on:
        from humpback.worker import enqueue_news_refresh

        await enqueue_news_refresh()
    await db.refresh(row)
    return _out(row)


@router.put("/{plugin_id}", response_model=PluginOut)
async def change(
    plugin_id: str, body: PluginChangeIn, db: DbDep, settings: SettingsDep, _: AdminDep
) -> PluginOut:
    """Switch it on or off, and set or take away its key."""
    row = await _found(db, plugin_id)
    if body.key is not None:
        store.set_key(row, settings, body.key.strip() or None)
    if body.on is not None:
        manifest = store.manifest_of(row)
        if body.on and manifest.key is not None and not row.key_enc:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"{manifest.name} needs its {manifest.key.label} first."
            )
        row.on = body.on
        if not body.on:
            await notifications.unstuck(db, f"plugin:{plugin_id}")
    await db.commit()
    if body.on is not None and store.manifest_of(row).kind == "news":
        from humpback.worker import enqueue_news_refresh

        await enqueue_news_refresh()  # (its stories now, or gone now)
    await db.refresh(row)
    return _out(row)


@router.delete("/{plugin_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(plugin_id: str, db: DbDep, _: AdminDep) -> None:
    """The plugin, and everything it found (but not pictures chosen from it: those are the
    library's)."""
    row = await _found(db, plugin_id)
    source = f"plugin:{plugin_id}"
    await db.execute(delete(AlbumRating).where(AlbumRating.source == source))
    await db.execute(delete(LiveShow).where(LiveShow.source == source))
    await db.execute(delete(LiveSeen).where(LiveSeen.source == source))
    await db.execute(delete(AboutText).where(AboutText.source == source))
    # (Lyrics it found are looked up again, as if never found.)
    await db.execute(delete(TrackLyrics).where(TrackLyrics.source == source))
    await db.execute(delete(NewsFeed).where(NewsFeed.url == source))  # (and its stories)
    await notifications.unstuck(db, source)
    await notifications.unstuck(db, f"{index.UPDATE}{plugin_id}")
    await db.delete(row)
    await db.commit()


def _plain(values: dict[str, Any]) -> dict[str, Any]:
    """A result's fields as JSON: a date as "2027-03-01 20:00"."""
    out: dict[str, Any] = {}
    for name, value in values.items():
        if isinstance(value, tuple):
            day, time = value
            out[name] = f"{day.isoformat()} {time}" if time else day.isoformat()
        else:
            out[name] = value
    return out


@router.post("/{plugin_id}/check", response_model=PluginCheckOut)
async def check(
    plugin_id: str, db: DbDep, settings: SettingsDep, admin: AdminDep
) -> PluginCheckOut:
    """Ask it once, about something well known, and say what it found (one of the day's
    requests). It needn't be on, but needs its key."""
    row = await _found(db, plugin_id)
    manifest = store.manifest_of(row)
    key = store.key_of(row, settings)
    if manifest.key is not None and key is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Give it its {manifest.key.label} first.")
    plugin = store.Active(row, manifest, key)
    if manifest.kind == "album_rating" or (
        manifest.kind in ("text", "picture") and manifest.ask.by == "album"
    ):
        values, asked_for = CHECK_ALBUM, "Radiohead · OK Computer"
    elif manifest.kind in ("text", "picture"):
        values, asked_for = CHECK_ARTIST, "Radiohead"
    elif manifest.kind == "lyrics":
        values, asked_for = CHECK_TRACK, "Radiohead · Karma Police"
    elif manifest.kind == "news":
        since = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=14)
        values, asked_for = {"date.from": since.isoformat()}, "the last two weeks"
    else:
        live = await db.get(LiveSettings, admin.id)
        lat, lon, radius = (
            (live.latitude, live.longitude, live.radius_km)
            if live is not None and live.latitude is not None and live.longitude is not None
            else LONDON
        )
        today = dt.datetime.now(dt.UTC).date()
        values = run.place_values(lat, lon, radius, today, today + dt.timedelta(days=175))
        if manifest.ask.by == "artist":
            values, asked_for = {**values, **CHECK_ARTIST}, "Radiohead"
        else:
            asked_for = "near you" if live is not None and live.latitude is not None else "London"
    if not await store.reserve(db, plugin, dt.datetime.now(dt.UTC).date()):
        return PluginCheckOut(
            ok=False, asked_for=asked_for, found=0, sample=[], error="Today's requests are used up."
        )
    try:
        answer = await asking.ask(manifest, values, key)
    except asking.AskError as exc:
        return PluginCheckOut(ok=False, asked_for=asked_for, found=0, sample=[], error=str(exc))
    found = kinds.results(manifest, answer) if answer is not None else []
    return PluginCheckOut(
        ok=True,
        asked_for=asked_for,
        found=len(found),
        sample=[_plain(v) for v in found[:3]],
        error=None,
    )


@in_use_router.get("/plugins", response_model=list[PluginInUseOut])
async def in_use(db: DbDep, _: UserDep) -> list[PluginInUseOut]:
    """The plugins that are on: to name what they found."""
    out = []
    for row in await db.scalars(select(Plugin).where(Plugin.on.is_(True)).order_by(Plugin.id)):
        try:
            m = store.manifest_of(row)
        except ValueError:
            continue
        out.append(
            PluginInUseOut(
                id=row.id,
                source=m.source,
                name=m.name,
                kind=m.kind,
                pictures=m.answer.pictures,
                attribution=m.attribution,
                homepage=m.homepage,
            )
        )
    return out
