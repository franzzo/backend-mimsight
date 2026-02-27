"""add USER_ASSIGNMENTS to templatetype enum

Revision ID: p05a1b2c3d4e5
Revises: e1a2b3c4d5f6
Create Date: 2026-02-26 16:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic
revision: str = 'p05a1b2c3d4e5'
down_revision: Union[str, None] = 'e1a2b3c4d5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # PostgreSQL requires ALTER TYPE ADD VALUE outside a transaction
    op.execute(sa.text("COMMIT"))
    op.execute(sa.text(
        "ALTER TYPE templatetype ADD VALUE IF NOT EXISTS 'USER_ASSIGNMENTS'"
    ))


def downgrade() -> None:
    # PostgreSQL does not support removing enum values.
    # To downgrade: recreate the enum without this value (complex).
    # Dropping USER_ASSIGNMENTS from templatetype requires:
    #   1. Create new enum without the value
    #   2. ALTER TABLE to use new enum
    #   3. Drop old enum
    #   4. Rename new enum
    # This is intentionally left as a no-op — document this limitation.
    pass
