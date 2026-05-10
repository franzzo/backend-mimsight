"""Deactivate ANALYTICS_TOOLS from taxonomy_data_types.

ANALYTICS_TOOLS describes what a product IS (an AI analytics tool) — it is a
product-form classifier, not a data-content type. Its twin AI_ANALYTICS already
exists correctly in taxonomy_product_categories.

Prerequisite: 3 test-data product_datatype_coverages rows reference ANALYTICS_TOOLS.
These are platform-catalogue test data (confirmed, not production) and are soft-deleted
here as a prerequisite for the taxonomy deactivation. They will be re-entered correctly
against the right data type codes when real production product coverage data is loaded.

Pre-flight confirmed:
  - 3 product_datatype_coverages rows reference ANALYTICS_TOOLS (all test data)
  - AI_ANALYTICS already exists in taxonomy_product_categories as the correct home
  - No production vendor/product data exists

Revision ID: p93a1b2c3d4e5
Revises: p92a1b2c3d4e5
"""

from alembic import op

revision = "p93a1b2c3d4e5"
down_revision = "p92a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Step 1 — soft-delete test-data coverage rows that reference ANALYTICS_TOOLS.
    # Required before deactivation; these 3 rows are confirmed test data.
    op.execute(
        """
        UPDATE product_datatype_coverages pdc
           SET deleted_at = NOW(), updated_at = NOW()
          FROM taxonomy_data_types dt
         WHERE pdc.data_type_id = dt.data_type_id
           AND dt.code = 'ANALYTICS_TOOLS'
           AND pdc.deleted_at IS NULL
        """
    )

    # Step 2 — deactivate ANALYTICS_TOOLS from taxonomy_data_types.
    op.execute(
        """
        UPDATE taxonomy_data_types
           SET is_active = false, updated_at = NOW()
         WHERE code = 'ANALYTICS_TOOLS' AND deleted_at IS NULL
        """
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE taxonomy_data_types
           SET is_active = true, updated_at = NOW()
         WHERE code = 'ANALYTICS_TOOLS' AND deleted_at IS NULL
        """
    )
    # Coverage rows are not restored on downgrade — they were test data.
