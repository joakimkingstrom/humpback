"""artist days again

Artists' days from Wikidata are looked up again: they were taken from every item with an
artist's MusicBrainz ID, and an ID is now and then on a second item by mistake (Franz
Ferdinand, the band, "died" in 1805). Now only one item an ID counts. Those found on Wikidata
go, and are fetched again by the worker's next run of Today in music.

Revision ID: b8d2f4a6c913
Revises: d1f6b3c8e479
Create Date: 2026-12-07 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b8d2f4a6c913"
down_revision: str | None = "d1f6b3c8e479"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "DELETE FROM artist_days WHERE mbid IN "
        "(SELECT mbid FROM artist_day_checks WHERE source = 'wikidata')"
    )
    op.execute("DELETE FROM artist_day_checks WHERE source = 'wikidata'")


def downgrade() -> None:
    pass  # (fetched again either way)
