"""Add deleted_at partial index on attestation_campaign_recipients.

Performance gap identified in alignment review: attestation_campaign_recipients
was the only one of the three attestation tables without a partial index on
deleted_at. Recipient scans (resolve pending recipients, remind non-respondents)
filter on deleted_at IS NULL and benefit from this index.

Revision ID: p140a1b2c3d4e5
Revises: p139a1b2c3d4e5
Create Date: 2026-06-03
"""

from __future__ import annotations

from alembic import op

revision: str = "p140a1b2c3d4e5"
down_revision: str | tuple | None = "p139a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.create_index(
        "ix_attestation_campaign_recipients_deleted_at",
        "attestation_campaign_recipients",
        ["deleted_at"],
        postgresql_where="deleted_at IS NULL",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_attestation_campaign_recipients_deleted_at",
        table_name="attestation_campaign_recipients",
    )
