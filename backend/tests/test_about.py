"""Settings → About: the version, and whether a newer release is out."""

from __future__ import annotations

import httpx
from fastapi import FastAPI

from plekstender import __version__
from plekstender.api.routes import about
from tests.fakes import FakePlex, sign_in


async def test_about_and_the_latest_release(app: FastAPI, plex: FakePlex) -> None:
    owner, _ = await sign_in(app, plex, "owner-token")
    assert (await owner.get("/api/about")).json() == {
        "version": __version__,
        "channel": "dev",  # (tests run from the source)
        "commit": None,
        "source_url": "https://github.com/joakimkingstrom/plekstender",
        "releases_url": "https://github.com/joakimkingstrom/plekstender/releases",
    }
    about.forget()
    asked = plex.router.get(about.LATEST_API).mock(
        return_value=httpx.Response(
            200,
            json={
                "tag_name": "v99.0.1",
                "html_url": "https://github.com/x/releases/tag/v99.0.1",
                "published_at": "2026-12-01T01:14:34Z",
            },
        )
    )
    latest = (await owner.get("/api/about/latest")).json()
    assert (latest["version"], latest["newer"]) == ("99.0.1", True)
    assert latest["url"].endswith("v99.0.1")
    # Kept: GitHub isn't asked again straight away.
    await owner.get("/api/about/latest")
    assert asked.call_count == 1
    about.forget()
    plex.router.get(about.LATEST_API).mock(return_value=httpx.Response(503))
    assert (await owner.get("/api/about/latest")).status_code == 502


def test_versions_compare_as_numbers() -> None:
    assert about.newer("0.2.10", "0.2.9-dev")
    assert not about.newer("0.2.9", "0.2.9-staging")
    assert not about.newer("0.1.648", "0.2.1")
    assert about.channel("0.2.1-staging") == "staging"
