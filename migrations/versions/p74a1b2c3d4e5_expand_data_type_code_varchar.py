"""Expand taxonomy_data_types.code from VARCHAR(50) to VARCHAR(100).

Aligns the DB column with every other taxonomy dimension's code column (all VARCHAR(100))
and matches the frontend Zod form validation which uniformly enforces max 100 chars.
No existing rows are affected — all current codes are well under 50 chars.

Revision ID: p74a1b2c3d4e5
Revises: p73a1b2c3d4e5
Create Date: 2026-04-27
"""
from alembic import op
import sqlalchemy as sa

revision = "p74a1b2c3d4e5"
down_revision = "p73a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "taxonomy_data_types",
        "code",
        type_=sa.String(100),
        existing_type=sa.String(50),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "taxonomy_data_types",
        "code",
        type_=sa.String(50),
        existing_type=sa.String(100),
        existing_nullable=False,
    )
