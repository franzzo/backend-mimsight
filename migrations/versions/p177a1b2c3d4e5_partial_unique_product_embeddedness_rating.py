"""Replace product_embeddedness_ratings unique constraint with a partial index.

The original constraint (migration p79a1b2c3d4e5) is UNIQUE(product_id, indicator_code)
with no WHERE clause, so it counts soft-deleted rows. Once a rating is set and then
cleared (soft-deleted), any later attempt to set a new rating for that same
(product_id, indicator_code) pair fails with a UniqueViolation on INSERT, because the
old soft-deleted row still occupies the key. Scoping the uniqueness to active rows
(deleted_at IS NULL) fixes this — a cleared rating no longer blocks a future one.

Schema-only change. Does not touch existing row data.

Revision ID: p177a1b2c3d4e5
Revises: p176a1b2c3d4e5
Create Date: 2026-07-16
"""

import sqlalchemy as sa
from alembic import op

revision = "p177a1b2c3d4e5"
down_revision = "p176a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_product_embeddedness_rating",
        "product_embeddedness_ratings",
        type_="unique",
    )
    op.create_index(
        "uq_product_embeddedness_rating",
        "product_embeddedness_ratings",
        ["product_id", "indicator_code"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_product_embeddedness_rating",
        table_name="product_embeddedness_ratings",
    )
    op.create_unique_constraint(
        "uq_product_embeddedness_rating",
        "product_embeddedness_ratings",
        ["product_id", "indicator_code"],
    )
