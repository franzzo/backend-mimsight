"""Drop legacy vendor_products.embeddedness_indicators array column.

This column pre-dates the product_embeddedness_profiles table and
tenant_subscription_embeddedness table introduced in migration p66.
All portfolio_insights code reads from those tables exclusively (§20).
The column is never written or read by any live service layer.

Revision ID: p71a1b2c3d4e5
Revises: p70a1b2c3d4e5
Create Date: 2026-04-24
"""

from alembic import op

revision = "p71a1b2c3d4e5"
down_revision = "p70a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("vendor_products", "embeddedness_indicators")


def downgrade() -> None:
    import sqlalchemy as sa
    op.add_column(
        "vendor_products",
        sa.Column(
            "embeddedness_indicators",
            sa.ARRAY(sa.String(50)),
            nullable=True,
        ),
    )
