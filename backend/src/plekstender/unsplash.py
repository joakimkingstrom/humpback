"""Unsplash: searching its photos for playlist images, with what its API guidelines ask.

- Search results are shown from Unsplash's own image URLs (hotlinked), with "Photo by X on
  Unsplash" and links to the photographer and Unsplash (with utm parameters).
- Choosing a photo tells Unsplash (its `download_location`), which counts the download.
- The image Plekstender makes from it (the playlist's name on it) is a new image, so it's
  uploaded to Plex like any other; the credit stays in Plekstender (the playlist's details).

The admin's access key (an Unsplash app's, in demo mode: 50 searches an hour) is sent only to
Unsplash, in the Authorization header.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

UTM = urlencode({"utm_source": "plekstender", "utm_medium": "referral"})
UNSPLASH = f"https://unsplash.com/?{UTM}"
IMAGES = "https://images.unsplash.com/"
PER_PAGE = 24


class UnsplashError(Exception):
    pass


@dataclass(frozen=True)
class Photo:
    id: str
    thumb: str  # urls.small: for the search grid (hotlinked)
    url: str  # urls.regular: what the playlist image is made from
    description: str
    photographer: str
    photographer_url: str
    page_url: str
    download_location: str


def _with_utm(url: str) -> str:
    return f"{url}{'&' if '?' in url else '?'}{UTM}" if url else UNSPLASH


async def _get(
    http: httpx.AsyncClient, base: str, key: str, path: str, params: dict[str, str]
) -> httpx.Response:
    try:
        resp = await http.get(
            f"{base.rstrip('/')}{path}",
            params=params,
            headers={"Authorization": f"Client-ID {key}", "Accept-Version": "v1"},
            timeout=20,
        )
    except httpx.HTTPError as exc:
        raise UnsplashError("Unsplash can't be reached; try again.") from exc
    if resp.status_code == 401:
        raise UnsplashError("Unsplash didn't accept the access key.")
    if resp.status_code == 403:
        raise UnsplashError("Unsplash's hourly limit is reached; try again later.")
    if resp.is_error:
        raise UnsplashError(f"Unsplash is unavailable (HTTP {resp.status_code}).")
    return resp


async def check_key(http: httpx.AsyncClient, base: str, key: str) -> None:
    """Raise UnsplashError unless Unsplash accepts the key."""
    await _get(http, base, key, "/search/photos", {"query": "music", "per_page": "1"})


async def search(
    http: httpx.AsyncClient, base: str, key: str, query: str, page: int = 1
) -> tuple[list[Photo], int]:
    """Photos for a search (square-ish ones first, as Unsplash orders them): a page, and how
    many pages there are."""
    resp = await _get(
        http,
        base,
        key,
        "/search/photos",
        {"query": query, "page": str(page), "per_page": str(PER_PAGE), "content_filter": "high"},
    )
    data = resp.json()
    photos = []
    for item in data.get("results") or []:
        urls, user, links = item.get("urls") or {}, item.get("user") or {}, item.get("links") or {}
        thumb, url = str(urls.get("small") or ""), str(urls.get("regular") or "")
        download = str(links.get("download_location") or "")
        if not (thumb.startswith(IMAGES) and url.startswith(IMAGES)) or not download:
            continue
        photos.append(
            Photo(
                id=str(item.get("id") or ""),
                thumb=thumb,
                url=url,
                description=str(item.get("alt_description") or item.get("description") or ""),
                photographer=str(user.get("name") or user.get("username") or "Unknown"),
                photographer_url=_with_utm(str((user.get("links") or {}).get("html") or "")),
                page_url=_with_utm(str(links.get("html") or "")),
                download_location=download,
            )
        )
    return photos, int(data.get("total_pages") or 0)


async def downloaded(http: httpx.AsyncClient, base: str, key: str, download_location: str) -> None:
    """Tell Unsplash a photo was chosen (its download count), as its guidelines ask."""
    if not download_location.startswith(base.rstrip("/") + "/"):
        raise UnsplashError("Not an Unsplash download link.")
    # Its query (ixid=...) has to go along, as Unsplash asks.
    link = httpx.URL(download_location)
    path = link.path.removeprefix(httpx.URL(base).path.rstrip("/"))
    await _get(http, base, key, path, dict(link.params))
