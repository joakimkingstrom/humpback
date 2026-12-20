import json
from pathlib import Path

from humpback_sonic import usage


def _cgroup(root: Path, usec: int) -> None:
    root.mkdir(exist_ok=True)
    (root / "cpu.stat").write_text(f"usage_usec {usec}\nuser_usec 1\n")
    (root / "memory.current").write_text("500\n")
    (root / "memory.stat").write_text("anon 300\ninactive_file 200\n")


def test_usage_says_cpu_memory_and_tracks_left(tmp_path: Path) -> None:
    root = tmp_path / "cgroup"
    _cgroup(root, 1_000_000)
    usage.left(12)
    first = usage.write(tmp_path, None, root)
    data = json.loads((tmp_path / "usage.json").read_text())
    # The first reading has nothing to compare with: no CPU yet. Memory leaves out the cache.
    assert data["cpu"] is None and data["memory"] == 300 and data["left"] == 12
    assert first is not None
    _cgroup(root, 3_000_000)
    usage.left(None)
    usage.write(tmp_path, (first[0], first[1] - 1), root)
    data = json.loads((tmp_path / "usage.json").read_text())
    assert data["cpu"] is not None and data["cpu"] > 0 and data["left"] is None


def test_usage_writes_nothing_outside_a_container(tmp_path: Path) -> None:
    assert usage.write(tmp_path, None, tmp_path / "missing") is None
    assert not (tmp_path / "usage.json").exists()
