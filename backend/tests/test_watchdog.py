"""The watchdog ends a process whose event loop or threads stall, and leaves one that's well
alone.

Each case runs in a process of its own: the watchdog ends the process it's in."""

import asyncio
import subprocess
import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi import FastAPI

from humpback import media, watchdog
from humpback.config import get_settings
from tests.fakes import client_for


def _run(code: str) -> tuple[int, str, str, float]:
    started = time.monotonic()
    done = subprocess.run(  # noqa: S603 - our own interpreter and code
        [sys.executable, "-c", textwrap.dedent(code)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return done.returncode, done.stdout, done.stderr, time.monotonic() - started


def test_a_thread_holding_the_gil_ends_the_process_with_its_stack_in_the_log() -> None:
    # As on 21 Dec: the loop waits for a thread that never lets go of the GIL (re's matching
    # is C that doesn't, and this pattern takes far longer than anyone would wait).
    code, out, err, took = _run(
        """
        import asyncio, re
        from humpback import watchdog

        def backtracking():
            return re.match(r"(a+)+$", "a" * 64 + "b")

        async def main():
            async with watchdog.watching("test", 1):
                # (At once: before the loop has had a chance to run anything else.)
                await asyncio.to_thread(backtracking)
                print("answered")

        asyncio.run(main())
        """
    )
    assert code != 0
    assert "answered" not in out
    assert took < 15
    assert "Timeout" in err
    assert "backtracking" in err  # (the stuck thread's own function, by name)


def test_a_loop_that_keeps_coming_back_is_left_alone() -> None:
    code, out, err, _ = _run(
        """
        import asyncio
        from humpback import watchdog

        async def main():
            async with watchdog.watching("test", 1):
                for _ in range(10):
                    await asyncio.sleep(0.3)  # (3 s in all: three times the limit)
            print("done")

        asyncio.run(main())
        """
    )
    assert (code, out.strip()) == (0, "done"), err


def test_nothing_is_watched_after_leaving_or_at_0() -> None:
    code, out, err, _ = _run(
        """
        import asyncio, time
        from humpback import watchdog

        async def main():
            async with watchdog.watching("test", 1):
                await asyncio.sleep(0.1)
            time.sleep(2)  # (the loop held, but no longer watched)
            async with watchdog.watching("test", 0):
                time.sleep(2)
            print("done")

        asyncio.run(main())
        """
    )
    assert (code, out.strip()) == (0, "done"), err


def test_threads_that_never_come_free_end_the_process_with_their_stacks_in_the_log() -> None:
    # As when a file share stops answering: every thread waits on it, the loop runs on.
    code, out, err, took = _run(
        """
        import asyncio, threading
        import anyio.to_thread
        from humpback import watchdog

        share = threading.Event()

        def reading_a_file_from_the_share():
            share.wait()

        async def main():
            anyio.to_thread.current_default_thread_limiter().total_tokens = 2
            async with watchdog.watching("test", 1, threads=True):
                for _ in range(2):
                    asyncio.create_task(anyio.to_thread.run_sync(reading_a_file_from_the_share))
                await asyncio.sleep(10)
                print("answered")

        asyncio.run(main())
        """
    )
    assert code != 0
    assert "answered" not in out
    assert took < 8
    assert "Timeout" in err
    assert "reading_a_file_from_the_share" in err
    assert "no free thread in anyio's threads" in err


def test_threads_kept_busy_but_coming_free_are_left_alone() -> None:
    code, out, err, _ = _run(
        """
        import asyncio, time
        from concurrent.futures import ThreadPoolExecutor
        from humpback import watchdog

        async def main():
            asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(1))
            async with watchdog.watching("test", 1, threads=True):
                for _ in range(15):
                    await asyncio.to_thread(time.sleep, 0.2)  # (3 s in all)
            print("done")

        asyncio.run(main())
        """
    )
    assert (code, out.strip()) == (0, "done"), err


async def test_the_health_checks_say_when_no_thread_comes_free(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    loop = asyncio.get_running_loop()
    one = ThreadPoolExecutor(1)  # (the test's own pool: the loop's own is shared with others)
    monkeypatch.setattr(
        watchdog, "POOLS", {"one thread": lambda: loop.run_in_executor(one, lambda: None)}
    )
    share = threading.Event()
    monkeypatch.setattr(watchdog, "BEAT_S", 0.05)
    monkeypatch.setattr(watchdog, "THREADS_LATE_S", 0.2)
    media_app = media.create_app(get_settings())
    try:
        async with watchdog.watching("test", 60, threads=True):
            assert (await client_for(app).get("/api/health")).status_code == 200
            stuck = loop.run_in_executor(one, share.wait)
            await asyncio.sleep(0.4)
            assert watchdog.threads_waiting_s() > 0.2
            health = await client_for(app).get("/api/health")
            assert (health.status_code, health.json()["status"]) == (503, "degraded")
            transport = httpx.ASGITransport(app=media_app)
            async with httpx.AsyncClient(transport=transport, base_url="http://media") as http:
                assert (await http.get("/health")).status_code == 503
            share.set()
            await stuck
            await asyncio.sleep(0.2)
            assert not watchdog.threads_late()  # (a new piece may be a moment old)
            assert (await client_for(app).get("/api/health")).status_code == 200
    finally:
        share.set()
        one.shutdown()
