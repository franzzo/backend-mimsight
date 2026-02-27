"""add_async_job_fields_to_data_ingestion_batches

Adds 5 columns to data_ingestion_batches to support Phase 4 async background jobs:

  job_id            UUID      — arq job ID for tracking
  job_queued_at     TIMESTAMPTZ — when the background job was enqueued
  job_error         TEXT      — sanitised error message (never raw stack trace)
  job_progress_row  INTEGER   — last committed row index (for retry idempotency)
  schema_version    VARCHAR(50) — Alembic head revision at upload time (schema drift detection)

Note: updated_at was added in the Phase 2 Fix 9 migration (p2f9a1b2c3d4e5).
This migration adds ONLY the 5 fields above.

Revision ID: d98f7271d0cc
Revises: p2f9a1b2c3d4e5
Create Date: 2026-02-26 14:14:41.720066
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic
revision: str = 'd98f7271d0cc'
down_revision: Union[str, None] = 'p2f9a1b2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'data_ingestion_batches',
        sa.Column('job_id', sa.Uuid(), nullable=True),
    )
    op.add_column(
        'data_ingestion_batches',
        sa.Column('job_queued_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        'data_ingestion_batches',
        sa.Column('job_error', sa.Text(), nullable=True),
    )
    op.add_column(
        'data_ingestion_batches',
        sa.Column('job_progress_row', sa.Integer(), nullable=True),
    )
    op.add_column(
        'data_ingestion_batches',
        sa.Column('schema_version', sa.String(length=50), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('data_ingestion_batches', 'schema_version')
    op.drop_column('data_ingestion_batches', 'job_progress_row')
    op.drop_column('data_ingestion_batches', 'job_error')
    op.drop_column('data_ingestion_batches', 'job_queued_at')
    op.drop_column('data_ingestion_batches', 'job_id')
