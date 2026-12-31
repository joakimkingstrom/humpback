"""Command-line entry point: `humpback web|worker|media|echo|migrate|healthcheck|openapi`,
`humpback restore` (a backup: humpback.restore), and `humpback import-plekstender` (a one-off:
humpback.plekstender_import)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
import urllib.request

from humpback.config import get_settings


def _setup_logging() -> None:
    from humpback.logs import setup_logging

    setup_logging(get_settings().log_level)


def cmd_web(_: argparse.Namespace) -> int:
    import uvicorn

    settings = get_settings()
    if settings.web_workers > 1:
        # Each web process counts its requests in files here, added together at /metrics
        # (humpback.metrics). A new folder each start: counts begin again with the processes.
        os.environ["PROMETHEUS_MULTIPROC_DIR"] = tempfile.mkdtemp(prefix="humpback-metrics-")
    # Proxy headers are honoured for addresses in FORWARDED_ALLOW_IPS (uvicorn reads the env).
    uvicorn.run(
        "humpback.api.app:create_app",
        factory=True,
        host="0.0.0.0",  # noqa: S104 - container entry point
        port=settings.port,
        proxy_headers=True,
        log_config=None,
        server_header=False,
        # (More than one: uvicorn starts them and brings back any that stops.)
        workers=settings.web_workers if settings.web_workers > 1 else None,
    )
    return 0


# When the worker is stopped (a restart, a new image), it lets running jobs finish for this
# long, then aborts the rest: they give up their place in the queue (their locks) at once,
# instead of holding them until the worker counts as gone. Docker waits 10 s before it kills.
SHUTDOWN_GRACE_SECONDS = 5


def cmd_worker(args: argparse.Namespace) -> int:
    from humpback import service_use, watchdog
    from humpback.server_stats.counting import counting
    from humpback.worker import app, queues

    async def run() -> None:
        async with (
            app.open_async(),
            service_use.counting(),
            counting("worker"),
            watchdog.watching("worker", get_settings().watchdog_seconds * 5),
        ):
            await app.run_worker_async(
                queues=queues(),  # (not humpback.network's: the echo container's)
                concurrency=args.concurrency,
                install_signal_handlers=True,
                shutdown_graceful_timeout=SHUTDOWN_GRACE_SECONDS,
            )

    asyncio.run(run())
    return 0


def cmd_media(_: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run(
        "humpback.media:create_app",
        factory=True,
        host="0.0.0.0",  # noqa: S104 - container entry point (its network has only the web app)
        port=get_settings().media_port,
        log_config=None,
        server_header=False,
    )
    return 0


def cmd_echo(_: argparse.Namespace) -> int:
    from humpback.echo import run

    asyncio.run(run(get_settings()))
    return 0


def cmd_migrate(_: argparse.Namespace) -> int:
    from humpback.migrate import migrate

    migrate()
    # The one folder the echo container writes to (the analysis taken from the network),
    # mounted on its own there, so it has to be there before the container starts.
    (get_settings().data_dir / "sonic").mkdir(parents=True, exist_ok=True)
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    """Put a backup back, in place of what's here (humpback.restore)."""
    from pathlib import Path

    from humpback import restore
    from humpback.backup import BackupError

    settings = get_settings()
    try:
        with restore.opened(Path(args.file)) as z:
            print("Checking the backup…", flush=True)
            found = restore.look(z, settings, other_key=args.other_key)
            print(f"A backup of {found.made_at}, made by Humpback {found.version}.")
            if not args.yes:
                print("Everything in Humpback now is replaced by what's in it. Music files aren't.")
                if input('Type "restore" to go on: ').strip().lower() != "restore":
                    print("Nothing was changed.")
                    return 1
            print("Restoring…", flush=True)
            files, sonic = restore.restore(z, settings)
    except BackupError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except EOFError:
        print("Nothing was changed. To go on without being asked, add --yes.", file=sys.stderr)
        return 1
    also = ", and the sonic analysis's results" if sonic else ""
    print(f"Done: the database, {files:,} files{also}. Start Humpback again.")
    return 0


def cmd_healthcheck(args: argparse.Namespace) -> int:
    settings = get_settings()
    if args.target in ("web", "media"):
        port, path = settings.port, "/api/health"
        if args.target == "media":
            port, path = settings.media_port, "/health"
        url = f"http://127.0.0.1:{port}{path}"
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                return 0 if resp.status == 200 else 1
        except OSError:
            return 1

    from humpback.api.routes.health import worker_is_healthy
    from humpback.db import get_sessionmaker
    from humpback.db.instance import get_worker_heartbeat

    async def check() -> bool:
        async with get_sessionmaker()() as db:
            return worker_is_healthy(await get_worker_heartbeat(db))

    return 0 if asyncio.run(check()) else 1


