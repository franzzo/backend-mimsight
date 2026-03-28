"""Add MISSION_CRITICAL and IMPORTANT to taxonomy_criticalities.

These two criticality levels are used in the PRODUCT_CATALOG CSV but were
missing from the taxonomy seed data, causing validation failures on ingestion.

Taxonomy is Tier 1 reference data — this is the correct place to add them.

Revision ID: p45a1b2c3d4e5
Revises: p44a1b2c3d4e5
Create Date: 2026-03-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p45a1b2c3d4e5"
down_revision: str | tuple | None = "p44a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO taxonomy_criticalities
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'MISSION_CRITICAL',
                'Mission Critical',
                'Essential to core business operations — loss would cause immediate and severe operational impact.',
                0, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'IMPORTANT',
                'Important',
                'Significant business value — loss would degrade capability but not halt operations.',
                3, true, now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text(
        "DELETE FROM taxonomy_criticalities WHERE code IN ('MISSION_CRITICAL', 'IMPORTANT')"
    ))
