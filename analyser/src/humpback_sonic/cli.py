"""The `humpback-sonic` command."""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
from pathlib import Path

import numpy as np

from humpback_sonic import __version__, benchmark, covers, instruments, models, usage
from humpback_sonic.analyse import Progress, WorkersKeepDying, analyse_folder
from humpback_sonic.asked import ASKED_FILE
from humpback_sonic.asked import learn as learn_asked
from humpback_sonic.search import ask, similar
from humpback_sonic.store import LEVELS, Store


def _db(args: argparse.Namespace, folder: Path | None = None) -> Path:
    if args.db:
        return Path(args.db)
    if env := os.environ.get("HUMPBACK_SONIC_DB"):
        return Path(env)
    if folder is None:
        sys.exit("Say where the results file is with --db (or HUMPBACK_SONIC_DB).")
    return folder / ".sonic" / "sonic.db"


def _models(args: argparse.Namespace) -> Path | None:
    return Path(args.models) if args.models else None


def _time(seconds: float) -> str:
    minutes, s = divmod(int(seconds), 60)
    hours, m = divmod(minutes, 60)
    return f"{hours}h{m:02}m" if hours else f"{m}m{s:02}s"


# What a worker may take while it's on a long track, with room to spare.
WORKER_MEMORY = 1536 * 1024 * 1024


def _free_memory() -> int | None:
    """The memory programs can still have, in bytes (Linux; elsewhere it isn't known)."""
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError):
        pass
    return None


# Beside the results file: what whoever runs the analyser as a service wants of it, read at
# every look, so it can be changed while it runs (by hand, or by a program such as
# Humpback). `{"jobs": 4, "level": "thorough", "quick_first": true}`, each one optional.
# `"on": false` pauses watching (`true` starts it, when it was started to wait for that:
# `watch --wait-to-start`, or HUMPBACK_SONIC_WAIT=1).
# `"folders": ["/music2"]`: more music folders to analyse after the one it was started with,
# into the same results (each as this program sees it).
SETTINGS_FILE = "settings.json"
# Beside it, optionally: the files to analyse before the rest, a path a line, the most wanted
# first (Humpback writes the most played there). Read at every look.
FIRST_FILE = "first.txt"
# With "quick first", this many tracks are done at the better level between looks for new
# music, so a new album never waits for the whole library's second round.
ROUND = 500


