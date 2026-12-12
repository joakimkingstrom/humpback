"""An artist's, album's or track's number is its item key: rating_key -> item_key

Revision ID: a6b3d9c7e5f2
Revises: f5a2c8b6d4e1
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "a6b3d9c7e5f2"
down_revision: str | None = "f5a2c8b6d4e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rename(old: str, new: str) -> None:
    """Every column with `old` in its name (artist_…, album_…, …s), and every constraint
    and index named after one, takes the new name. The same keys inside stored JSON
    (line-ups, queues, queued jobs' arguments) follow."""
    op.execute(
        f"""
        DO $$
        DECLARE r record;
        BEGIN
          FOR r IN
            SELECT c.table_name, c.column_name FROM information_schema.columns c
            JOIN information_schema.tables t USING (table_schema, table_name)
            WHERE c.table_schema = current_schema() AND t.table_type = 'BASE TABLE'
              AND position('{old}' in c.column_name) > 0
          LOOP
            EXECUTE format(
              'ALTER TABLE %I RENAME COLUMN %I TO %I',
              r.table_name, r.column_name, replace(r.column_name, '{old}', '{new}')
            );
          END LOOP;
          FOR r IN
            SELECT conrelid::regclass AS tbl, conname FROM pg_constraint
            WHERE connamespace = current_schema()::regnamespace AND conrelid <> 0
              AND position('{old}' in conname) > 0
          LOOP
            EXECUTE format(
              'ALTER TABLE %s RENAME CONSTRAINT %I TO %I',
              r.tbl, r.conname, replace(r.conname, '{old}', '{new}')
            );
          END LOOP;
          FOR r IN
            SELECT relname FROM pg_class
            WHERE relnamespace = current_schema()::regnamespace AND relkind IN ('i', 'I')
              AND position('{old}' in relname) > 0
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
              '"([a-z_]*){old}(s?)" ?:', '"\\1{new}\\2":', r.data_type,
              r.column_name, '"[a-z_]*{old}s?" ?:'
            );
          END LOOP;
        END $$;
        """  # noqa: S608
    )


def upgrade() -> None:
    _rename("rating_key", "item_key")


def downgrade() -> None:
    _rename("item_key", "rating_key")
