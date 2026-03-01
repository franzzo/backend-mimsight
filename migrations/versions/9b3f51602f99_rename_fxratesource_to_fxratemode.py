"""rename_fxratesource_to_fxratemode

Revision ID: 9b3f51602f99
Revises: p09a1b2c3d4e5
Create Date: 2026-02-28 15:04:33.721409
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic
revision: str = '9b3f51602f99'
down_revision: Union[str, None] = 'p09a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TYPE fxratesource RENAME TO fxratemode")


def downgrade() -> None:
    op.execute("ALTER TYPE fxratemode RENAME TO fxratesource")
