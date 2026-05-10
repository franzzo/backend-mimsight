"""Retire ANALYTICS_TOOLS from taxonomy_data_types via soft delete.

ANALYTICS_TOOLS describes what a product IS (an AI analytics tool) — it is a
product-form classifier, not a data-content type. Its correct home is
taxonomy_product_categories as AI_ANALYTICS which already exists.

Soft-delete (deleted_at) per backend/CLAUDE.md: "Set deleted_at — never hard delete".
This makes the code invisible to all queries (all repo functions filter
deleted_at IS NULL) including include_inactive=True admin queries.

Prerequisite: 3 test-data product_datatype_coverages rows reference ANALYTICS_TOOLS.
These are soft-deleted first (deleted_at) as a prerequisite for the taxonomy
soft delete. They will be re-entered correctly when real production product
coverage data is loaded.

Pre-flight confirmed:
  - 3 product_datatype_coverages rows reference ANALYTICS_TOOLS (all test data)
  - AI_ANALYTICS already exists correctly in taxonomy_product_categories
  - ON DELETE RESTRICT FK not triggered — soft delete is an UPDATE, not DELETE

Revision ID: p93a1b2c3d4e5
Revises: p92a1b2c3d4e5
"""

from alembic import op

revision = "p93a1b2c3d4e5"
down_revision = "p92a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Step 1 — soft-delete test-data coverage rows referencing ANALYTICS_TOOLS
    # per CLAUDE.md soft-delete rule (deleted_at, never hard delete).
    op.execute(
        """
        UPDATE product_datatype_coverages pdc
           SET deleted_at = NOW(),
               updated_at = NOW()
          FROM taxonomy_data_types dt
         WHERE pdc.data_type_id = dt.data_type_id
           AND dt.code = 'ANALYTICS_TOOLS'
           AND pdc.deleted_at IS NULL
        """
    )

    # Step 2 — soft-delete ANALYTICS_TOOLS from taxonomy_data_types.
    op.execute(
        """
        UPDATE taxonomy_data_types
           SET is_active  = false,
               deleted_at = NOW(),
               updated_at = NOW()
         WHERE code = 'ANALYTICS_TOOLS'
           AND deleted_at IS NULL
        """
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE taxonomy_data_types
           SET is_active  = true,
               deleted_at = NULL,
               updated_at = NOW()
         WHERE code = 'ANALYTICS_TOOLS'
        """
    )
    # Coverage rows are not restored on downgrade — they were test data.
