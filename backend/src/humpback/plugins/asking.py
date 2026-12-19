"""Asking a plugin's source: the address filled in, fetched only from the hosts the plugin
names (each a public address, connected to as checked), with a size and time limit."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

import httpx

from humpback import __version__
from humpback.artwork import fetch
from humpback.plugins.manifest import KEY, Manifest

TIMEOUT = 20.0
MOST_BYTES = 2 * 1024 * 1024
MOST_REDIRECTS = 3
USER_AGENT = f"Humpback/{__version__} (self-hosted music server; plugin)"
_PLACEHOLDER = re.compile(r"\{([a-z_.]+)\}")


class AskError(Exception):
    """The source couldn't be asked, or didn't answer with JSON. The text says why."""


class KeyRefused(AskError):
    """The source refused the key (401 or 403)."""


def fill(template: str, values: dict[str, str], *, encode: bool) -> str:
    """The template with each placeholder's value (URL-encoded in an address). A
    placeholder with no value leaves that part empty."""

    def value(match: re.Match[str]) -> str:
        text = values.get(match[1], "")
        return quote(text, safe="") if encode else text.replace("\r", "").replace("\n", "")

    return _PLACEHOLDER.sub(value, template)


def _checker(hosts: list[str]) -> Any:
    async def check(host: str) -> str:
        if host.lower() not in hosts:
            raise AskError(f"{host} isn't one of the plugin's hosts.")
        try:
            addresses = await fetch.resolver(host)
        except (OSError, UnicodeError) as exc:
            raise AskError(f"Couldn't find {host}.") from exc
        if not addresses or not all(fetch.is_public(a) for a in addresses):
            raise AskError(f"{host} isn't on the public internet.")
        return addresses[0]

    return check


async def ask(manifest: Manifest, values: dict[str, str], key: str | None) -> Any:
    """The source's JSON answer for these values. Raises AskError (KeyRefused for a key)."""
    filled = {**values, KEY: key or ""}
    url = fill(manifest.ask.url, filled, encode=True)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        **{name: fill(v, filled, encode=False) for name, v in manifest.ask.headers.items()},
    }
    async with httpx.AsyncClient(
        transport=fetch.GuardedTransport(_checker(manifest.hosts)),
        follow_redirects=True,
        max_redirects=MOST_REDIRECTS,
        timeout=TIMEOUT,
    ) as client:
        try:
            async with client.stream("GET", url, headers=headers) as resp:
                if resp.url.scheme != "https":
                    raise AskError(f"{manifest.name} sent Humpback to an address without https.")
                if resp.status_code in (401, 403):
                    raise KeyRefused(f"{manifest.name} refused the key ({resp.status_code}).")
                if resp.status_code == 404:
                    return None
                if resp.status_code != 200:
                    raise AskError(f"{manifest.name} answered {resp.status_code}.")
                body = bytearray()
                async for chunk in resp.aiter_bytes():
                    body += chunk
                    if len(body) > MOST_BYTES:
                        raise AskError(f"{manifest.name}'s answer was too big (over 2 MB).")
        except httpx.HTTPError as exc:
            raise AskError(f"{manifest.name} couldn't be reached: {exc}") from exc
    try:
        return json.loads(bytes(body))
    except ValueError as exc:
        raise AskError(f"{manifest.name} didn't answer with JSON.") from exc