def cmd_openapi(_: argparse.Namespace) -> int:
    from humpback.api.app import create_app

    json.dump(create_app().openapi(), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


def cmd_import_plekstender(args: argparse.Namespace) -> int:
    """Take in one person's export from a Plekstender instance (humpback.plekstender_import)."""
    from sqlalchemy import select

    from humpback import plekstender_import
    from humpback.db import get_sessionmaker
    from humpback.db.models import User

    if args.file == "-":
        raw = sys.stdin.buffer.read()
    else:
        with open(args.file, "rb") as f:
            raw = f.read()
    try:
        export = plekstender_import.read_export(raw)
    except plekstender_import.NotAnExport as exc:
        print(str(exc), file=sys.stderr)
        return 1

    async def run() -> int:
        async with get_sessionmaker()() as db:
            user = await db.scalar(select(User).where(User.username == args.user))
            if user is None:
                print(f"Nobody here is called {args.user!r}", file=sys.stderr)
                return 1
            try:
                came = await plekstender_import.take_in(db, user, export)
            except plekstender_import.NotAnExport as exc:
                print(str(exc), file=sys.stderr)
                return 1
        if came.pop("no_library"):
            print(
                "No music folder's library for this person yet: ratings and play counts were "
                "left out. Run it again once the library has been read."
            )
        print(
            f"{came['items']} tracks, albums, and artists got a rating or scrobbles; "
            f"{came['listens']} scrobbles, {came['gigs']} gigs, and {came['upcoming']} upcoming "
            "gigs came over."
        )
        return 0

    return asyncio.run(run())


def cmd_plugin(args: argparse.Namespace) -> int:
    """Check a plugin's file (humpback.plugins.manifest), print the format's JSON Schema, or
    print the index of a folder of plugins (humpback.plugins.index)."""
    import json
    from pathlib import Path

    from humpback.plugins import index, manifest

    if args.action == "schema":
        print(json.dumps(manifest.schema(), indent=2))
        return 0
    if args.action == "index":
        try:
            built = index.build(Path(args.file or "."))
        except manifest.ManifestError as exc:
            print(f"Not a plugin Humpback can use: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(built, indent=2, ensure_ascii=False))
        return 0
    if not args.file:
        print("Name the plugin's file: humpback plugin check FILE", file=sys.stderr)
        return 2
    try:
        with open(args.file, "rb") as handle:
            found, sha = manifest.read(handle.read())
    except OSError as exc:
        print(f"Couldn't read {args.file}: {exc}", file=sys.stderr)
        return 1
    except manifest.ManifestError as exc:
        print(f"{args.file} isn't a plugin Humpback can use:\n{exc}", file=sys.stderr)
        return 1
    print(f"{found.name} {found.version} ({found.kind}, by {found.ask.by}) is fine.")
    print(f"SHA-256: {sha}")
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="humpback")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("web", help="Run the web app (API + frontend)").set_defaults(func=cmd_web)
    worker = sub.add_parser("worker", help="Run the background job worker")
    worker.add_argument("--concurrency", type=int, default=4)
    worker.set_defaults(func=cmd_worker)
    sub.add_parser(
        "media", help="Run the media service (music files, for the web app)"
    ).set_defaults(func=cmd_media)
    sub.add_parser(
        "echo", help="Run the echo container (humpback.network, through a buoy)"
    ).set_defaults(func=cmd_echo)
    sub.add_parser("migrate", help="Apply database migrations").set_defaults(func=cmd_migrate)
    back = sub.add_parser("restore", help="Put a backup back, in place of what's here")
    back.add_argument("file", help="The backup (Settings → Backup makes them)")
    back.add_argument("--yes", action="store_true", help="Don't ask first")
    back.add_argument(
        "--other-key",
        action="store_true",
        help="Restore it even if it's from a server with another APP_SECRET_KEY",
    )
    back.set_defaults(func=cmd_restore)
    hc = sub.add_parser("healthcheck", help="Exit 0 if the given service is healthy")
    hc.add_argument("target", choices=["web", "worker", "media"])
    hc.set_defaults(func=cmd_healthcheck)
    sub.add_parser("openapi", help="Print the OpenAPI schema").set_defaults(func=cmd_openapi)
    took = sub.add_parser(
        "import-plekstender",
        help="Take in one person's export from Plekstender (scripts/plekstender-export.sql)",
    )
    took.add_argument("file", help="The export (JSON, gzipped or not), or - for standard input")
    took.add_argument("--user", required=True, help="Whose it becomes here: their name")
    took.set_defaults(func=cmd_import_plekstender)

    plugin = sub.add_parser(
        "plugin",
        help="Check a plugin's file, print its JSON Schema, or print a plugin index",
    )
    plugin.add_argument("action", choices=["check", "schema", "index"])
    plugin.add_argument(
        "file",
        nargs="?",
        help="The plugin's file (check), or the folder with plugins/ in it (index; default .)",
    )
    plugin.set_defaults(func=cmd_plugin)

    args = parser.parse_args(argv)
    if args.command not in ("openapi", "plugin"):
        _setup_logging()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
