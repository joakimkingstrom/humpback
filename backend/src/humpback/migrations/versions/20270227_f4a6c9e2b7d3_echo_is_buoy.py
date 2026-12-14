"""Echoes are buoys now, and the network container is the echo (renamed 14 Dec 2026): the
column `open_servers.echo_group` is `buoy_group`, servers reached through a buoy are written
`buoy://…` (at buoy.humpback.network where it was echo.humpback.network), the open
network's switch is kept as "buoy", and jobs waiting in the worker's
"network" queue move to "echo". (The keys' purposes, `humpback-echo:` and
`humpback-echo-box:`, stay as they are.)

Revision ID: f4a6c9e2b7d3
Revises: e3f5b8d1a2c6
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "f4a6c9e2b7d3"
down_revision = "e3f5b8d1a2c6"
branch_labels = None
depends_on = None


def _rename(old: str, new: str, old_queue: str, new_queue: str) -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "UPDATE open_servers "
            "SET address = CAST(:new AS text) || substr(address, CAST(:cut AS int)) "
            "WHERE address LIKE CAST(:old AS text) || '%'"
        ),
        {"new": f"{new}://", "old": f"{old}://", "cut": len(old) + 4},
    )
    # (...and the buoy's own host, where it's the default one.)
    bind.execute(
        sa.text(
            "UPDATE open_servers SET address = replace(address, CAST(:old AS text), "
            "CAST(:new AS text)) WHERE address LIKE CAST(:new_scheme AS text) || '%'"
        ),
        {
            "old": f"://{old}.humpback.network/",
            "new": f"://{new}.humpback.network/",
            "new_scheme": f"{new}://",
        },
    )
    bind.execute(
        sa.text(
            "UPDATE instance_settings SET value = (value - CAST(:old AS text)) || "
            "jsonb_build_object(CAST(:new AS text), value -> CAST(:old AS text)) "
            "WHERE key = 'open_network' AND jsonb_exists(value, CAST(:old AS text))"
        ),
        {"old": old, "new": new},
    )
    # (procrastinate's tables come after these migrations on a new database.)
    if bind.scalar(sa.text("SELECT to_regclass('procrastinate_jobs')")) is not None:
        bind.execute(
            sa.text(
                "UPDATE procrastinate_jobs SET queue_name = :new "
                "WHERE queue_name = :old AND status = 'todo'"
            ),
            {"new": new_queue, "old": old_queue},
        )


def upgrade() -> None:
    op.alter_column("open_servers", "echo_group", new_column_name="buoy_group")
    _rename("echo", "buoy", "network", "echo")


def downgrade() -> None:
    op.alter_column("open_servers", "buoy_group", new_column_name="echo_group")
    _rename("buoy", "echo", "echo", "network")
