"""What a process keeps between requests: for a while, and only so much of it."""

from __future__ import annotations

import pytest

from plekstender import kept
from plekstender.kept import Kept


def test_kept_for_a_while(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(kept.time, "monotonic", lambda: now[0])
    numbers: Kept[int] = Kept(keep_for=60.0)
    assert numbers.get("a") is None
    assert numbers.put("a", 5) == 5
    now[0] += 59
    assert numbers.get("a") == 5
    now[0] += 2  # (too old: worked out again)
    assert numbers.get("a") is None


def test_only_so_many_and_forgotten() -> None:
    numbers: Kept[int] = Kept(most=2)
    numbers.put("a", 1)
    numbers.put("b", 2)
    numbers.put("a", 3)  # (the newest again)
    numbers.put("c", 4)
    assert (numbers.get("a"), numbers.get("b"), numbers.get("c")) == (3, None, 4)
    kept.forget_all()
    assert numbers.get("a") is None
