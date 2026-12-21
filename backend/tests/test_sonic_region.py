"""A sound of your own: the tracks that sound like the chosen artists', for the builder."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi import FastAPI

from humpback import sonic_file, sonic_pool, sonic_region
from humpback.config import get_settings
from humpback.playlists.definition import Definition
from tests.fakes import FakePlex
from tests.own import owner_with_own_library
from tests.test_playlists import keys, preview
from tests.test_sonic_file import _folder, _read, results_file


def numbers(data_dir: Path, rows: dict[str, Any]) -> None:
    """The numbers as the worker copies them out of the results file."""
    folder = data_dir / "sonic"
    folder.mkdir(parents=True, exist_ok=True)
    ids = sorted(rows)
    np.save(folder / "effnet_track-1.npy", np.asarray([rows[i] for i in ids], dtype="<f2"))
    (folder / "effnet_track-1.json").write_text(json.dumps(ids))
    (folder / "current.json").write_text(
        json.dumps({"stamp": 1.0, "name": "1", "kinds": {"effnet_track": len(ids)}})
    )
    sonic_file._load.cache_clear()
    sonic_file._surroundings.cache_clear()


def test_the_tracks_near_a_handful(tmp_path: Path) -> None:
    rng = np.random.default_rng(5)
    # What every track shares (so, as they are, they're all much alike), and three kinds of
    # music, each its own way from it: doom, folk and dance. The "edge" tracks sit between
    # doom and folk, nearer doom.
    shared = np.full(16, 4.0)
    ways = {"doom": np.eye(16)[0], "folk": np.eye(16)[1], "dance": np.eye(16)[2]}
    rows = {
        f"{kind}-{i:02}": shared + way + rng.normal(0, 0.03, 16)
        for kind, way in ways.items()
        for i in range(30)
    }
    for i in range(6):
        rows[f"edge-{i}"] = (
            shared + 0.65 * ways["doom"] + 0.35 * ways["folk"] + rng.normal(0, 0.03, 16)
        )
    numbers(tmp_path, rows)
    assert sonic_file.surroundings(tmp_path, "effnet_track") is True
    assert (tmp_path / "sonic" / "effnet_track-1.npz").exists()  # kept for next time
    chosen = [f"doom-{i:02}" for i in range(10)]

    def near(at_least: float, unwanted: list[str] | None = None) -> set[str]:
        found = sonic_file.near_these(tmp_path, "effnet_track", chosen, unwanted or [], at_least)
        assert not set(found) & set(chosen)  # (the chosen aren't listed)
        return {name.split("-")[0] for name in found}

    # Right among them: the other doom tracks, and nothing else.
    tight = sonic_file.near_these(tmp_path, "effnet_track", chosen, [], 0.97)
    assert {t.split("-")[0] for t in tight} == {"doom"} and len(tight) >= 8
    # Further astray: the tracks on the way to folk join, but never the dance.
    assert near(0.6) == {"doom", "edge"}
    assert "dance" not in near(0.3)
    # Not like these: what's nearer to them is out.
    folk = [f"folk-{i:02}" for i in range(10)]
    assert near(0.0, folk) == {"doom", "edge"}
    edge = [f"edge-{i}" for i in range(3)]
    assert near(0.6, edge) == {"doom"}
    # Nothing known of the chosen: nothing.
    assert sonic_file.near_these(tmp_path, "effnet_track", ["nope"], [], 0.5) == []
    assert sonic_file.near_these(tmp_path, "clap", chosen, [], 0.5) == []


def test_the_rule_needs_artists() -> None:
    with pytest.raises(ValueError, match="sound like"):
        Definition(whole_library=True, sound={"astray": 2})
    assert Definition(artists=[100], sound={}).sound.astray == 1  # type: ignore[union-attr]


@pytest.mark.db
async def test_a_playlist_of_a_sound(
    app: FastAPI, plex: FakePlex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Portishead, and what sounds like them: found by the tracks' audio, the artists it
    mustn't sound like passed on, and the playlist's rules still applying."""
    owner, sid = await owner_with_own_library(app)
    library_id = await _folder()
    path = tmp_path / "sonic.db"
    results_file(path, {k: [1, 0, 0, 0] for k in (300, 301, 303, 304, 305)})
    assert await _read(path) == {library_id: 5}
    asked: list[tuple[Any, ...]] = []

    def near_these(
        _dir: Path, kind: str, these: list[str], not_these: list[str], at_least: float
    ) -> list[str]:
        asked.append((kind, these, sorted(not_these), at_least))
        # Lucky and Secret Song sound like it; more so when it may go further astray.
        return [f"flac-md5:{k:032x}" for k in ((303, 305) if at_least > 0.85 else (300, 303, 305))]

    async def here(fn: Any, *args: Any, **_: Any) -> Any:
        return fn(*args)  # (this stand-in can't go to the lookup processes: run here)

    monkeypatch.setattr(sonic_file, "near_these", near_these)
    monkeypatch.setattr(sonic_pool, "run", here)
    sonic_region._kept.clear()
    assert get_settings().data_dir

    assert keys(await preview(owner, sid, artists=[101], order="popular")) == [304]
    found = await preview(owner, sid, artists=[101], order="popular", sound={"astray": 0})
    assert sorted(keys(found)) == [303, 304, 305]
    assert asked == [("effnet_track", [f"flac-md5:{304:032x}"], [], 0.97)]
    # Asked again within a few minutes: the same answer, not worked out again.
    await preview(owner, sid, artists=[101], sound={"astray": 0})
    assert len(asked) == 1

    wider = await preview(
        owner, sid, artists=[101], order="popular", sound={"astray": 4, "not_artists": [102]}
    )
    assert sorted(keys(wider)) == [300, 303, 304, 305]
    assert asked[-1] == ("effnet_track", [f"flac-md5:{304:032x}"], [f"flac-md5:{305:032x}"], 0.8)
