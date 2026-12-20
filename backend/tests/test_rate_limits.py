"""The rate limits: counted in memory for one web process, and together, in a shared file,
when there are more (WEB_WORKERS)."""

from __future__ import annotations

from pathlib import Path

import pytest

from humpback.api import middleware
from humpback.api.middleware import RateLimiter, SharedRateLimiter


@pytest.fixture(params=["one process", "shared"])
def limiter(request: pytest.FixtureRequest, tmp_path: Path) -> RateLimiter:
    if request.param == "shared":
        return SharedRateLimiter(tmp_path / "limits.sqlite")
    return RateLimiter()


def test_a_limit_counts_each_bucket_and_key_apart(limiter: RateLimiter) -> None:
    assert limiter.hit("login", "1.2.3.4", limit=2, window=60)
    assert limiter.hit("login", "1.2.3.4", limit=2, window=60)
    assert not limiter.hit("login", "1.2.3.4", limit=2, window=60)
    assert limiter.full("login", "1.2.3.4", limit=2, window=60)
    assert limiter.hit("login", "5.6.7.8", limit=2, window=60)
    assert limiter.hit("search", "1.2.3.4", limit=2, window=60)
    assert 59 < limiter.again_in("login", "1.2.3.4", window=60) <= 60
    assert limiter.again_in("nothing", "1.2.3.4", window=60) == 0


def test_hits_leave_the_window(limiter: RateLimiter, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(middleware.time, "time", lambda: now[0])
    monkeypatch.setattr(middleware.time, "monotonic", lambda: now[0])
    assert limiter.hit("login", "1.2.3.4", limit=1, window=60)
    assert not limiter.hit("login", "1.2.3.4", limit=1, window=60)
    now[0] += 61
    assert not limiter.full("login", "1.2.3.4", limit=1, window=60)
    assert limiter.again_in("login", "1.2.3.4", window=60) == 0
    assert limiter.hit("login", "1.2.3.4", limit=1, window=60)


def test_every_web_process_counts_towards_the_same_limit(tmp_path: Path) -> None:
    """Each process opens the file for itself: what one counted, the others see."""
    path = tmp_path / "limits.sqlite"
    first, second = SharedRateLimiter(path), SharedRateLimiter(path)
    assert first.hit("login", "1.2.3.4", limit=2, window=60)
    assert second.hit("login", "1.2.3.4", limit=2, window=60)
    assert not first.hit("login", "1.2.3.4", limit=2, window=60)
    assert second.full("login", "1.2.3.4", limit=2, window=60)


def test_old_hits_are_cleared_now_and_then(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(middleware.time, "time", lambda: now[0])
    shared = SharedRateLimiter(tmp_path / "limits.sqlite")
    monkeypatch.setattr(shared, "CLEAR_EVERY", 3)
    shared.hit("a", "x", limit=5, window=60)
    now[0] += shared.KEEP + 1
    shared.hit("b", "y", limit=5, window=60)
    shared.hit("b", "y", limit=5, window=60)
    (left,) = shared._db.execute("SELECT count(*) FROM hits WHERE bucket = 'a'").fetchone()
    assert left == 0
