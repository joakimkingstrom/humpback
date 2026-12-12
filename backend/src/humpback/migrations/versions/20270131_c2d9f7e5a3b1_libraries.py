"""The table of libraries is called that: plex_servers -> libraries

Revision ID: c2d9f7e5a3b1
Revises: b1c8e6d4f2a0
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "c2d9f7e5a3b1"
down_revision: str | None = "b1c8e6d4f2a0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rename(old: str, new: str) -> None:
    op.rename_table(old, new)
    op.execute(f"ALTER SEQUENCE {old}_id_seq RENAME TO {new}_id_seq")
    # Its own constraints, and every foreign key to it, are named after it.
    op.execute(f"ALTER TABLE {new} RENAME CONSTRAINT pk_{old} TO pk_{new}")
    op.execute(
        f"ALTER TABLE {new} RENAME CONSTRAINT uq_{old}_machine_identifier"
        f" TO uq_{new}_machine_identifier"
    )
    op.execute(
        f"""
        DO $$
        DECLARE c record;
        BEGIN
          FOR c IN
            SELECT conrelid::regclass AS tbl, conname FROM pg_constraint
            WHERE contype = 'f' AND confrelid = '{new}'::regclass
              AND right(conname, {len(old) + 1}) = '_{old}'
          LOOP
            EXECUTE format(
              'ALTER TABLE %s RENAME CONSTRAINT %I TO %I',
              c.tbl, c.conname, left(c.conname, length(c.conname) - {len(old)}) || '{new}'
            );
          END LOOP;
        END $$;
        """  # noqa: S608
    )


def upgrade() -> None:
    # A row is a library: Humpback's own (a music folder), or a Plex server's, mirrored to
    # bring things over from.
    _rename("plex_servers", "libraries")


def downgrade() -> None:
    _rename("libraries", "plex_servers")
