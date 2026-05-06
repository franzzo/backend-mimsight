"""Add product_embeddedness_ratings junction table (Item 1b).

Platform-scope: one H/M/L rating per product per embeddedness indicator.
Replaces fixed columns on product_embeddedness_profiles (old table stays alive
during Phase 2 transition — NOT dropped or modified here).

Revision ID: p79a1b2c3d4e5
Revises: p78a1b2c3d4e5
"""

import sqlalchemy as sa
from alembic import op

revision = "p79a1b2c3d4e5"
down_revision = "p78a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "product_embeddedness_ratings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("indicator_code", sa.String(100), nullable=False),
        sa.Column("rating_code", sa.String(20), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["vendor_products.product_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["indicator_code"],
            ["taxonomy_embeddedness_indicators.code"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rating_code"],
            ["taxonomy_rating_levels.code"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["user_accounts.user_id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["user_accounts.user_id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("product_id", "indicator_code", name="uq_product_embeddedness_rating"),
    )
    op.create_index(
        "ix_product_embeddedness_ratings_product_id",
        "product_embeddedness_ratings",
        ["product_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_product_embeddedness_ratings_product_id", "product_embeddedness_ratings")
    op.drop_table("product_embeddedness_ratings")
