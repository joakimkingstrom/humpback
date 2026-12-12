"""Someone's connection to a library is called that: user_servers -> library_connections

Revision ID: f5a2c8b6d4e1
Revises: e4f1b9a7c5d3
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "f5a2c8b6d4e1"
down_revision: str | None = "e4f1b9a7c5d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# How a name changes (SQL, `%s` the name), and which names it's for.
_UP = (
    "replace(replace(replace(%s, 'user_servers', 'library_connections'),"
    " 'user_server_id', 'connection_id'), 'user_server', 'connection')"
)
_UP_FOR = "position('user_server' in %s) > 0"
_DOWN = (
    "replace(replace(regexp_replace(%s, '_connection$', '_user_server'),"
    " 'library_connections', 'user_servers'), 'connection_id', 'user_server_id')"
)
_DOWN_FOR = (
    "(position('library_connections' in %s) > 0 OR position('connection_id' in %s) > 0"
    " OR %s ~ '^ix_.*_connection$')"
)


def _rename(table: tuple[str, str], column: tuple[str, str], name: str, names: str) -> None:
    """The table, its sequence, the columns that point at it, and every constraint and
    index named after either. The same key inside stored JSON (queued jobs' arguments)
    follows."""
    op.rename_table(*table)
    op.execute(f"ALTER SEQUENCE {table[0]}_id_seq RENAME TO {table[1]}_id_seq")
    con, rel = name % "conname", name % "relname"
    for_con, for_rel = names.replace("%s", "conname"), names.replace("%s", "relname")
    op.execute(
        f"""
        DO $$
        DECLARE r record;
        BEGIN
          FOR r IN
            SELECT c.table_name FROM information_schema.columns c
            JOIN information_schema.tables t USING (table_schema, table_name)
            WHERE c.table_schema = current_schema() AND t.table_type = 'BASE TABLE'
              AND c.column_name = '{column[0]}'
          LOOP
            EXECUTE format(
              'ALTER TABLE %I RENAME COLUMN %I TO %I', r.table_name, '{column[0]}', '{column[1]}'
            );
          END LOOP;
          FOR r IN
            SELECT conrelid::regclass AS tbl, conname, {con} AS renamed FROM pg_constraint
            WHERE connamespace = current_schema()::regnamespace AND conrelid <> 0 AND {for_con}
          LOOP
            EXECUTE format(
              'ALTER TABLE %s RENAME CONSTRAINT %I TO %I', r.tbl, r.conname, r.renamed
            );
          END LOOP;
          FOR r IN
            SELECT relname, {rel} AS renamed FROM pg_class
            WHERE relnamespace = current_schema()::regnamespace AND relkind IN ('i', 'I')
              AND {for_rel}
          LOOP
            EXECUTE format('ALTER INDEX %I RENAME TO %I', r.relname, r.renamed);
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
              '"{column[0]}" ?:', '"{column[1]}":', r.data_type,
              r.column_name, '"{column[0]}" ?:'
            );
          END LOOP;
        END $$;
        """  # noqa: S608
    )


def upgrade() -> None:
    _rename(
        ("user_servers", "library_connections"), ("user_server_id", "connection_id"), _UP, _UP_FOR
    )


def downgrade() -> None:
    _rename(
        ("library_connections", "user_servers"),
        ("connection_id", "user_server_id"),
        _DOWN,
        _DOWN_FOR,
    )
