"""usage_records: add index on usage_type for pricing-model-aware queries

Revision ID: p133a1b2c3d4e5
Revises: p132a1b2c3d4e5
Create Date: 2026-05-29
"""

from alembic import op

revision = "p133a1b2c3d4e5"
down_revision = "p132a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_usage_records_usage_type", "usage_records", ["usage_type"])


def downgrade() -> None:
    op.drop_index("ix_usage_records_usage_type", table_name="usage_records")
