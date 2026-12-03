"""Settings → About: the app's version, where its release notes are, and whether a newer
release is out (asked of GitHub's public releases, kept for a while)."""

from __future__ import annotations

import datetime as dt
import re
import time

import httpx
from fastapi import APIRouter, HTTPException, status

from plekstender import __commit__, __version__
from plekstender.api.deps import HttpDep, UserDep
from plekstender.api.schemas import AboutOut, LatestReleaseOut

router = APIRouter(prefix="/api/about", tags=["about"])

REPO = "joakimkingstrom/plekstender"
SOURCE_URL = f"https://github.com/{REPO}"
RELEASES_URL = f"{SOURCE_URL}/releases"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"
# GitHub allows 60 unauthenticated requests an hour per address: one answer kept this long.
KEEP_S = 15 * 60
_latest: tuple[float, LatestReleaseOut] | None = None


def numbers(v: str) -> tuple[int, ...] | None:
    """0.2.512 (from v0.2.512, 0.2.512-staging, …) as numbers; None if it isn't one."""
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)", v.strip())
    return tuple(int(x) for x in m.groups()) if m else None


def newer(latest: str, current: str) -> bool:
    a, b = numbers(latest), numbers(current)
    return a is not None and b is not None and a > b


def channel(v: str) -> str:
    return "staging" if v.endswith("-staging") else "dev" if v.endswith("-dev") else "release"


@router.get("", response_model=AboutOut)
async def about(user: UserDep) -> AboutOut:
    """The version running, and where its code and release notes are."""
    return AboutOut(
        version=__version__,
        channel=channel(__version__),
        commit=__commit__,
        source_url=SOURCE_URL,
        releases_url=RELEASES_URL,
    )


@router.get("/latest", response_model=LatestReleaseOut)
async def latest_release(user: UserDep, http: HttpDep, fresh: bool = False) -> LatestReleaseOut:
    """The newest release on GitHub, and whether it's newer than this one (a fresh ask at most
    every few minutes; `fresh` asks again sooner, for the button)."""
    global _latest
    now = time.monotonic()
    if _latest and now - _latest[0] < (60 if fresh else KEEP_S):
        return _latest[1].model_copy(update={"newer": newer(_latest[1].version, __version__)})
    try:
        resp = await http.get(
            LATEST_API, headers={"Accept": "application/vnd.github+json"}, timeout=10
        )
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "GitHub couldn't be asked about releases right now."
        ) from exc
    tag = str(data.get("tag_name") or "").lstrip("v")
    if numbers(tag) is None:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "GitHub's latest release has no version.")
    published = data.get("published_at")
    found = LatestReleaseOut(
        version=tag,
        url=str(data.get("html_url") or RELEASES_URL),
        published_at=dt.datetime.fromisoformat(published) if published else None,
        newer=newer(tag, __version__),
        checked_at=dt.datetime.now(dt.UTC),
    )
    _latest = (now, found)
    return found


def forget() -> None:
    """(For tests.)"""
    global _latest
    _latest = None
