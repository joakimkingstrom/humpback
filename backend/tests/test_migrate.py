"""Upgrading procrastinate's schema: new migrations, including ones that can't run inside
a transaction (CREATE INDEX CONCURRENTLY), are applied once and recorded."""

from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from humpback import migrate
from humpback.config import get_settings


@pytest.mark.db
def test_new_procrastinate_migrations_are_applied_once(
    migrated_db: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conninfo = get_settings().libpq_url
    alone = tmp_path / "99.00.00_01_pre_add_test_index.sql"
    alone.write_text(
        "-- built concurrently: has to run outside a transaction\n"
        "CREATE INDEX CONCURRENTLY humpback_test_idx ON procrastinate_jobs (queue_name);\n"
    )
    plain = tmp_path / "99.00.00_50_post_add_test_function.sql"
    plain.write_text(
        "CREATE FUNCTION humpback_test_fn() RETURNS int LANGUAGE sql AS 'SELECT 1';\n"
        "COMMENT ON FUNCTION humpback_test_fn() IS 'two statements in one transaction';\n"
    )
    bundled = migrate._migration_files()
    monkeypatch.setattr(migrate, "_migration_files", lambda: [*bundled, alone, plain])
    try:
        assert migrate.apply_procrastinate_schema(conninfo) == [alone.name, plain.name]
        assert migrate.apply_procrastinate_schema(conninfo) == []  # recorded: not again
        with psycopg.connect(conninfo) as conn:
            index = conn.execute("SELECT to_regclass('humpback_test_idx')").fetchone()
            assert index and index[0] is not None
    finally:
        with psycopg.connect(conninfo, autocommit=True) as conn:
            conn.execute("DROP INDEX IF EXISTS humpback_test_idx")
            conn.execute("DROP FUNCTION IF EXISTS humpback_test_fn()")
            conn.execute(
                f"DELETE FROM {migrate.TRACKING_TABLE} WHERE name LIKE '99.00.00%'"  # noqa: S608
            )


@pytest.mark.db
def test_a_database_from_the_old_name_is_carried_over(migrated_db: None) -> None:
    """The record of procrastinate's migrations and the waiting jobs were named after
    Plekstender: both take the new name, and nothing is applied twice."""
    conninfo = get_settings().libpq_url
    old = migrate.OLD_TRACKING_TABLE
    try:
        with psycopg.connect(conninfo, autocommit=True) as conn:
            conn.execute(f"ALTER TABLE {migrate.TRACKING_TABLE} RENAME TO {old}")
            conn.execute(
                "INSERT INTO procrastinate_jobs (queue_name, task_name) VALUES "
                "('renamed-test', 'plekstender.worker.sync_library'), "
                "('renamed-test', 'humpback.worker.other')"
            )
        assert migrate.apply_procrastinate_schema(conninfo) == []
        with psycopg.connect(conninfo) as conn:
            gone = conn.execute("SELECT to_regclass(%s)", (old,)).fetchone()
            assert gone and gone[0] is None
            names = conn.execute(
                "SELECT task_name FROM procrastinate_jobs "
                "WHERE queue_name = 'renamed-test' ORDER BY task_name"
            ).fetchall()
            assert [n[0] for n in names] == [
                "humpback.worker.other",
                "humpback.worker.sync_library",
            ]
    finally:
        with psycopg.connect(conninfo, autocommit=True) as conn:
            conn.execute("DELETE FROM procrastinate_jobs WHERE queue_name = 'renamed-test'")
            conn.execute(f"ALTER TABLE IF EXISTS {old} RENAME TO {migrate.TRACKING_TABLE}")
