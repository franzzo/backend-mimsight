"""add composite index to usage_metrics

Revision ID: 01302064d6f2
Revises: 8b4addfce097
Create Date: 2026-02-15 18:03:14.656125
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic
revision: str = '01302064d6f2'
down_revision: Union[str, None] = '8b4addfce097'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add composite index for optimal query performance on usage_metrics
    op.create_index(
        'ix_usage_metrics_composite',
        'usage_metrics',
        ['tenant_id', 'subscription_id', 'period_type', 'period_date']
    )


def downgrade() -> None:
    # Remove composite index
    op.drop_index('ix_usage_metrics_composite', 'usage_metrics')
