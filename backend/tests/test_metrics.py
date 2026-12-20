"""/metrics (humpback.metrics): Humpback's numbers for Prometheus, for admins only."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from prometheus_client import CollectorRegistry
from prometheus_client.multiprocess import MultiProcessCollector
from prometheus_client.parser import text_string_to_metric_families
from sqlalchemy import func, select

from humpback import metrics
from humpback.db import get_sessionmaker
from humpback.db.models import Track
from tests.fakes import CSRF, FakePlex, client_for
from tests.own import signed_in
from tests.test_own_library import folder  # noqa: F401 - a fixture
from tests.test_own_playing import PLAYER, _keys, _library

Samples = dict[tuple[str, tuple[tuple[str, str], ...]], float]


@pytest.fixture(autouse=True)
def counted_again() -> None:
    metrics._libraries = None


def _read(body: str) -> Samples:
    return {
        (s.name, tuple(sorted(s.labels.items()))): s.value
        for family in text_string_to_metric_families(body)
        for s in family.samples
    }


def _value(samples: Samples, name: str, **labels: str) -> float | None:
    return samples.get((name, tuple(sorted(labels.items()))))


async def _token(
    app: FastAPI, admin: httpx.AsyncClient, areas: dict[str, str]
) -> httpx.AsyncClient:
    made = await admin.post(
        "/api/api-tokens", json={"name": "Prometheus", "areas": areas}, headers=CSRF
    )
    assert made.status_code == 201, made.text
    client = client_for(app)
    client.headers["Authorization"] = f"Bearer {made.json()['token']}"
    return client


@pytest.mark.db
async def test_prometheus_reads_the_numbers_with_an_admin_token(
    app: FastAPI,
    plex: FakePlex,
    folder: Path,  # noqa: F811
) -> None:
    owner, mine, sid = await _library(app, plex, folder)
    keys = await _keys(sid)
    stream = f"/api/libraries/{mine}/player/tracks/{keys['Karma Police']}/stream"
    prometheus = await _token(app, owner, {"admin": "read"})
    before = _read((await prometheus.get("/metrics")).text)
    played = await owner.get(stream, params={"player": PLAYER})
    assert played.status_code == 200

    got = await prometheus.get("/metrics")
    assert got.status_code == 200, got.text
    assert got.headers["content-type"].startswith("text/plain")
    samples = _read(got.text)

    # The web app's requests, by the route as declared: the stream's ids aren't in it.
    route = "/api/libraries/{library_id}/player/tracks/{item_key}/stream"
    assert _value(samples, "humpback_http_requests_total", method="GET", route=route, status="200")
    assert _value(
        samples, "humpback_http_request_duration_seconds_count", method="GET", route=route
    )
    # The audio sent, as it's sent.
    sent = _value(samples, "humpback_audio_sent_bytes_total") or 0
    assert sent - (_value(before, "humpback_audio_sent_bytes_total") or 0) == len(played.content)
    # The library's size.
    async with get_sessionmaker()() as db:
        tracks = await db.scalar(select(func.count()).where(Track.library_id == sid))
    names = {labels for (name, labels) in samples if name == "humpback_library_tracks"}
    library = dict(next(iter(names)))
    assert library["library_id"] == str(sid)
    assert _value(samples, "humpback_library_tracks", **library) == tracks
    assert (_value(samples, "humpback_library_size_bytes", **library) or 0) > 0
    assert _value(samples, "humpback_people") == 1
    # Now: the database, and nothing playing (the stream came before the player said anything).
    assert (_value(samples, "humpback_database_connections") or 0) >= 1
    assert _value(samples, "humpback_streams") == 0
    assert _value(samples, "humpback_players", state="playing") == 0
    # The version.
    assert any(name == "humpback_build_info" for name, _ in samples)


@pytest.mark.db
async def test_only_admins_and_their_tokens_get_in(app: FastAPI) -> None:
    owner = await signed_in(app)
    assert (await owner.get("/metrics")).status_code == 200  # (an admin's session)
    assert (await client_for(app).get("/metrics")).status_code == 401

    library_only = await _token(app, owner, {"library": "read"})
    refused = await library_only.get("/metrics")
    assert refused.status_code == 403
    assert refused.json()["detail"] == "This token can't read the server's settings."

    friend = await signed_in(app, "friend", admin=owner)
    assert (await friend.get("/metrics")).status_code == 403


def test_several_web_processes_counts_are_added_together(tmp_path: Path) -> None:
    """With WEB_WORKERS above one, each process writes its counts to the shared folder."""
    count = (
        "from humpback import metrics\n"
        "metrics.answered({'method': 'GET'}, 200, 0.02)\n"
        "metrics.SENT.inc(500)\n"
    )
    env = {**os.environ, metrics.MULTIPROCESS_DIR: str(tmp_path)}
    for _ in range(2):
        subprocess.run([sys.executable, "-c", count], env=env, check=True)  # noqa: S603

    registry = CollectorRegistry()
    MultiProcessCollector(registry, path=str(tmp_path))  # type: ignore[no-untyped-call]
    totals = {
        (s.name, tuple(sorted(s.labels.items()))): s.value
        for family in registry.collect()
        for s in family.samples
    }
    labels = (("method", "GET"), ("route", "none"), ("status", "200"))
    assert totals[("humpback_http_requests_total", labels)] == 2
    assert totals[("humpback_audio_sent_bytes_total", ())] == 1000
