"""Fetching a plugin's file, or the plugin index: https only, to public addresses only (the
artwork fetch guard, never a second lookup's answer), a few redirects, and a size cap."""

from __future__ import annotations

import httpx

from humpback.artwork import fetch
from humpback.plugins import asking

FILE_MOST = 64 * 1024  # a plugin's file


class DownloadError(Exception):
    """What went wrong, for the admin, and the HTTP status that says it."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


async def _public(host: str) -> str:
    try:
        addresses = await fetch.resolver(host)
    except (OSError, UnicodeError) as exc:
        raise asking.AskError(f"Couldn't find {host}.") from exc
    if not addresses or not all(fetch.is_public(a) for a in addresses):
        raise asking.AskError(f"{host} isn't on the public internet.")
    return addresses[0]


async def download(url: str, most: int = FILE_MOST, what: str = "A plugin's file") -> bytes:
    """The file at an address: https, public, `most` bytes at most. Raises DownloadError."""
    if not url.startswith("https://"):
        raise DownloadError("The address must start with https://.", 422)
    try:
        async with (
            httpx.AsyncClient(
                transport=fetch.GuardedTransport(_public),
                follow_redirects=True,
                max_redirects=3,
                timeout=20,
            ) as client,
            client.stream("GET", url, headers={"User-Agent": asking.USER_AGENT}) as resp,
        ):
            if resp.status_code != 200:
                raise DownloadError(f"The address answered {resp.status_code}.")
            body = bytearray()
            async for chunk in resp.aiter_bytes():
                body += chunk
                if len(body) > most:
                    raise DownloadError(f"{what} can be {most // 1024} KB at most.", 422)
    except httpx.HTTPError as exc:
        raise DownloadError(f"Couldn't fetch it: {exc}") from exc
    return bytes(body)
