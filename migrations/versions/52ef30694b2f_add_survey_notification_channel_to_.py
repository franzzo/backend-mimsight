"""add survey_notification_channel to tenant_configuration

Revision ID: 52ef30694b2f
Revises: p37a1b2c3d4e5
Create Date: 2026-03-12 14:42:32.934262
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic
revision: str = '52ef30694b2f'
down_revision: Union[str, None] = 'p37a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "tenant_configurations",
        sa.Column("survey_notification_channel", sa.String(10), server_default="IN_APP", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("tenant_configurations", "survey_notification_channel")
