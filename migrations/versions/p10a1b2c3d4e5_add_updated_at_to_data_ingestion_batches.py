"""Add updated_at to data_ingestion_batches

Fix 9: DataIngestionBatch was missing an updated_at column, preventing
status-transition timestamps from being tracked correctly.

Revision ID: p2f9a1b2c3d4e5
Revises: p22a1b2c3d4e5
Create Date: 2026-02-26
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "p2f9a1b2c3d4e5"
down_revision: Union[str, None] = "p22a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "data_ingestion_batches",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_column("data_ingestion_batches", "updated_at")
