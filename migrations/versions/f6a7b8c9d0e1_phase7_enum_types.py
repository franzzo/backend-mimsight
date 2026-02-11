"""phase7_enum_types — create missing PostgreSQL enum types for notifications & report_exports

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-02-11 14:21:00.000000

The Phase 7 migration (e5f6a7b8c9d0) created columns as VARCHAR but the
SQLAlchemy ORM models declare them as Python enums, which requires
corresponding PostgreSQL native enum types.  This migration creates the
missing types and converts the columns from VARCHAR to the proper enums.

The partial unique indexes on notifications.status must be dropped before the
type conversion (their predicates reference the old VARCHAR type) and
recreated afterwards with enum-aware predicates.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic
revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, None] = "e5f6a7b8c9d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# ── Enum definitions ────────────────────────────────────────────────────────

_NEW_ENUMS = {
    "notificationtype": [
        "NOTICE_DEADLINE_APPROACHING",
        "RENEWAL_WINDOW_APPROACHING",
        "CONTRACT_EXPIRING",
        "DORMANT_SUBSCRIPTION",
        "USAGE_DECLINE",
        "OVERLAP_DETECTED",
        "SCENARIO_COMPLETED",
        "CONTRACT_STATUS_CHANGE",
        "ESCALATION",
    ],
    "alertpriority": ["CRITICAL", "HIGH", "MEDIUM", "LOW"],
    "notificationstatus": ["UNREAD", "READ", "ACKNOWLEDGED", "SNOOZED", "DISMISSED"],
    "digestschedule": ["IMMEDIATE", "DAILY", "WEEKLY", "NONE"],
    "reporttype": [
        "EXECUTIVE_SUMMARY",
        "SUBSCRIPTION_LIST",
        "RENEWAL_CALENDAR",
        "OVERLAP_ANALYSIS",
        "COST_BREAKDOWN",
    ],
    "reportformat": ["CSV", "PDF"],
    "reportstatus": ["PENDING", "PROCESSING", "COMPLETED", "FAILED"],
}


def upgrade() -> None:
    # 1. Create the missing enum types
    for enum_name, values in _NEW_ENUMS.items():
        value_list = ", ".join(f"'{v}'" for v in values)
        op.execute(f"CREATE TYPE {enum_name} AS ENUM ({value_list})")

    # 2. Drop partial unique indexes whose predicates reference status (VARCHAR)
    op.drop_index("uq_notification_dedup_active", table_name="notifications")
    op.drop_index("uq_notification_dedup_null_key", table_name="notifications")

    # 3. Drop server defaults on columns we're about to convert
    op.execute("ALTER TABLE notifications ALTER COLUMN status DROP DEFAULT")
    op.execute("ALTER TABLE notifications ALTER COLUMN channel DROP DEFAULT")
    op.execute("ALTER TABLE notifications ALTER COLUMN digest_schedule DROP DEFAULT")
    op.execute("ALTER TABLE report_exports ALTER COLUMN status DROP DEFAULT")

    # 4. Convert notifications columns from VARCHAR → enum
    for col, enum_name in [
        ("notification_type", "notificationtype"),
        ("priority", "alertpriority"),
        ("status", "notificationstatus"),
        ("channel", "alertchannel"),
        ("digest_schedule", "digestschedule"),
    ]:
        op.execute(
            f"ALTER TABLE notifications "
            f"ALTER COLUMN {col} TYPE {enum_name} USING {col}::{enum_name}"
        )

    # 5. Convert report_exports columns from VARCHAR → enum
    for col, enum_name in [
        ("report_type", "reporttype"),
        ("report_format", "reportformat"),
        ("status", "reportstatus"),
    ]:
        op.execute(
            f"ALTER TABLE report_exports "
            f"ALTER COLUMN {col} TYPE {enum_name} USING {col}::{enum_name}"
        )

    # 6. Restore server defaults as enum-typed literals
    op.execute(
        "ALTER TABLE notifications "
        "ALTER COLUMN status SET DEFAULT 'UNREAD'::notificationstatus"
    )
    op.execute(
        "ALTER TABLE notifications "
        "ALTER COLUMN channel SET DEFAULT 'IN_APP'::alertchannel"
    )
    op.execute(
        "ALTER TABLE notifications "
        "ALTER COLUMN digest_schedule SET DEFAULT 'NONE'::digestschedule"
    )
    op.execute(
        "ALTER TABLE report_exports "
        "ALTER COLUMN status SET DEFAULT 'PENDING'::reportstatus"
    )

    # 7. Recreate partial unique indexes with enum-aware predicates
    op.create_index(
        "uq_notification_dedup_active",
        "notifications",
        ["tenant_id", "notification_type", "entity_id", "dedup_key"],
        unique=True,
        postgresql_where=sa.text(
            "status != 'DISMISSED'::notificationstatus AND dedup_key IS NOT NULL"
        ),
    )
    op.create_index(
        "uq_notification_dedup_null_key",
        "notifications",
        ["tenant_id", "notification_type", "entity_id"],
        unique=True,
        postgresql_where=sa.text(
            "status != 'DISMISSED'::notificationstatus AND dedup_key IS NULL"
        ),
    )


def downgrade() -> None:
    # Drop indexes
    op.drop_index("uq_notification_dedup_active", table_name="notifications")
    op.drop_index("uq_notification_dedup_null_key", table_name="notifications")

    # Drop server defaults
    op.execute("ALTER TABLE notifications ALTER COLUMN status DROP DEFAULT")
    op.execute("ALTER TABLE notifications ALTER COLUMN channel DROP DEFAULT")
    op.execute("ALTER TABLE notifications ALTER COLUMN digest_schedule DROP DEFAULT")
    op.execute("ALTER TABLE report_exports ALTER COLUMN status DROP DEFAULT")

    # Revert report_exports columns back to VARCHAR
    for col in ("report_type", "report_format", "status"):
        op.execute(
            f"ALTER TABLE report_exports "
            f"ALTER COLUMN {col} TYPE VARCHAR(60) USING {col}::text"
        )

    # Revert notifications columns back to VARCHAR
    for col in ("notification_type", "priority", "status", "channel", "digest_schedule"):
        op.execute(
            f"ALTER TABLE notifications "
            f"ALTER COLUMN {col} TYPE VARCHAR(60) USING {col}::text"
        )

    # Restore VARCHAR defaults
    op.execute("ALTER TABLE notifications ALTER COLUMN status SET DEFAULT 'UNREAD'")
    op.execute("ALTER TABLE notifications ALTER COLUMN channel SET DEFAULT 'IN_APP'")
    op.execute("ALTER TABLE notifications ALTER COLUMN digest_schedule SET DEFAULT 'NONE'")
    op.execute("ALTER TABLE report_exports ALTER COLUMN status SET DEFAULT 'PENDING'")

    # Recreate indexes with VARCHAR predicates
    op.create_index(
        "uq_notification_dedup_active",
        "notifications",
        ["tenant_id", "notification_type", "entity_id", "dedup_key"],
        unique=True,
        postgresql_where=sa.text("status != 'DISMISSED' AND dedup_key IS NOT NULL"),
    )
    op.create_index(
        "uq_notification_dedup_null_key",
        "notifications",
        ["tenant_id", "notification_type", "entity_id"],
        unique=True,
        postgresql_where=sa.text("status != 'DISMISSED' AND dedup_key IS NULL"),
    )

    # Drop the enum types we created (alertchannel is NOT ours to drop)
    for enum_name in _NEW_ENUMS:
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
