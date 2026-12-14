"""Where this server is, for placing plays on the home network on the listens map: its
public address, looked up once a day (`LOOKUP`), or set by an admin (Settings → Services →
Other), which then wins and isn't looked up.

The address goes into the library's `public_address`, where the places are taken from
(humpback.history.places): Plex used to tell it, a library of Humpback's own has to find it.
It's shown to admins only, and never sent anywhere but to be looked up.
"""

from __future__ import annotations

import datetime as dt
import ipaddress
import logging
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from humpback import own_library
from humpback.db.instance import get_instance_value, put_instance_value

log = logging.getLogger(__name__)

KEY = "home_address"
LOOKUP = "https://api.ipify.org?format=json"
EVERY = dt.timedelta(days=1)


class NotAnAddress(ValueError):
    pass


def public(value: str) -> str:
    """A public IP address, tidied. NotAnAddress otherwise."""
    try:
        ip = ipaddress.ip_address(value.strip())
    except ValueError as exc:
        raise NotAnAddress("That isn't an IP address.") from exc
    if not ip.is_global:
        raise NotAnAddress("That's an address on a private network: enter the public one.")
    return str(ip)


async def kept(db: AsyncSession) -> dict[str, Any]:
    """{"manual": set by an admin, "found": looked up, "at": when it was}."""
    found = await get_instance_value(db, KEY)
    return found if isinstance(found, dict) else {}


async def _use(db: AsyncSession, address: str | None) -> None:
    library = await own_library.find(db)
    if library is not None and library.public_address != address:
        library.public_address = address


async def set_manual(db: AsyncSession, address: str | None) -> None:
    """An admin's address (None: looked up again). The caller commits."""
    now = await kept(db)
    manual = public(address) if address else None
    await put_instance_value(db, KEY, now | {"manual": manual})
    await _use(db, manual or now.get("found"))


async def refresh(db: AsyncSession, http: httpx.AsyncClient, *, now: bool = False) -> None:
    """Look the address up when it's a day old (or `now`), unless an admin set it. Commits."""
    if await own_library.find(db) is None:
        return
    state = await kept(db)
    if state.get("manual"):
        await _use(db, state["manual"])
        await db.commit()
        return
    at = state.get("at")
    when = dt.datetime.fromisoformat(at) if isinstance(at, str) else None
    if not now and when is not None and dt.datetime.now(dt.UTC) - when < EVERY:
        return
    try:
        got = await http.get(LOOKUP, timeout=10.0)
        got.raise_for_status()
        found = public(str(got.json()["ip"]))
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        log.info("This server's public address couldn't be looked up: %s", exc)
        return
    await put_instance_value(
        db, KEY, state | {"found": found, "at": dt.datetime.now(dt.UTC).isoformat()}
    )
    await _use(db, found)
    await db.commit()
