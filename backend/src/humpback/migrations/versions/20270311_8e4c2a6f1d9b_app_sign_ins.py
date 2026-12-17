"""`app_sign_ins`: sign-ins for the desktop app made in a browser, each good once for a
couple of minutes (humpback.auth.app_sign_in).

Revision ID: 8e4c2a6f1d9b
Revises: 5b1e8d3f7a2c
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "8e4c2a6f1d9b"
down_revision = "5b1e8d3f7a2c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_sign_ins",
        sa.Column("code_hash", sa.String(64), primary_key=True),
        sa.Column("challenge", sa.String(64), nullable=False),
        sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_app_sign_ins_expires_at", "app_sign_ins", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_app_sign_ins_expires_at", table_name="app_sign_ins")
    op.drop_table("app_sign_ins")
