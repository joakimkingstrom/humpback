"""Analysing a folder of music: find what's new, analyse it on several cores, write it down.

Three levels, for how much of each track is heard (`level`):

- quick: the whole track is skimmed for where its sound starts and ends and for its loudest
  half a minute, and only that half-minute goes through the models. Enough for a first idea
  of what the track sounds like (the numbers for comparing, the styles, the moods), in about
  a quarter of the time. The loudness is worked back to the whole track's; the other
  measurements are of the loudest part alone, and nothing is kept for each ten seconds.
- good: the whole track, and CLAP on every other ten seconds (the ten seconds between take
  their neighbour's numbers). Everything, with half the detail along the track, in about
  four fifths of the time.
- thorough: everything, every ten seconds.

A track analysed at one level is done again when a better one is asked for, never for a
lower one.

The models run in worker processes, one track per core (more cores on one track hardly
help). Only this process writes to the results file, so it's safe on a network share, where
SQLite can't have several writers.

A worker takes about a gigabyte while it works on a long track. Should the machine run out of
memory and kill one, the work carries on with one worker fewer.
"""

from __future__ import annotations

import os
import signal
import time
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path

import numpy as np

from humpback_sonic import audio, measure, mel, models
from humpback_sonic.store import LEVELS, NOT_AUDIO, Analysis, Store

TOP_STYLES = 10
# The quick level's stretch: the loudest this long.
QUICK_SECONDS = 30.0
# A worker is replaced after this many tracks, so memory it no longer needs goes back.
TRACKS_PER_WORKER = 200
# Workers dying this many times with nothing analysed in between: give up (and say so).
DEATHS_IN_A_ROW = 3

_analyser: models.Analyser | None = None


def analyse_file(path: Path, analyser: models.Analyser, level: str = "thorough") -> Analysis:
    """Everything about one file, at a level (see the module's notes). Raises
    audio.Unreadable."""
    if level not in LEVELS:
        raise ValueError(f"no such level: {level}")
    decoded = audio.decode(path, loudest=QUICK_SECONDS if level == "quick" else None)
    frames = mel.effnet_mel(decoded.mono16)
    effnet = analyser.effnet(frames)
    heard = analyser.clap(decoded.mono48, 2 if level == "good" else 1)
    overall = heard.mean(axis=0)

    measures: dict[str, float | str] = {
        **effnet.values,
        **decoded.stats.results(),
        **measure.spectrum_measures(decoded.mono48, decoded.sample_rate),
        **measure.key(decoded.mono16),
        **(decoded.bounds if decoded.excerpt else measure.bounds(decoded.mono48)),
        **measure.rhythm(frames),
    }
    if decoded.excerpt and "loudness_lufs" in measures:
        # (The loudest part's loudness, less what the whole track is quieter by.)
        measures["loudness_lufs"] = float(measures["loudness_lufs"]) - decoded.quieter_db
    vectors = {
        "effnet": (models.EFFNET, effnet.embedding),
        "effnet_track": (models.EFFNET_TRACK, effnet.track_embedding),
        "styles": (models.EFFNET, effnet.styles),
        "clap": (models.CLAP, overall / np.linalg.norm(overall)),
    }
    if level == "thorough":
        vectors["clap_windows"] = (models.CLAP, heard)
    elif level == "good":
        # One row for every ten seconds, as always: those not heard repeat the one before.
        count = len(models.clap_starts(len(decoded.mono48)))
        vectors["clap_windows"] = (models.CLAP, np.repeat(heard, 2, axis=0)[:count])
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
        vectors=vectors,
        level=level,
    )


def _start_worker(folder: str | None) -> None:
    global _analyser
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the main process stops the work
    try:
        os.nice(10)  # the music being played matters more than the music being analysed
    except OSError:
        pass
    _analyser = models.Analyser(Path(folder) if folder else None, download=False)


def _work(path: str, level: str = "thorough") -> Analysis | str:
    assert _analyser is not None
    try:
        return analyse_file(Path(path), _analyser, level)
    except audio.NotAudio:
        return NOT_AUDIO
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


class WorkersKeepDying(Exception):
    """Workers were killed again and again with nothing analysed in between (the track one
    of them had is the message): there isn't the memory for even one, or a file crashes the
    decoder."""


