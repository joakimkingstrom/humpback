"""Test configuration.

Unit tests run anywhere. Tests marked `db` need a throwaway Postgres database passed via
TEST_DATABASE_URL (CI provides one); its public schema is wiped at the start of the run.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import pytest

if TYPE_CHECKING:
    from fastapi import FastAPI

    from tests.fakes import FakeLastFm, FakeListenBrainz, FakePlex

BASE_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
# Run in parallel (pytest -n 4), each worker has a database of its own, named after the one
# given ("…_gw0", "…_gw1"): the tests wipe and fill theirs as they please.
WORKER = os.environ.get("PYTEST_XDIST_WORKER")
TEST_DATABASE_URL = (
    urlsplit(BASE_DATABASE_URL)
    ._replace(path=f"{urlsplit(BASE_DATABASE_URL).path}_{WORKER}")
    .geturl()
    if BASE_DATABASE_URL and WORKER
    else BASE_DATABASE_URL
)

os.environ["APP_SECRET_KEY"] = "test-secret-key-test-secret-key-0123456789"
os.environ["APP_URL"] = "http://testserver"
# (MusicBrainz is asked nothing without a contact.)
os.environ["MUSICBRAINZ_CONTACT"] = "tests@example.org"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL or "postgresql://unused@localhost:1/unused"
os.environ.pop("INITIAL_ADMIN", None)
os.environ.pop("STATIC_DIR", None)
# (No cloudflared here to ask: Server stats tests give one of their own.)
os.environ["CLOUDFLARED_METRICS_URL"] = ""
# (Its own tests turn it on: anywhere else a slow test could end the whole run.)
os.environ["WATCHDOG_SECONDS"] = "0"
# Uploads, fonts and exports go to a throwaway folder, not the working tree.
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="humpback-test-")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if TEST_DATABASE_URL:
        return
    skip = pytest.mark.skip(reason="TEST_DATABASE_URL not set")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def known_setup_code(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test instance's setup code is SETUP_CODE (the real one is random)."""
    from humpback.auth import setup
    from tests.fakes import SETUP_CODE

    monkeypatch.setattr(setup, "new_code", lambda: SETUP_CODE)


@pytest.fixture(autouse=True)
def playlist_image_font(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Playlist images are drawn with Pillow's own font: no Google Fonts in tests."""
    from PIL import ImageFont

    from humpback.playlists import artwork, images

    async def font_file(*_args: object) -> Path:
        return tmp_path / "font.ttf"

    monkeypatch.setattr(images, "font_file", font_file)
    monkeypatch.setattr(artwork, "_font", lambda _file, size: ImageFont.load_default(max(1, size)))


@pytest.fixture(autouse=True)
def nothing_kept() -> None:
    """What a process keeps for a while between requests starts empty in every test, the
    open network's round too (its few places for strangers, taken by an earlier test in the
    same worker, refused requests with "Busy this round")."""
    from humpback import kept
    from humpback.federation import open_network, rounds
    from humpback.player import radio

    kept.forget_all()
    open_network.places = rounds.Places()
    radio._pools.clear()
    radio._instruments.clear()


@pytest.fixture(scope="session")
def migrated_db() -> None:
    import psycopg
    from psycopg import sql

    from humpback.config import get_settings
    from humpback.migrate import migrate

    if WORKER and BASE_DATABASE_URL:  # this worker's own database, made the first time
        name = urlsplit(get_settings().libpq_url).path.lstrip("/")
        with psycopg.connect(BASE_DATABASE_URL, autocommit=True) as conn:
            if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
                conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    with psycopg.connect(get_settings().libpq_url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
    migrate()
    # A person's connection to a library never has the library's own number here, so code
    # that takes one for the other fails a test, not only on a server with several people.
    with psycopg.connect(get_settings().libpq_url, autocommit=True) as conn:
        conn.execute("ALTER SEQUENCE library_connections_id_seq RESTART WITH 100000")


@pytest.fixture
async def clean_db(migrated_db: None) -> AsyncIterator[None]:
    from sqlalchemy import text

    from humpback.db import get_sessionmaker

    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "TRUNCATE users, sessions, libraries, library_connections, instance_settings,"
                " procrastinate_jobs, release_groups, artist_release_checks, song_covers, peers,"
                " peer_invites, open_servers, open_claims, agreed_claims, census_records,"
                " open_proofs, census_heard, census_vouches, map_records, gig_records,"
                " about_texts, album_ratings, artist_picture_counts, service_use, plugins,"
                " image_search_cache, server_samples, number_ones, artist_counts, backups,"
                " cover_words"
                " CASCADE"
            )
        )
        await db.commit()
    yield


@pytest.fixture
async def app(clean_db: None) -> AsyncIterator[FastAPI]:
    from humpback.api.app import create_app
    from humpback.config import get_settings

    application = create_app(get_settings())
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
def plex() -> Iterator[FakePlex]:
    import respx

    from tests.fakes import FakePlex

    with respx.mock(assert_all_called=False) as router:
        yield FakePlex(router)


@pytest.fixture
def lastfm(plex: FakePlex) -> FakeLastFm:
    from tests.fakes import FakeLastFm

    return FakeLastFm(plex.router)


@pytest.fixture
def listenbrainz(plex: FakePlex) -> FakeListenBrainz:
    from tests.fakes import FakeListenBrainz

    return FakeListenBrainz(plex.router)
