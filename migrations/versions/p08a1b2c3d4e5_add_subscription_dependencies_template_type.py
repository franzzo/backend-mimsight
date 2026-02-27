"""add SUBSCRIPTION_DEPENDENCIES to templatetype enum

Revision ID: p08a1b2c3d4e5
Revises: p07a1b2c3d4e5
Create Date: 2026-02-26 20:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic
revision: str = 'p08a1b2c3d4e5'
down_revision: Union[str, None] = 'p07a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # PostgreSQL requires ALTER TYPE ADD VALUE outside a transaction
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text(
        "ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'SUBSCRIPTION_DEPENDENCIES'"
    ))


def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    pass
