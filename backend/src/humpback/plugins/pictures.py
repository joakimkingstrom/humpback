"""Pictures from plugins: each picture plugin that's on is a tab of its own where pictures
are chosen, after the built-in sources. Covers on Album covers (and an album's own page),
header pictures and logos in the artist header editor, and logos on Artist pictures too
(made into round pictures there).

A plugin is asked only when its tab is opened, within its day's requests. What's chosen is
kept like a picture the image search found: it's the library's then, so it stays when the
plugin is removed. It's never passed on to other servers: paired servers are given covers
from the built-in sources only, and humpback.network only fanart.tv's choices.
"""

from __future__ import annotations

import datetime as dt
from urllib.parse import urlsplit

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from humpback.artwork import covers
from humpback.artwork.sources import Candidate
from humpback.config import Settings
from humpback.plugins import asking, run, store
from humpback.plugins.manifest import PICTURES_BY, Pictures

WHAT: dict[str, str] = {"cover": "covers", "header": "header pictures", "logo": "logos"}


class NotOn(Exception):
    """No such picture plugin is on (or it has no key yet)."""


async def on(db: AsyncSession, settings: Settings, pictures: Pictures) -> list[store.Active]:
    """The picture plugins that are on, for covers, header pictures, or logos."""
    found = await store.active(db, settings, "picture")
    return [p for p in found if p.manifest.answer.pictures == pictures]


async def find(
    db: AsyncSession,
    http: httpx.AsyncClient,
    settings: Settings,
    plugin_id: str,
    by: str,
    values: dict[str, str],
) -> tuple[list[Candidate], str | None]:
    """A plugin's pictures for an artist or an album (`by`; `values`: what goes into its
    address), and a note when there are none. Raises NotOn."""
    found = await store.active(db, settings, "picture")
    plugin = next((p for p in found if p.row.id == plugin_id), None)
    pictures = plugin.manifest.answer.pictures if plugin else None
    if plugin is None or pictures is None:
        raise NotOn("That plugin isn't on.")
    m = plugin.manifest
    what = WHAT[pictures]
    if PICTURES_BY[pictures] != by:
        raise NotOn(f"{m.name} finds {what}, not pictures of an {by}.")
    asks = (m.ask.url, *m.ask.headers.values())
    missing = [
        name for name, value in values.items() if not value and f"{{{name}}}" in "".join(asks)
    ]
    if missing:
        whose = PICTURES_BY[pictures]
        if any(name.endswith(".mbid") for name in missing):
            return [], f"This {whose} has no MusicBrainz ID, so {m.name} can't be asked."
        return [], f"{m.name} needs the {whose}'s name, and it has none."
    if not await store.reserve(db, plugin, dt.datetime.now(dt.UTC).date()):
        return [], f"Today's requests to {m.name} are used up. It can be asked again tomorrow."
    try:
        offered = await run.pictures(plugin, values)
    except asking.AskError as exc:
        await store.answered(db, plugin_id, str(exc))
        return [], str(exc)
    await store.answered(db, plugin_id, None)
    await covers.measure_candidates(http, offered)  # (for those that don't say how big)
    return offered, None if offered else f"{m.name} has no {what} for this {by}."


async def source_of(db: AsyncSession, settings: Settings, url: str) -> str | None:
    """The picture plugin ("plugin:<id>") a picture's address is from: one that's on, with
    the address's host among its own. None: it isn't from one."""
    host = urlsplit(url).hostname
    for plugin in await store.active(db, settings, "picture"):
        if host in plugin.manifest.hosts:
            return plugin.manifest.source
    return None
