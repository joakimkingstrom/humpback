"""How long each level takes here: a few of the folder's own tracks, spread through it, are
analysed at every level (nothing is kept), and the seconds a track written beside the results
as `benchmark.json`, for whoever chooses the level to see real times for this library on this
machine: `{"at": "...", "tracks": 20, "files": 98000, "jobs": 5, "seconds": {"quick": 1.1,
"good": 3.4, "thorough": 4.2}}` (`files`: the music files in the folder; `seconds`: for one
track on one core; `jobs`: how many it does at once as it's set up)."""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path

from humpback_sonic import audio, models
from humpback_sonic.analyse import analyse_file, music_files
from humpback_sonic.store import LEVELS

BENCHMARK_FILE = "benchmark.json"
TRACKS = 20


def _models(folder: Path | None) -> models.Analyser:
    return models.Analyser(folder)


def spread(files: list[Path], count: int) -> list[Path]:
    """`count` of the files, evenly through the list (so through the artists)."""
    if len(files) <= count:
        return list(files)
    return [files[i * len(files) // count] for i in range(count)]


def run(
    folder: Path, out: Path, *, jobs: int, models_folder: Path | None = None, count: int = TRACKS
) -> dict[str, object] | None:
    """Measure, and write the file. None when the folder has nothing that can be read."""
    files = list(music_files(folder))
    analyser = _models(models_folder)
    spent = dict.fromkeys(LEVELS, 0.0)
    measured = 0
    for path in spread(files, count):
        try:
            if measured == 0:
                analyse_file(path, analyser, "quick")  # (the first run of a model is slow)
            took = {}
            for level in LEVELS:
                started = time.perf_counter()
                analyse_file(path, analyser, level)
                took[level] = time.perf_counter() - started
        except audio.Unreadable:
            continue
        except Exception:  # noqa: S112 (a file the models choke on says nothing about speed)
            continue
        measured += 1
        for level in LEVELS:
            spent[level] += took[level]
    if not measured:
        return None
    found: dict[str, object] = {
        "at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "tracks": measured,
        "files": len(files),
        "jobs": jobs,
        "seconds": {level: round(spent[level] / measured, 3) for level in LEVELS},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_name(out.name + ".partial")
    partial.write_text(json.dumps(found))
    os.replace(partial, out)
    return found
