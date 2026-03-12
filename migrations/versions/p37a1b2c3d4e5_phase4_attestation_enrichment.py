"""Phase 4: Attestation data model enrichment.

Adds two new optional columns to attestation_responses:
- alternative_product_ids: ARRAY(UUID as VARCHAR(36)) — user-reported substitutable products
- would_notice_if_removed: Boolean — binary criticality signal

Both columns are nullable for full backward compatibility with existing responses.
No RLS changes needed — attestation_responses already has RLS from p12a1b2c3d4e5.

Revision ID: p37a1b2c3d4e5
Revises: p36a1b2c3d4e5
Create Date: 2026-03-12
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "p37a1b2c3d4e5"
down_revision: str | tuple | None = "p36a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.add_column(
        "attestation_responses",
        sa.Column(
            "alternative_product_ids",
            postgresql.ARRAY(sa.String(36)),
            nullable=True,
        ),
    )
    op.add_column(
        "attestation_responses",
        sa.Column(
            "would_notice_if_removed",
            sa.Boolean(),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("attestation_responses", "would_notice_if_removed")
    op.drop_column("attestation_responses", "alternative_product_ids")
