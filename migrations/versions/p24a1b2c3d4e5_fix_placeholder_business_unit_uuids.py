"""Fix placeholder business unit UUIDs that fail Zod v4 z.uuid() validation.

Energy Trading   (aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaab) and
Mining Operations (bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb2) were seeded with
repeating-character placeholder UUIDs. Zod v4's z.uuid() validates RFC 9562
version bits and rejects these, showing "Invalid UUID" in the UI when either
BU is selected in a form field validated with z.uuid().

This migration also merges the two open heads (p23a1b2c3d4e5 and d2e3f4a5b6c7)
back into a single linear chain.

Safe to run multiple times: WHERE clause matches only the specific placeholder
values, so re-running on a DB that already has real UUIDs is a no-op.

No FK cascade needed: confirmed zero references to these two UUIDs in
subscriptions.business_unit_id and scenario_actions.affected_business_unit_id.
"""

from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "p24a1b2c3d4e5"
down_revision: Union[str, tuple, None] = ("p23a1b2c3d4e5", "d2e3f4a5b6c7")
branch_labels = None
depends_on = None

ET_OLD = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaab"
ET_NEW = "d605f0e5-f95b-43a3-b535-c92658828e34"

MO_OLD = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb2"
MO_NEW = "e763e559-b483-4c4f-91b8-679857b627a0"


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE business_units "
            "SET business_unit_id = CAST(:new AS uuid) "
            "WHERE CAST(business_unit_id AS text) = :old"
        ),
        {"new": ET_NEW, "old": ET_OLD},
    )
    conn.execute(
        sa.text(
            "UPDATE business_units "
            "SET business_unit_id = CAST(:new AS uuid) "
            "WHERE CAST(business_unit_id AS text) = :old"
        ),
        {"new": MO_NEW, "old": MO_OLD},
    )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "UPDATE business_units "
            "SET business_unit_id = CAST(:new AS uuid) "
            "WHERE CAST(business_unit_id AS text) = :old"
        ),
        {"new": ET_OLD, "old": ET_NEW},
    )
    conn.execute(
        sa.text(
            "UPDATE business_units "
            "SET business_unit_id = CAST(:new AS uuid) "
            "WHERE CAST(business_unit_id AS text) = :old"
        ),
        {"new": MO_OLD, "old": MO_NEW},
    )
