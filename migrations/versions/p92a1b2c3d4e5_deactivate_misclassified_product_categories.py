"""Deactivate 4 misclassified codes from taxonomy_product_categories.

COST_CURVES, FORWARD_CURVES, SATELLITE_DERIVED_METRICS, TRANSACTION_DATA
describe what DATA a product delivers — they belong only in taxonomy_data_types.
A product cannot BE a "Cost Curves"; it can only CONTAIN cost curves data.
These 4 are pure data-content descriptors incorrectly placed in the product-form
dimension. taxonomy_data_types retains all 4 codes unchanged.

Pre-flight confirmed:
  - 0 active vendor_products rows reference any of these 4 codes
  - No backend domain logic hardcodes these codes
  - taxonomy_data_types retains all 4 codes for overlap scoring use

Revision ID: p92a1b2c3d4e5
Revises: p91a1b2c3d4e5
"""

from alembic import op

revision = "p92a1b2c3d4e5"
down_revision = "p91a1b2c3d4e5"
branch_labels = None
depends_on = None

_CODES = ["COST_CURVES", "FORWARD_CURVES", "SATELLITE_DERIVED_METRICS", "TRANSACTION_DATA"]


def upgrade() -> None:
    codes = ", ".join(f"'{c}'" for c in _CODES)
    op.execute(
        f"""
        UPDATE taxonomy_product_categories
           SET is_active = false, updated_at = NOW()
         WHERE code IN ({codes}) AND deleted_at IS NULL
        """
    )


def downgrade() -> None:
    codes = ", ".join(f"'{c}'" for c in _CODES)
    op.execute(
        f"""
        UPDATE taxonomy_product_categories
           SET is_active = true, updated_at = NOW()
         WHERE code IN ({codes}) AND deleted_at IS NULL
        """
    )
