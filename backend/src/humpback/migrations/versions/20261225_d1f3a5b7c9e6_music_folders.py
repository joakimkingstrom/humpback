"""music folders

The library of Humpback's own can have more than one music folder, each with settings of
its own. Every file read from a folder says which one it's in (its path is under that
folder); a Plex server's files have none, and stay under the server's one mapped folder.

Revision ID: d1f3a5b7c9e6
Revises: c9e1a3b5d7f4
Create Date: 2026-12-25 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1f3a5b7c9e6"
down_revision: str | None = "c9e1a3b5d7f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FILES = ("media_files", "nfo_files", "folder_images", "folder_videos")


def upgrade() -> None:
    op.create_table(
        "music_folders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("server_id", sa.Integer(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("scan_auto", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("new_music", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("tag_editing", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["server_id"],
            ["plex_servers.id"],
            name=op.f("fk_music_folders_server_id_plex_servers"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_music_folders")),
        sa.UniqueConstraint("server_id", "path", name=op.f("uq_music_folders_server_id")),
    )
    # The folder there is already: as it was, and not scanned by itself unless asked to be.
    op.execute(
        """
        INSERT INTO music_folders (server_id, path, name, tag_editing)
        SELECT id, local_path_prefix,
               COALESCE(NULLIF(regexp_replace(local_path_prefix, '^.*/', ''), ''), 'Music'),
               tag_editing
        FROM plex_servers WHERE kind = 'own' AND local_path_prefix IS NOT NULL
        """
    )
    for table in (*FILES, "file_scans"):
        op.add_column(table, sa.Column("folder_id", sa.Integer(), nullable=True))
        op.create_foreign_key(
            op.f(f"fk_{table}_folder_id_music_folders"),
            table,
            "music_folders",
            ["folder_id"],
            ["id"],
            ondelete="SET NULL" if table == "file_scans" else "CASCADE",
        )
    for table in FILES:
        op.execute(
            f"UPDATE {table} t SET folder_id = f.id FROM music_folders f"  # noqa: S608
            " WHERE f.server_id = t.server_id"
        )
        op.drop_constraint(f"uq_{table}_server_id", table, type_="unique")
        op.create_unique_constraint(
            f"uq_{table}_server_id",
            table,
            ["server_id", "folder_id", "path"],
            postgresql_nulls_not_distinct=True,
        )


def downgrade() -> None:
    for table in FILES:
        op.drop_constraint(f"uq_{table}_server_id", table, type_="unique")
        op.create_unique_constraint(f"uq_{table}_server_id", table, ["server_id", "path"])
    for table in (*FILES, "file_scans"):
        op.drop_constraint(op.f(f"fk_{table}_folder_id_music_folders"), table, type_="foreignkey")
        op.drop_column(table, "folder_id")
    op.drop_table("music_folders")
