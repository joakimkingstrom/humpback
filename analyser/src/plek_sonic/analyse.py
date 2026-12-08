"""Analysing a folder of music: find what's new, analyse it on several cores, write it down.

The models run in worker processes, one track per core (more cores on one track hardly
help). Only this process writes to the results file, so it's safe on a network share, where
SQLite can't have several writers.
"""

from __future__ import annotations

import os
import signal
import time
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from plek_sonic import audio, measure, mel, models
from plek_sonic.store import Analysis, Store

TOP_STYLES = 10

_analyser: models.Analyser | None = None


def analyse_file(path: Path, analyser: models.Analyser) -> Analysis:
    """Everything about one file. Raises audio.Unreadable."""
    decoded = audio.decode(path)
    frames = mel.effnet_mel(decoded.mono16)
    effnet = analyser.effnet(frames)
    windows = analyser.clap(decoded.mono48)
    overall = windows.mean(axis=0)

    measures: dict[str, float | str] = {
        **effnet.values,
        **decoded.stats.results(),
        **measure.spectrum_measures(decoded.mono48, decoded.sample_rate),
        **measure.key(decoded.mono16),
        **measure.bounds(decoded.mono48),
        **measure.rhythm(frames),
    }
    top = np.argsort(effnet.styles)[::-1][:TOP_STYLES]
    return Analysis(
        audio_id=decoded.audio_id,
        duration_s=decoded.duration_s,
        sample_rate=decoded.sample_rate,
        channels=decoded.channels,
        codec=decoded.codec,
        truncated=decoded.truncated,
        recording_mbid=decoded.recording_mbid,
        track_mbid=decoded.track_mbid,
        release_mbid=decoded.release_mbid,
        acoustid=decoded.acoustid,
        measures=measures,
        styles=[(analyser.style_names[i], float(effnet.styles[i])) for i in top],
        vectors={
            "effnet": (models.EFFNET, effnet.embedding),
            "effnet_track": (models.EFFNET_TRACK, effnet.track_embedding),
            "styles": (models.EFFNET, effnet.styles),
            "clap": (models.CLAP, overall / np.linalg.norm(overall)),
            "clap_windows": (models.CLAP, windows),
        },
    )


def _start_worker(folder: str | None) -> None:
    global _analyser
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the main process stops the work
    try:
        os.nice(10)  # the music being played matters more than the music being analysed
    except OSError:
        pass
    _analyser = models.Analyser(Path(folder) if folder else None, download=False)


def _work(path: str) -> Analysis | str:
    assert _analyser is not None
    try:
        return analyse_file(Path(path), _analyser)
    except audio.Unreadable as e:
        return f"unreadable: {e}"
    except Exception as e:
        return f"{type(e).__name__}: {e}"


def music_files(folder: Path) -> Iterator[Path]:
    """The audio files under a folder, skipping hidden folders (.downloads, .sonic…)."""
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "@")))
        for name in sorted(files):
            if not name.startswith(".") and Path(name).suffix.lower() in audio.EXTENSIONS:
                yield Path(root) / name


@dataclass
class Progress:
    found: int = 0
    known: int = 0
    moved: int = 0
    analysed: int = 0
    failed: int = 0
    removed: int = 0
    seconds: float = 0.0
    stopped: bool = False

    @property
    def todo(self) -> int:
        return self.found - self.known - self.moved


def analyse_folder(
    folder: Path,
    store: Store,
    *,
    jobs: int = 1,
    models_folder: Path | None = None,
    limit: int | None = None,
    retry_failed: bool = False,
    report: Callable[[Progress, str], None] | None = None,
    analyser: models.Analyser | None = None,
) -> Progress:
    """Analyse what's new or changed under `folder`. Safe to stop and run again: each track
    is written as it's done.

    Given an `analyser`, the work is done here, one track at a time, instead of in worker
    processes (for a caller that already has the models loaded, and for the tests)."""
    progress = Progress()
    started = time.monotonic()
    known = store.known_files()
    failed = {} if retry_failed else store.failed_files()
    seen: set[str] = set()
    todo: list[tuple[Path, int, float]] = []
    for path in music_files(folder):
        try:
            stat = path.stat()
        except OSError:
            continue  # gone since it was listed
        key = str(path)
        seen.add(key)
        progress.found += 1
        if known.get(key) == (stat.st_size, stat.st_mtime):
            progress.known += 1
        elif failed.get(key) == (stat.st_size, stat.st_mtime):
            progress.known += 1
        elif (quick := audio.quick_id(path)) and store.is_current(quick):
            # The same audio under a new name, or with new tags: nothing to analyse.
            store.link(key, stat.st_size, stat.st_mtime, quick)
            progress.moved += 1
        else:
            todo.append((path, stat.st_size, stat.st_mtime))
    progress.removed = store.forget_missing(seen, str(folder).rstrip("/") + "/")
    store.commit()
    if limit is not None:
        todo = todo[:limit]
    if not todo:
        progress.seconds = time.monotonic() - started
        return progress

    def record(item: tuple[Path, int, float], result: Analysis | str) -> None:
        path, size, mtime = item
        if isinstance(result, str):
            store.fail(str(path), size, mtime, result)
            progress.failed += 1
        else:
            store.save(result)
            store.link(str(path), size, mtime, result.audio_id)
            progress.analysed += 1
        progress.seconds = time.monotonic() - started
        if report:
            report(progress, f"{path.name}: {result}" if isinstance(result, str) else path.name)

    if analyser is not None:
        global _analyser
        _analyser = analyser
        for item in todo:
            record(item, _work(str(item[0])))
            store.commit()
        progress.seconds = time.monotonic() - started
        return progress

    models.fetch(models.ANALYSIS_FILES, models.models_dir(models_folder))
    pool = ProcessPoolExecutor(
        max_workers=jobs,
        mp_context=get_context("spawn"),
        initializer=_start_worker,
        initargs=(str(models_folder) if models_folder else None,),
    )
    waiting = iter(todo)
    running: dict[Future[Analysis | str], tuple[Path, int, float]] = {}
    last_commit = time.monotonic()
    try:
        while True:
            while len(running) < jobs * 2 and (queued := next(waiting, None)):
                running[pool.submit(_work, str(queued[0]))] = queued
            if not running:
                break
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                record(running.pop(future), future.result())
            if time.monotonic() - last_commit > 5:
                store.commit()
                last_commit = time.monotonic()
    except KeyboardInterrupt:
        progress.stopped = True
        pool.shutdown(wait=False, cancel_futures=True)
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    else:
        pool.shutdown()
    finally:
        store.commit()  # whatever happened, what's been analysed is kept
    progress.seconds = time.monotonic() - started
    return progress
