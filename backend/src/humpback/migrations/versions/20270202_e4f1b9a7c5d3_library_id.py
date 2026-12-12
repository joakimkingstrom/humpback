"""A library's number is called that everywhere: server_id -> library_id

Revision ID: e4f1b9a7c5d3
Revises: d3e0a8f6b4c2
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "e4f1b9a7c5d3"
down_revision: str | None = "d3e0a8f6b4c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rename(old: str, new: str, but: str) -> None:
    """Every column called `old`, and every constraint and index named after one, takes
    the new name (but not names with `but` in them: the connection's number is another
    thing). The same key inside stored JSON (line-ups, queued jobs' arguments) follows."""
    op.execute(
        f"""
        DO $$
        DECLARE r record;
        BEGIN
          FOR r IN
            SELECT c.table_name, c.column_name FROM information_schema.columns c
            JOIN information_schema.tables t USING (table_schema, table_name)
            WHERE c.table_schema = current_schema() AND t.table_type = 'BASE TABLE'
              AND c.column_name = '{old}'
          LOOP
            EXECUTE format(
              'ALTER TABLE %I RENAME COLUMN %I TO %I', r.table_name, r.column_name, '{new}'
            );
          END LOOP;
          FOR r IN
            SELECT conrelid::regclass AS tbl, conname FROM pg_constraint
            WHERE connamespace = current_schema()::regnamespace AND conrelid <> 0
              AND position('{old}' in conname) > 0 AND position('{but}' in conname) = 0
          LOOP
            EXECUTE format(
              'ALTER TABLE %s RENAME CONSTRAINT %I TO %I',
              r.tbl, r.conname, replace(r.conname, '{old}', '{new}')
            );
          END LOOP;
          FOR r IN
            SELECT relname FROM pg_class
            WHERE relnamespace = current_schema()::regnamespace AND relkind IN ('i', 'I')
              AND position('{old}' in relname) > 0 AND position('{but}' in relname) = 0
          LOOP
            EXECUTE format(
              'ALTER INDEX %I RENAME TO %I', r.relname, replace(r.relname, '{old}', '{new}')
            );
          END LOOP;
          FOR r IN
            SELECT c.table_name, c.column_name, c.data_type FROM information_schema.columns c
            JOIN information_schema.tables t USING (table_schema, table_name)
            WHERE c.table_schema = current_schema() AND t.table_type = 'BASE TABLE'
              AND c.data_type IN ('json', 'jsonb')
          LOOP
            EXECUTE format(
              'UPDATE %I SET %I = regexp_replace(%I::text, %L, %L, ''g'')::%s'
              ' WHERE %I::text ~ %L',
              r.table_name, r.column_name, r.column_name,
              '"{old}(s?)" ?:', '"{new}\\1":', r.data_type,
              r.column_name, '"{old}s?" ?:'
            );
          END LOOP;
        END $$;
        """  # noqa: S608
    )


def upgrade() -> None:
    _rename("server_id", "library_id", but="user_server_id")


def downgrade() -> None:
    _rename("library_id", "server_id", but="(nothing)")
