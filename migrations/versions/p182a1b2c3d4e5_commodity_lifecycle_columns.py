"""Add is_active + created_at/updated_at lifecycle columns to commodity_categories and commodities.

Root cause
──────────
commodity_categories and commodities are governed identically to every other
taxonomy dimension (Alembic-only seeding per the Tier-1 rule, PLATFORM_ADMIN-gated
writes, FK-referenced from product_commodity_coverages) but were created in the
initial schema migration before the taxonomy governance pattern (is_active +
deactivation guard) existed, and were never retrofitted.

Practical impact of the gap: there is no DELETE endpoint for either table, and
FK RESTRICT blocks a raw DB delete once a row is referenced — so a wrong or
duplicate commodity/category has never had any way to be retired. This already
surfaced once in p164a1b2c3d4e5 (duplicate 'RGGI Allowance' commodity), which
required a bespoke data-fix migration because no deactivate mechanism existed.

This migration adds is_active + created_at/updated_at only — mirroring the
live, actually-used part of the taxonomy_* column shape. display_order and
deleted_at are deliberately omitted: display_order isn't needed since these
lists are sorted by name, and deleted_at is never actually written to by
taxonomy_service.py for any existing taxonomy dimension (is_active is the only
lifecycle flag genuinely used in practice) — adding it here would just be
replicating another dead column.

Revision ID: p182a1b2c3d4e5
Revises: p181a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p182a1b2c3d4e5"
down_revision = "p181a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "commodity_categories",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.add_column(
        "commodity_categories",
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.add_column(
        "commodity_categories",
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )

    op.add_column(
        "commodities",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.add_column(
        "commodities",
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.add_column(
        "commodities",
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")),
    )


def downgrade() -> None:
    op.drop_column("commodities", "updated_at")
    op.drop_column("commodities", "created_at")
    op.drop_column("commodities", "is_active")

    op.drop_column("commodity_categories", "updated_at")
    op.drop_column("commodity_categories", "created_at")
    op.drop_column("commodity_categories", "is_active")
