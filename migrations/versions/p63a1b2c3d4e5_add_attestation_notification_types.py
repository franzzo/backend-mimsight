"""add_attestation_notification_types

Adds 5 missing values to the PostgreSQL notificationtype enum that were added
to the Python NotificationType enum (enums.py) as part of attestation gap fixes
but never propagated to the database.

Without this migration every attestation campaign activation, campaign-to-usage
sync, and daily pre-dormancy worker run crashes with:
    asyncpg.exceptions.InvalidTextRepresentationError:
        invalid input value for enum notificationtype: "<VALUE>"

Revision ID: p63a1b2c3d4e5
Revises: p62a1b2c3d4e5
Create Date: 2026-04-21
"""

from alembic import op

revision: str = "p63a1b2c3d4e5"
down_revision: str = "p62a1b2c3d4e5"
branch_labels = None
depends_on = None

_NEW_VALUES = [
    "ATTESTATION_SURVEY",
    "ATTESTATION_UNDER_UTILISATION",
    "ATTESTATION_CANCEL_SIGNAL",
    "ATTESTATION_LOW_RESPONSE_RATE",
    "PRE_DORMANCY_WARNING",
]


def upgrade() -> None:
    # ALTER TYPE ADD VALUE cannot run inside a transaction block.
    op.execute("COMMIT")
    for value in _NEW_VALUES:
        op.execute(f"ALTER TYPE notificationtype ADD VALUE IF NOT EXISTS '{value}'")


def downgrade() -> None:
    # PostgreSQL does not support removing enum values — intentional no-op.
    pass
