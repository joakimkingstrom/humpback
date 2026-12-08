"""The `plek-sonic` command."""

from __future__ import annotations

import argparse
import os
import signal
import sys
import time
from pathlib import Path

import numpy as np

from plek_sonic import __version__, instruments, models
from plek_sonic.analyse import Progress, WorkersKeepDying, analyse_folder
from plek_sonic.search import ask, similar
from plek_sonic.store import Store


def _db(args: argparse.Namespace, folder: Path | None = None) -> Path:
    if args.db:
        return Path(args.db)
    if env := os.environ.get("PLEK_SONIC_DB"):
        return Path(env)
    if folder is None:
        sys.exit("Say where the results file is with --db (or PLEK_SONIC_DB).")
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


def _jobs(args: argparse.Namespace) -> int:
    """How many tracks at once: as asked, else PLEK_SONIC_JOBS, else half the cores, or
    fewer when there isn't the memory for that many."""
    asked = args.jobs or int(os.environ.get("PLEK_SONIC_JOBS") or 0)
    if asked > 0:
        return asked
    jobs = max(1, (os.cpu_count() or 2) // 2)
    free = _free_memory()
    return jobs if free is None else max(1, min(jobs, free // WORKER_MEMORY))


def _analyse(args: argparse.Namespace) -> int:
    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        sys.exit(f"{folder} isn't a folder.")
    store = Store(_db(args, folder))
    jobs = _jobs(args)

    def report(p: Progress, what: str) -> None:
        done = p.analysed + p.failed
        left = (p.todo - done) * p.working / done if done else 0
        if not args.quiet:
            print(f"[{done}/{p.todo}, about {_time(left)} left] {what}", flush=True)

    if not getattr(args, "only_news", False):
        print(f"Looking through {folder}…", flush=True)
    try:
        p = analyse_folder(
            folder,
            store,
            jobs=jobs,
            models_folder=_models(args),
            limit=args.limit,
            retry_failed=args.retry_failed,
            report=report,
        )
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
    if getattr(args, "only_news", False) and not (p.analysed or p.moved or p.failed or p.removed):
        return 0  # (watching: a look that found nothing new says nothing)
    print(
        f"{'Stopped' if p.stopped else 'Done'} in {_time(p.seconds)}: {p.found} files, "
        f"{p.analysed} analysed, {p.known} already known, {p.moved} moved or retagged, "
        f"{p.failed} couldn't be read, {p.removed} no longer there."
    )
    return 130 if p.stopped else 0


def _words(args: argparse.Namespace) -> int:
    """Work out the instruments' words (see plek_sonic.instruments), if any lack them."""
    if not _db(args).exists():
        return 0  # (nothing analysed yet: nothing to ask)
    store = Store(_db(args))
    try:
        done = instruments.learn(store, lambda: models.Words(_models(args)))
    finally:
        store.close()
    if done:
        print(f"Worked out the words for {done} instruments.")
    return 0


def _stop(_signal: int, _frame: object) -> None:
    raise KeyboardInterrupt


def _watch(args: argparse.Namespace) -> int:
    """Analyse the folder, then again every so often, for what's new: how it runs as a
    service. Stops cleanly when told to (what's been analysed is kept)."""
    signal.signal(signal.SIGTERM, _stop)
    args.limit, args.retry_failed, args.only_news, runs = None, False, False, 0
    try:
        while True:
            # Files that couldn't be read get another try once a day or so, not every time.
            args.retry_failed = runs > 0 and runs % max(1, round(24 * 60 / args.every)) == 0
            # The instruments' words, before the look: a first look can take days, and what's
            # already analysed can be asked meanwhile. (Nothing to do once they're there.)
            if not args.no_words:
                try:
                    _words(args)
                except Exception as exc:
                    print(f"The instruments' words couldn't be worked out ({exc}); next time.")
            if not Path(args.folder).is_dir() or not any(Path(args.folder).iterdir()):
                print(f"{args.folder} is empty or missing: is the music folder mounted?")
            elif _analyse(args) == 130:
                return 0
            runs += 1
            args.only_news = True  # (after the first look)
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
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="plek-sonic",
        description="Sonic analysis for a music library: what each track sounds like, kept in "
        "an open SQLite file.",
    )
    parser.add_argument("--version", action="version", version=f"plek-sonic {__version__}")
    parser.add_argument("--db", help="the results file (default: FOLDER/.sonic/sonic.db)")
    parser.add_argument("--models", help="where the models are kept (default: ~/.cache/plek-sonic)")
    commands = parser.add_subparsers(dest="command", required=True)

    c = commands.add_parser("analyse", help="analyse what's new or changed in a music folder")
    c.add_argument("folder")
    c.add_argument("--jobs", type=int, help="tracks at once (default: half the cores)")
    c.add_argument("--limit", type=int, help="stop after this many tracks")
    c.add_argument("--retry-failed", action="store_true", help="try unreadable files again")
    c.add_argument("--quiet", action="store_true", help="only the summary")
    c.set_defaults(run=_analyse)

    c = commands.add_parser("watch", help="analyse a music folder, and again whenever it's due")
    c.add_argument("folder")
    c.add_argument("--jobs", type=int, help="tracks at once (default: half the cores)")
    c.add_argument("--every", type=float, default=60, help="minutes between looks (default: 60)")
    c.add_argument(
        "--no-words",
        action="store_true",
        help="don't work out the instruments' words (saves a 500 MB download, once)",
    )
    c.add_argument("--quiet", action="store_true", help="only the summaries")
    c.set_defaults(run=_watch)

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
