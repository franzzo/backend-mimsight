"""Add vendor_id column to subscriptions table.

vendor_id is denormalized from vendor_products.vendor_id so that the
subscriptions table is a self-contained fact table and vendor_id is
queryable without a JOIN.  Backfill runs in the same transaction.

Revision ID: p73a1b2c3d4e5
Revises: p72a1b2c3d4e5
Create Date: 2026-04-26
"""
from alembic import op
import sqlalchemy as sa

revision = "p73a1b2c3d4e5"
down_revision = "p72a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add nullable first so the backfill can run before we enforce NOT NULL.
    op.add_column(
        "subscriptions",
        sa.Column("vendor_id", sa.Uuid(), nullable=True),
    )

    # Backfill: derive vendor_id from the product already on each subscription row.
    op.execute("""
        UPDATE subscriptions
        SET vendor_id = vendor_products.vendor_id
        FROM vendor_products
        WHERE subscriptions.product_id = vendor_products.product_id
    """)

    # Enforce NOT NULL now that every row has a value.
    op.alter_column("subscriptions", "vendor_id", nullable=False)

    # FK constraint and index.
    op.create_foreign_key(
        "fk_subscriptions_vendor_id",
        "subscriptions",
        "vendors",
        ["vendor_id"],
        ["vendor_id"],
    )
    op.create_index(
        "ix_subscriptions_vendor_id",
        "subscriptions",
        ["vendor_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_subscriptions_vendor_id", table_name="subscriptions")
    op.drop_constraint("fk_subscriptions_vendor_id", "subscriptions", type_="foreignkey")
    op.drop_column("subscriptions", "vendor_id")