def _settings(args: argparse.Namespace) -> dict[str, object]:
    """The settings file's choices (nothing when there's none, or it can't be read)."""
    try:
        folder = Path(args.folder).resolve() if getattr(args, "folder", None) else None
        found = json.loads((_db(args, folder).parent / SETTINGS_FILE).read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _folders(args: argparse.Namespace) -> list[Path]:
    """The folders to analyse: the one asked for, then the settings file's others. One that
    isn't there, or is empty, is left out with a word about it: most likely it isn't mounted,
    and looking through it would forget everything analysed in it."""
    main = Path(args.folder).resolve()
    out = [main]
    more = _settings(args).get("folders")
    for given in more if isinstance(more, list) else []:
        if not isinstance(given, str) or not given.startswith("/"):
            continue
        folder = Path(given).resolve()
        if any(
            folder == other or folder in other.parents or other in folder.parents for other in out
        ):
            continue  # (the same folder, or one inside another: its files would be read twice)
        try:
            there = folder.is_dir() and any(folder.iterdir())
        except OSError:
            there = False
        if there:
            out.append(folder)
        elif not getattr(args, "only_news", False):
            print(f"{folder} is empty or missing here: is that music folder mounted?", flush=True)
    return out


def _first(args: argparse.Namespace, folder: Path) -> list[str]:
    try:
        lines = (_db(args, folder).parent / FIRST_FILE).read_text().splitlines()
    except (OSError, ValueError):
        return []
    return [line for line in lines if line.strip()]


def _stamp(args: argparse.Namespace) -> tuple[float | None, ...]:
    """When the settings and the list of what's first were last written."""
    folder = Path(args.folder).resolve()
    out: list[float | None] = []
    for name in (SETTINGS_FILE, FIRST_FILE, ASKED_FILE):
        try:
            out.append((_db(args, folder).parent / name).stat().st_mtime)
        except OSError:
            out.append(None)
    return tuple(out)


def _jobs(args: argparse.Namespace) -> int:
    """How many tracks at once: as asked on the command line, else the settings file's, else
    HUMPBACK_SONIC_JOBS, else half the cores, or fewer when there isn't the memory for that
    many."""
    chosen = _settings(args).get("jobs")
    asked = (
        args.jobs
        or (chosen if isinstance(chosen, int) and not isinstance(chosen, bool) else 0)
        or int(os.environ.get("HUMPBACK_SONIC_JOBS") or 0)
    )
    jobs = asked if asked > 0 else max(1, (os.cpu_count() or 2) // 2)
    # (Never more than there's memory for, even when asked: a worker the machine stops for
    # want of memory stops the look. Settings made on a bigger machine, say.)
    free = _free_memory()
    return jobs if free is None else max(1, min(jobs, free // WORKER_MEMORY))


def _on(args: argparse.Namespace) -> bool:
    """Whether watching analyses now: unless the settings file says `"on": false`; and, when
    started to wait, only once it says `"on": true` (Humpback asks first)."""
    on = _settings(args).get("on")
    if isinstance(on, bool):
        return on
    wait = getattr(args, "wait_to_start", False) or (
        os.environ.get("HUMPBACK_SONIC_WAIT") or ""
    ).lower() in ("1", "true", "yes")
    return not wait


def _level(args: argparse.Namespace) -> str:
    """The level to analyse at: as asked on the command line, else the settings file's, else
    HUMPBACK_SONIC_LEVEL, else thorough."""
    for asked in (args.level, _settings(args).get("level"), os.environ.get("HUMPBACK_SONIC_LEVEL")):
        if asked in LEVELS:
            return str(asked)
    return "thorough"


def _quick_first(args: argparse.Namespace) -> bool:
    """Whether everything gets the quick level before anything gets a better one."""
    chosen = _settings(args).get("quick_first")
    if args.quick_first or chosen is True:
        return True
    env = (os.environ.get("HUMPBACK_SONIC_QUICK_FIRST") or "").lower() in ("1", "true", "yes")
    return env and chosen is not False


def _analyse(args: argparse.Namespace) -> int:
    """Analyse the folder at the level asked for. With "quick first" and a better level
    asked for: everything new at the quick level, then the better one."""
    args.stamp = _stamp(args)
    level = _level(args)
    if _quick_first(args) and level != "quick":
        code = _analyse_at(args, "quick", None)
        if code != 0 or getattr(args, "more", False):
            return code  # (stopped, or the settings changed: look again with them)
        # (Watching: a round of the better level at a time. Its `more` says to look again
        # straight away.)
        return _analyse_at(args, level, ROUND if getattr(args, "rounds", False) else None)
    return _analyse_at(args, level, None)


def _sum(a: Progress, b: Progress) -> Progress:
    """Two folders' progress as one."""
    return Progress(
        found=a.found + b.found, known=a.known + b.known, moved=a.moved + b.moved,
        analysed=a.analysed + b.analysed, failed=a.failed + b.failed,
        not_audio=a.not_audio + b.not_audio, removed=a.removed + b.removed,
        seconds=a.seconds + b.seconds, working=a.working + b.working,
        stopped=a.stopped or b.stopped, interrupted=a.interrupted or b.interrupted,
        topped_up=a.topped_up + b.topped_up,
    )  # fmt: skip


def _analyse_at(args: argparse.Namespace, level: str, most: int | None) -> int:
    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        sys.exit(f"{folder} isn't a folder.")
    store = Store(_db(args, folder))
    jobs = _jobs(args)
    limit = args.limit if most is None else most

    def report(p: Progress, what: str) -> None:
        done = p.analysed + p.failed + p.not_audio
        usage.left(max(0, p.todo - done))
        left = (p.todo - done) * p.working / done if done else 0
        if not args.quiet:
            print(f"[{done}/{p.todo}, about {_time(left)} left] {what}", flush=True)

    p = Progress()
    try:
        # (Every folder into the same results, one after the other: the first, then the
        # settings file's others.)
        for place in _folders(args):
            if not getattr(args, "only_news", False):
                print(f"Looking through {place}…", flush=True)
            # (A round that's used up: the next folder is only counted, so what's left is known.)
            done = p.analysed + p.failed + p.not_audio
            left = None if limit is None else max(0, limit - done)
            base = Progress(
                found=p.found, known=p.known, moved=p.moved, analysed=p.analysed,
                failed=p.failed, not_audio=p.not_audio, working=p.working,
                topped_up=p.topped_up,
            )  # fmt: skip

            def summed(now: Progress, what: str, base: Progress = base) -> None:
                report(_sum(base, now), what)

            p = _sum(
                p,
                analyse_folder(
                    place,
                    store,
                    jobs=jobs,
                    models_folder=_models(args),
                    limit=left,
                    retry_failed=args.retry_failed,
                    report=summed,
                    level=level,
                    first=_first(args, folder),
                    # (Watching: a change to the settings or the list is taken up at once,
                    # not after a look that can take days.)
                    interrupt=(lambda: _stamp(args) != args.stamp)
                    if getattr(args, "rounds", False)
                    else None,
                ),
            )
            if p.stopped or p.interrupted:
                break
    except WorkersKeepDying as stuck:
        # (What's analysed is kept. As a service, the next look tries again.)
        print(
            "Stopped: the workers keep being stopped from outside, the last while on "
            f"{stuck}. Is there memory to spare (about 1.5 GB for each track at once)?",
            flush=True,
        )
        return 1
    finally:
        store.close()
    args.more = p.interrupted
    if getattr(args, "only_news", False) and not (
        p.analysed or p.moved or p.failed or p.removed or p.topped_up
    ):
        return 0  # (watching: a look that found nothing new says nothing)
    left = max(0, p.todo - p.analysed - p.failed - p.not_audio) if most is not None else 0
    args.more = left > 0 or p.interrupted
    if p.interrupted:
        print("What's asked of the analyser changed: looking again.", flush=True)
    print(
        f"{'Stopped' if p.stopped else 'Done'} in {_time(p.seconds)}: {p.found} files, "
        f"{p.analysed} analysed ({level}), {p.known} already known, {p.moved} moved or "
        f"retagged, {p.failed} couldn't be read, {p.removed} no longer there"
        + (f", {p.topped_up} heard for talk at their edges" if p.topped_up else "")
        + (f", {left} still to do at this level." if left else ".")
    )
    return 130 if p.stopped else 0


def _words(args: argparse.Namespace) -> int:
    """Work out the instruments' words (see humpback_sonic.instruments), if any lack them, and
    the words asked for in `words.json` beside the results (see humpback_sonic.asked)."""
    if not _db(args).exists():
        return 0  # (nothing analysed yet: nothing to ask)
    loaded: list[models.Words] = []

    def words() -> models.Words:
        if not loaded:
            loaded.append(models.Words(_models(args)))
        return loaded[0]

    store = Store(_db(args))
    try:
        done = instruments.learn(store, words)
        more = learn_asked(store, _db(args).parent / ASKED_FILE, words)
    finally:
        store.close()
    if done:
        print(f"Worked out the words for {done} instruments.")
    if more:
        print(f"Worked out {more} phrases that were asked for.")
    return 0


def _benchmark(args: argparse.Namespace) -> int:
    """Time a few of the folder's tracks at each level (see humpback_sonic.benchmark)."""
    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        sys.exit(f"{folder} isn't a folder.")
    out = _db(args, folder).parent / benchmark.BENCHMARK_FILE
    jobs = _jobs(args)
    print(f"Timing {args.tracks} tracks from {folder} at each level…", flush=True)
    found = benchmark.run(folder, out, jobs=jobs, models_folder=_models(args), count=args.tracks)
    if found is None:
        print("Nothing there could be read.")
        return 1
    seconds: dict[str, float] = found["seconds"]  # type: ignore[assignment]
    files: int = found["files"]  # type: ignore[assignment]
    for level in LEVELS:
        print(
            f"  {level:8} {seconds[level]:6.2f} s a track: about "
            f"{_time(seconds[level] * files / jobs)} for {files} files, {jobs} at once"
        )
    return 0


def _timed(args: argparse.Namespace) -> bool:
    """Once, as a service: how long each level takes here, for whoever chooses one to see."""
    timed = _db(args, Path(args.folder).resolve()).parent / benchmark.BENCHMARK_FILE
    if not args.no_benchmark and not timed.exists():
        try:
            args.tracks = benchmark.TRACKS
            _benchmark(args)
        except Exception as exc:
            print(f"The levels couldn't be timed ({exc}); next time.")
    return True


# Seconds between looks at the settings while switched off.
WAIT_LOOK = 10


def _stop(_signal: int, _frame: object) -> None:
    raise KeyboardInterrupt


def _watch(args: argparse.Namespace) -> int:
    """Analyse the folder, then again every so often, for what's new: how it runs as a
    service. Stops cleanly when told to (what's been analysed is kept)."""
    signal.signal(signal.SIGTERM, _stop)
    args.limit, args.retry_failed, args.only_news = None, False, False
    # (What it uses, for Humpback's Server stats: beside the results.)
    usage.keep_writing(_db(args, Path(args.folder)).parent)
    # (And where the words are on the album covers it asks about.)
    covers.keep_looking(_db(args, Path(args.folder)).parent, _models(args), lambda: _on(args))
    args.rounds, args.more = True, False
    waiting = False
    try:
        while True:
            # Paused, or not started yet: nothing is read till it's switched on.
            if not _on(args):
                if not waiting:
                    print("Waiting to be switched on (in Humpback: Settings → Sonic analysis).")
                    waiting = True
                time.sleep(WAIT_LOOK)
                continue
            if waiting:
                print("Switched on.", flush=True)
                waiting = False
            # (Files that couldn't be read are tried again once they change, not by the clock:
            # Humpback tells its admins which, to fix. `analyse --retry-failed` tries them all.)
            # The instruments' words, before the look: a first look can take days, and what's
            # already analysed can be asked meanwhile. (Nothing to do once they're there.)
            if not args.no_words:
                try:
                    _words(args)
                except Exception as exc:
                    print(f"The instruments' words couldn't be worked out ({exc}); next time.")
            if not Path(args.folder).is_dir() or not any(Path(args.folder).iterdir()):
                print(f"{args.folder} is empty or missing: is the music folder mounted?")
            elif _timed(args) and _analyse(args) == 130:
                return 0
            args.only_news = True  # (after the first look)
            usage.left(None)
            if args.more:
                args.more = False
                continue  # (more to do at the better level: look for new music, and go on)
            time.sleep(args.every * 60)
    except KeyboardInterrupt:
        return 0


def _show(args: argparse.Namespace) -> int:
    store = Store(_db(args), readonly=True)
    audio_id = store.audio_id_of(str(Path(args.track).resolve())) or store.audio_id_of(args.track)
    if audio_id is None:
        sys.exit("That track isn't in the results file.")
    print(audio_id)
    print(
        "styles: " + ", ".join(f"{s.split('---')[-1]} {v:.2f}" for s, v in store.styles(audio_id))
    )
    for name, value in store.measures(audio_id).items():
        print(f"{name:20} {value if isinstance(value, str) else round(value, 3)}")
    return 0


def _similar(args: argparse.Namespace) -> int:
    store = Store(_db(args), readonly=True)
    audio_id = store.audio_id_of(str(Path(args.track).resolve())) or store.audio_id_of(args.track)
    if audio_id is None:
        sys.exit("That track isn't in the results file.")
    paths = store.paths()
    for other, score in similar(store, audio_id, kind=args.by, count=args.count):
        print(f"{score:.3f}  {paths.get(other, other)}")
    return 0


def _ask(args: argparse.Namespace) -> int:
    store = Store(_db(args), readonly=True)
    words = models.Words(_models(args))
    paths = store.paths()
    for audio_id, score, share in ask(
        store, words, args.phrase, against=args.against, count=args.count
    ):
        print(f"{score:.3f}  in {share:4.0%} of the track  {paths.get(audio_id, audio_id)}")
    return 0


def _fetch(args: argparse.Namespace) -> int:
    folder = models.models_dir(_models(args))
    models.fetch(models.ANALYSIS_FILES + (models.TEXT_FILES if args.words else ()), folder)
    print(f"The models are in {folder}.")
    return 0


def _stats(args: argparse.Namespace) -> int:
    store = Store(_db(args), readonly=True)
    for name, count in store.counts().items():
        print(f"{name:10} {count}")
    for level in LEVELS:
        if count := store.levels().get(level, 0):
            print(f"  {level:8} {count}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="humpback-sonic",
        description="Sonic analysis for a music library: what each track sounds like, kept in "
        "an open SQLite file.",
    )
    parser.add_argument("--version", action="version", version=f"humpback-sonic {__version__}")
    parser.add_argument("--db", help="the results file (default: FOLDER/.sonic/sonic.db)")
    parser.add_argument(
        "--models", help="where the models are kept (default: ~/.cache/humpback-sonic)"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    c = commands.add_parser("analyse", help="analyse what's new or changed in a music folder")
    c.add_argument("folder")
    c.add_argument("--jobs", type=int, help="tracks at once (default: half the cores)")
    c.add_argument("--limit", type=int, help="stop after this many tracks")
    c.add_argument("--retry-failed", action="store_true", help="try unreadable files again")
    c.add_argument(
        "--level",
        choices=LEVELS,
        help="how much of each track is heard: quick (its start and end, and its loudest "
        "half-minute: about a quarter of the time), good (all of it, less detail along "
        "the track: about four fifths) or thorough (everything; the default)",
    )
    c.add_argument(
        "--quick-first",
        action="store_true",
        help="everything at the quick level first, then at the level asked for",
    )
    c.add_argument("--quiet", action="store_true", help="only the summary")
    c.set_defaults(run=_analyse)

    c = commands.add_parser("watch", help="analyse a music folder, and again whenever it's due")
    c.add_argument("folder")
    c.add_argument("--jobs", type=int, help="tracks at once (default: half the cores)")
    c.add_argument("--every", type=float, default=60, help="minutes between looks (default: 60)")
    c.add_argument(
        "--level",
        choices=LEVELS,
        help="how much of each track is heard: quick (its start and end, and its loudest "
        "half-minute: about a quarter of the time), good (all of it, less detail along "
        "the track: about four fifths) or thorough (everything; the default)",
    )
    c.add_argument(
        "--quick-first",
        action="store_true",
        help="everything at the quick level first, then at the level asked for",
    )
    c.add_argument(
        "--no-words",
        action="store_true",
        help="don't work out the instruments' words (saves a 500 MB download, once)",
    )
    c.add_argument(
        "--no-benchmark",
        action="store_true",
        help="don't time the levels on a few tracks first (a few minutes, once)",
    )
    c.add_argument(
        "--wait-to-start",
        action="store_true",
        help='analyse only once the settings file says "on": true (also HUMPBACK_SONIC_WAIT=1)',
    )
    c.add_argument("--quiet", action="store_true", help="only the summaries")
    c.set_defaults(run=_watch)

    c = commands.add_parser(
        "benchmark", help="time a few of a folder's tracks at each level (nothing is kept)"
    )
    c.add_argument("folder")
    c.add_argument("--tracks", type=int, default=benchmark.TRACKS, help="how many (default: 20)")
    c.add_argument("--jobs", type=int, help="tracks at once, for the estimate")
    c.set_defaults(run=_benchmark)

    c = commands.add_parser("show", help="what's known about a track")
    c.add_argument("track", help="a file, or an audio id")
    c.set_defaults(run=_show)

    c = commands.add_parser("similar", help="the tracks that sound most like one")
    c.add_argument("track", help="a file, or an audio id")
    c.add_argument("--by", choices=["effnet_track", "effnet", "clap"], default="effnet_track")
    c.add_argument("-n", "--count", type=int, default=10)
    c.set_defaults(run=_similar)

    c = commands.add_parser("ask", help='find tracks by a description, like "a Hammond organ"')
    c.add_argument("phrase")
    c.add_argument(
        "--against", action="append", help="what it shouldn't be mistaken for (repeatable)"
    )
    c.add_argument("-n", "--count", type=int, default=20)
    c.set_defaults(run=_ask)

    c = commands.add_parser("models", help="download the models now")
    c.add_argument("--words", action="store_true", help="also the one for `ask` (500 MB)")
    c.set_defaults(run=_fetch)

    c = commands.add_parser(
        "words", help="work out the instruments' words now (a 500 MB download, once)"
    )
    c.set_defaults(run=_words)

    c = commands.add_parser("stats", help="how much is in the results file")
    c.set_defaults(run=_stats)

    args = parser.parse_args(argv)
    np.seterr(all="ignore")
    return int(args.run(args))


if __name__ == "__main__":
    raise SystemExit(main())
