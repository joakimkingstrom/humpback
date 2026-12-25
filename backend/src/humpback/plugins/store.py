"""The plugins an admin added: adding one, its key, switching it on, the day's requests, and
telling the admins once when one stops answering (never asked again and again in a loop:
a source asks it at its own pace, and a day's requests stop at its limit)."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import notifications
from humpback.config import Settings
from humpback.db.models import Plugin
from humpback.plugins.manifest import Kind, Manifest, ManifestError, read
from humpback.security.crypto import DecryptionError, token_cipher

PURPOSE = "plugin_key"
MOST = 50  # plugins, at once
LINK = "/settings/common/services/plugins"


@dataclass(frozen=True)
class Active:
    """A plugin that's on, with its key (when it needs one)."""

    row: Plugin
    manifest: Manifest
    key: str | None


def manifest_of(row: Plugin) -> Manifest:
    return Manifest.model_validate(row.manifest)


async def listed(db: AsyncSession) -> list[Plugin]:
    return list(await db.scalars(select(Plugin).order_by(Plugin.added_at, Plugin.id)))


async def add(db: AsyncSession, body: str | bytes, origin: str, url: str | None = None) -> Plugin:
    """A plugin from its file, off until an admin switches it on. Raises ManifestError."""
    manifest, sha = read(body)
    if await db.get(Plugin, manifest.id) is not None:
        raise ManifestError(f"{manifest.name} is added already: remove it first to add it again.")
    if len(await listed(db)) >= MOST:
        raise ManifestError(f"That's as many plugins as there can be ({MOST}): remove one first.")
    row = Plugin(
        id=manifest.id,
        manifest=json.loads(body),
        sha256=sha,
        origin=origin,
        origin_url=url,
        on=False,
        used=0,
    )
    db.add(row)
    await db.flush()
    return row


def replace(row: Plugin, body: str | bytes, origin: str, url: str | None) -> None:
    """Another version of an added plugin (an update from the index): its key and switch are
    kept, but it's switched off when it now needs a key it hasn't been given, and a key it
    no longer asks for goes. Raises ManifestError."""
    manifest, sha = read(body)
    was = manifest_of(row)
    if manifest.id != row.id:
        raise ManifestError(f"That's another plugin ({manifest.id}), not {row.id}.")
    if (manifest.kind, manifest.answer.pictures) != (was.kind, was.answer.pictures):
        raise ManifestError(
            f"The new version of {manifest.name} supplies something else: remove it and add it"
            " again."
        )
    row.manifest = json.loads(body)
    row.sha256 = sha
    row.origin = origin
    row.origin_url = url
    row.error = None
    if manifest.key is None:
        row.key_enc = None
    elif not row.key_enc:
        row.on = False


def set_key(row: Plugin, settings: Settings, key: str | None) -> None:
    row.key_enc = token_cipher(settings).encrypt(key, purpose=PURPOSE) if key else None


def key_of(row: Plugin, settings: Settings) -> str | None:
    if not row.key_enc:
        return None
    try:
        return token_cipher(settings).decrypt(row.key_enc, purpose=PURPOSE)
    except DecryptionError:
        return None


async def active(db: AsyncSession, settings: Settings, kind: Kind) -> list[Active]:
    """The plugins of a kind that are on, and have their key when they need one."""
    out = []
    for row in await db.scalars(select(Plugin).where(Plugin.on.is_(True)).order_by(Plugin.id)):
        try:
            manifest = manifest_of(row)
        except ValueError:
            continue
        if manifest.kind != kind:
            continue
        key = key_of(row, settings)
        if manifest.key is not None and key is None:
            continue
        out.append(Active(row, manifest, key))
    return out


async def reserve(db: AsyncSession, plugin: Active, today: dt.date) -> bool:
    """One more request today, if its day's requests aren't used up. Committed."""
    took = await db.scalar(
        text(
            "UPDATE plugins SET used = CASE WHEN used_on = :today THEN used + 1 ELSE 1 END,"
            " used_on = :today"
            " WHERE id = :id AND (used_on IS DISTINCT FROM :today OR used < :most)"
            " RETURNING id"
        ),
        {"id": plugin.row.id, "today": today, "most": plugin.manifest.ask.most_per_day},
    )
    await db.commit()
    return took is not None


async def answered(db: AsyncSession, plugin_id: str, error: str | None) -> None:
    """How asking it went: an error tells the admins (once, until it answers again).
    Committed."""
    row = await db.get(Plugin, plugin_id)
    if row is None:
        return
    row.asked_at = dt.datetime.now(dt.UTC)
    row.error = error
    if error:
        await notifications.stuck(
            db,
            f"plugin:{plugin_id}",
            f"The plugin {manifest_of(row).name} isn't working",
            f"{error} It's asked again at its usual pace; switch it off in Settings → Services"
            " → Plugins to stop that.",
            LINK,
            level="warning",
        )
    else:
        await notifications.unstuck(db, f"plugin:{plugin_id}")
    await db.commit()


async def names(db: AsyncSession, *, on: bool = False) -> dict[str, str]:
    """Each added plugin's name (`on`: only those switched on), by the source what it found
    is kept under ("plugin:<id>")."""
    out = {}
    for row in await listed(db):
        if on and not row.on:
            continue
        try:
            out[f"plugin:{row.id}"] = manifest_of(row).name
        except ValueError:
            continue
    return out


async def attributions(db: AsyncSession) -> dict[str, str]:
    """Each added plugin's attribution ("Lyrics from …"), by its source ("plugin:<id>")."""
    out = {}
    for row in await listed(db):
        try:
            out[f"plugin:{row.id}"] = manifest_of(row).attribution
        except ValueError:
            continue
    return out
