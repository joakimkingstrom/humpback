"""share token hash

A share link's token is kept as its SHA-256 (to find the link by) and encrypted (to show its
maker the link again), not as it is. Existing links are converted in place and keep working.

Revision ID: b6e2d9a4c731
Revises: e7b3c5a9d014
Create Date: 2026-12-03 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from plekstender.config import get_settings
from plekstender.security.crypto import token_cipher

revision: str = "b6e2d9a4c731"
down_revision: str | None = "e7b3c5a9d014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PURPOSE = "share-link"


def upgrade() -> None:
    op.add_column("share_links", sa.Column("token_hash", sa.String(64), nullable=True))
    op.add_column("share_links", sa.Column("token_enc", sa.Text(), nullable=True))
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, token FROM share_links")).all()
    if rows:
        cipher = token_cipher(get_settings())
        bind.execute(
            sa.text("UPDATE share_links SET token_enc = :enc WHERE id = :id"),
            [{"id": i, "enc": cipher.encrypt(t, purpose=PURPOSE)} for i, t in rows],
        )
    op.execute(
        "UPDATE share_links SET token_hash = encode(sha256(convert_to(token, 'UTF8')), 'hex')"
    )
    op.alter_column("share_links", "token_hash", nullable=False)
    op.alter_column("share_links", "token_enc", nullable=False)
    op.drop_constraint("uq_share_links_token", "share_links", type_="unique")
    op.drop_column("share_links", "token")
    op.create_unique_constraint("uq_share_links_token_hash", "share_links", ["token_hash"])


def downgrade() -> None:
    op.add_column("share_links", sa.Column("token", sa.String(64), nullable=True))
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, token_enc FROM share_links")).all()
    if rows:
        cipher = token_cipher(get_settings())
        bind.execute(
            sa.text("UPDATE share_links SET token = :token WHERE id = :id"),
            [{"id": i, "token": cipher.decrypt(e, purpose=PURPOSE)} for i, e in rows],
        )
    op.alter_column("share_links", "token", nullable=False)
    op.drop_constraint("uq_share_links_token_hash", "share_links", type_="unique")
    op.drop_column("share_links", "token_enc")
    op.drop_column("share_links", "token_hash")
    op.create_unique_constraint("uq_share_links_token", "share_links", ["token"])
