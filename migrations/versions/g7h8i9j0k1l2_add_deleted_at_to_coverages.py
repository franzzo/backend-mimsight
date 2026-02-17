"""add deleted_at to coverage tables

Revision ID: g7h8i9j0k1l2
Revises: f6a7b8c9d0e1
Create Date: 2026-02-12 22:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic
revision: str = 'g7h8i9j0k1l2'
down_revision: Union[str, None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add deleted_at column to product_commodity_coverages
    op.add_column('product_commodity_coverages',
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True)
    )

    # Add deleted_at column to product_geography_coverages
    op.add_column('product_geography_coverages',
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True)
    )

    # Add deleted_at column to product_datatype_coverages
    op.add_column('product_datatype_coverages',
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column('product_datatype_coverages', 'deleted_at')
    op.drop_column('product_geography_coverages', 'deleted_at')
    op.drop_column('product_commodity_coverages', 'deleted_at')