@dataclass
class Progress:
    found: int = 0
    known: int = 0
    moved: int = 0
    analysed: int = 0
    failed: int = 0
    # Files with no sound in them (a video cover): looked at once and left alone after.
    not_audio: int = 0
    removed: int = 0
    seconds: float = 0.0
    # ...of which analysing (not looking through the folder): what "time left" goes by.
    working: float = 0.0
    stopped: bool = False
    # Cut short because the caller said so (`interrupt`): what was in hand is finished.
    interrupted: bool = False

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
    level: str = "thorough",
    first: list[str] | None = None,
    interrupt: Callable[[], bool] | None = None,
) -> Progress:
    """Analyse what's new or changed under `folder`, and what was analysed at a lower level
    than `level`. Safe to stop and run again: each track is written as it's done.

    `first`: files to do before the rest, the most wanted first (the most played, say); the
    rest follow in the folder's order.

    `interrupt`: asked before each track is started; once it says yes no more are, and what's
    in hand is finished (for a service whose settings have changed).

    Given an `analyser`, the work is done here, one track at a time, instead of in worker
    processes (for a caller that already has the models loaded, and for the tests)."""
    progress = Progress()
    started = time.monotonic()
    known = store.known_files(level)
    failed = store.failed_files(retry=retry_failed)
    before = store.linked_files()
    seen: set[str] = set()
    todo: list[tuple[Path, int, float]] = []
    # Analysed before and different now: most likely new tags on the same audio. They're
    # looked at first, by their audio alone, so retagging doesn't mean analysing again.
    changed: set[str] = set()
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
        else:
            todo.append((path, stat.st_size, stat.st_mtime))
            if key in before:
                changed.add(key)
    progress.removed = store.forget_missing(seen, str(folder).rstrip("/") + "/")
    store.commit()
    if first:
        place = {path: i for i, path in reversed(list(enumerate(first)))}
        todo.sort(key=lambda item: place.get(str(item[0]), len(place)))  # (the rest as found)
    if changed:
        todo.sort(key=lambda item: str(item[0]) not in changed)
    if limit is not None:
        todo = todo[:limit]
    if not todo:
        progress.seconds = time.monotonic() - started
        return progress

    working = time.monotonic()

    def cut() -> bool:
        if interrupt is not None and not progress.interrupted and interrupt():
            progress.interrupted = True
        return progress.interrupted

    def record(item: tuple[Path, int, float], result: Analysis | str) -> None:
        path, size, mtime = item
        if isinstance(result, str):
            store.fail(str(path), size, mtime, result)
            if result == NOT_AUDIO:
                progress.not_audio += 1
            else:
                progress.failed += 1
        else:
            store.save(result)
            store.link(str(path), size, mtime, result.audio_id)
            progress.analysed += 1
        progress.seconds = time.monotonic() - started
        progress.working = time.monotonic() - working
        if report:
            report(progress, f"{path.name}: {result}" if isinstance(result, str) else path.name)

    def retagged(path: Path, size: int) -> str | None:
        """The record of a changed file's audio, going by its packets (read through,
        nothing decoded)."""
        packets = audio.packets_id(path)
        if not packets or store.is_current(packets, level):
            return packets
        if same := store.same_audio(packets):
            return same
        # Analysed when an identity still took in the tags after the audio: a file that
        # has such tags and is the same size to the byte has had them written again.
        was = store.linked(str(path))
        if (
            was
            and was[0] == size
            and was[1].startswith("packets-sha256:")
            and audio.audio_end(path) is not None
        ):
            store.call_same(packets, was[1])
            return was[1]
        return packets

    def moved(item: tuple[Path, int, float]) -> bool:
        """Audio that's already analysed, under a new name or with new tags: nothing to do.
        (Looked at only now, a file at a time: it means opening the file, and on a first
        run that's every file there is. Only a file analysed before is read through for
        its packets.)"""
        path, size, mtime = item
        quick = audio.quick_id(path)
        if not quick and str(path) in changed:
            quick = retagged(path, size)  # (no FLAC MD5 to go by: an MP3, say)
        if not quick or not store.is_current(quick, level):
            return False
        store.link(str(path), size, mtime, quick)
        progress.moved += 1
        return True

    if analyser is not None:
        global _analyser
        _analyser = analyser
        for item in todo:
            if cut():
                break
            if not moved(item):
                record(item, _work(str(item[0]), level))
            store.commit()
        progress.seconds = time.monotonic() - started
        return progress

    models.fetch(models.ANALYSIS_FILES, models.models_dir(models_folder))

    def workers(count: int) -> ProcessPoolExecutor:
        return ProcessPoolExecutor(
            max_workers=count,
            mp_context=get_context("spawn"),
            initializer=_start_worker,
            initargs=(str(models_folder) if models_folder else None,),
            max_tasks_per_child=TRACKS_PER_WORKER,
        )

    pool = workers(jobs)
    waiting = iter(todo)
    again: list[tuple[Path, int, float]] = []  # in a worker's hands when one died
    running: dict[Future[Analysis | str], tuple[Path, int, float]] = {}
    last_commit = time.monotonic()
    deaths = 0
    try:
        while True:
            while len(running) < jobs * 2 and not cut():
                queued = again.pop() if again else next(waiting, None)
                if queued is None:
                    break
                if not moved(queued):
                    running[pool.submit(_work, str(queued[0]), level)] = queued
            if not running:
                break
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            try:
                for future in done:
                    result = future.result()
                    record(running.pop(future), result)
                    deaths = 0
            except BrokenProcessPool:
                # A worker was killed, most likely for want of memory. Every track the
                # workers had goes back in the queue, and the work goes on with one fewer.
                deaths += 1
                store.commit()
                pool.shutdown(wait=False, cancel_futures=True)
                if deaths >= DEATHS_IN_A_ROW:
                    raise WorkersKeepDying(str(next(iter(running.values()))[0])) from None
                again.extend(running.values())
                running.clear()
                jobs = max(1, jobs - 1)
                if report:
                    report(
                        progress,
                        "A worker was stopped from outside (is the machine out of memory?): "
                        f"carrying on with {jobs} at a time",
                    )
                pool = workers(jobs)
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
