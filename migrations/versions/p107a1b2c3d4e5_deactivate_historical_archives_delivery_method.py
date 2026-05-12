"""Soft-deactivate HISTORICAL_ARCHIVES in taxonomy_delivery_methods.

Structural Error 2 from prompt-enhance-fix-taxonomy:
- HISTORICAL_ARCHIVES is a data content type (what the product delivers),
  not a delivery channel (how it is consumed).
- It was wrongly placed in taxonomy_delivery_methods in migration p51.
- Zero products reference it (confirmed via DB query: 0 rows in
  product_delivery_methods WHERE delivery_method_code = 'HISTORICAL_ARCHIVES').
- The equivalent concept exists correctly in taxonomy_data_types as
  HISTORICAL_DATA (label: "Historical Archives") — confirmed present and active.
- No data migration needed; this is a pure soft-deactivation.

Revision ID: p107a1b2c3d4e5
Revises: p106a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p107a1b2c3d4e5"
down_revision = "p106a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Soft-deactivate HISTORICAL_ARCHIVES in taxonomy_delivery_methods.
    # Zero product_delivery_methods rows reference this code (verified before writing).
    # Equivalent concept exists in taxonomy_data_types as HISTORICAL_DATA.
    op.execute(
        sa.text("""
            UPDATE taxonomy_delivery_methods
            SET is_active = false,
                updated_at = NOW()
            WHERE code = 'HISTORICAL_ARCHIVES'
        """)
    )


def downgrade() -> None:
    op.execute(
        sa.text("""
            UPDATE taxonomy_delivery_methods
            SET is_active = true,
                updated_at = NOW()
            WHERE code = 'HISTORICAL_ARCHIVES'
        """)
    )
