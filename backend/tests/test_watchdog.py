"""The watchdog ends a process whose event loop stalls, and leaves one that's well alone.

Each case runs in a process of its own: the watchdog ends the process it's in."""

import subprocess
import sys
import textwrap
import time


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
