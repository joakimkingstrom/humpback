"""Database migrations: Alembic for Humpback's own tables, plus procrastinate's schema.

Procrastinate ships its schema as SQL plus incremental migration files. On a fresh
database the full schema is applied and all bundled migrations are marked as done; on
later runs (after upgrading procrastinate) any new migration files are applied in order.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import psycopg
from alembic import command
from alembic.config import Config
from procrastinate.schema import SchemaManager

from humpback.config import get_settings

log = logging.getLogger(__name__)

TRACKING_TABLE = "humpback_procrastinate_migrations"  # constant; safe to interpolate
OLD_TRACKING_TABLE = "plekstender_procrastinate_migrations"  # its name before the app was renamed
# Serialises concurrent `migrate` runs (e.g. two db-init containers).
MIGRATE_LOCK_ID = 0x524F4D49  # "ROMI"


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", "humpback:migrations")
    return cfg


def run_alembic() -> None:
    command.upgrade(alembic_config(), "head")


def _migration_files() -> list[Path]:
    path = Path(SchemaManager.get_migrations_path())
    return sorted(p for p in path.glob("*.sql"))


def _runs_alone(sql: str) -> bool:
    """A migration that can't run inside a transaction: procrastinate builds and drops some
    indexes CONCURRENTLY (so the job table isn't locked), each in a file of its own."""
    return "CONCURRENTLY" in sql.upper()


def _from_old_name(conn: psycopg.Connection[Any]) -> None:
    """A database from when the app was called Plekstender: its record of procrastinate's
    migrations and its waiting jobs take the new name (a job is found by its task's name,
    which starts with the package's). Does nothing anywhere else, so it's safe every run."""
    row = conn.execute(
        "SELECT to_regclass(%s) IS NOT NULL, to_regclass(%s) IS NOT NULL",
        (OLD_TRACKING_TABLE, TRACKING_TABLE),
    ).fetchone()
    if row and row[0] and not row[1]:
        log.info("renaming %s to %s", OLD_TRACKING_TABLE, TRACKING_TABLE)
        conn.execute(f"ALTER TABLE {OLD_TRACKING_TABLE} RENAME TO {TRACKING_TABLE}")
    for table in ("procrastinate_jobs", "procrastinate_periodic_defers"):
        found = conn.execute("SELECT to_regclass(%s) IS NOT NULL", (table,)).fetchone()
        if found and found[0]:
            conn.execute(
                f"UPDATE {table} SET task_name = 'humpback.' || substr(task_name, 13) "  # noqa: S608
                "WHERE task_name LIKE 'plekstender.%'"
            )


def apply_procrastinate_schema(conninfo: str) -> list[str]:
    """Returns the names of the procrastinate migrations applied in this run.

    Each migration runs in its own transaction and is recorded with it, except those that
    can't run in one (see _runs_alone): they run on their own and are recorded straight
    after. A session lock keeps two containers from migrating at once."""
    applied: list[str] = []
    with psycopg.connect(conninfo, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATE_LOCK_ID,))
        try:
            _from_old_name(conn)
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS {TRACKING_TABLE} ("
                "name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
            )
            row = conn.execute("SELECT to_regclass('procrastinate_jobs') IS NOT NULL").fetchone()
            installed = bool(row and row[0])
            files = _migration_files()
            record = f"INSERT INTO {TRACKING_TABLE} (name) VALUES (%s) ON CONFLICT DO NOTHING"  # noqa: S608

            if not installed:
                log.info("installing procrastinate schema")
                with conn.transaction():
                    conn.execute(SchemaManager.get_schema())
                    for f in files:
                        conn.execute(record, (f.name,))
                return applied

            done = {r[0] for r in conn.execute(f"SELECT name FROM {TRACKING_TABLE}")}  # noqa: S608
            if not done:
                raise RuntimeError(
                    "procrastinate schema exists but no migrations are recorded in "
                    f"{TRACKING_TABLE}; refusing to guess which migrations to apply"
                )
            for f in files:
                if f.name in done:
                    continue
                log.info("applying procrastinate migration %s", f.name)
                sql = f.read_text()
                if _runs_alone(sql):
                    conn.execute(sql)
                    conn.execute(record, (f.name,))
                else:
                    with conn.transaction():
                        conn.execute(sql)
                        conn.execute(record, (f.name,))
                applied.append(f.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (MIGRATE_LOCK_ID,))
    return applied


def migrate() -> None:
    settings = get_settings()
    log.info("running database migrations")
    run_alembic()
    apply_procrastinate_schema(settings.libpq_url)
    log.info("database is up to date")
