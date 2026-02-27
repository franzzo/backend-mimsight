"""add_skipped_rows_to_data_ingestion_batches

Adds skipped_rows column to data_ingestion_batches so that background
load jobs (run_ingestion_load) can persist the count of rows skipped
due to deduplication or missing subscription matches. This makes the
count queryable via GET /batches/{id}/status for async load polling.

Revision ID: e1a2b3c4d5f6
Revises: d98f7271d0cc
Create Date: 2026-02-26 15:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic
revision: str = 'e1a2b3c4d5f6'
down_revision: Union[str, None] = 'd98f7271d0cc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'data_ingestion_batches',
        sa.Column(
            'skipped_rows',
            sa.Integer(),
            nullable=False,
            server_default='0',
        ),
    )


def downgrade() -> None:
    op.drop_column('data_ingestion_batches', 'skipped_rows')
