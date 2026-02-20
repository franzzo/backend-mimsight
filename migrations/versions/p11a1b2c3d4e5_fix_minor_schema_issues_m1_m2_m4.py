"""Fix minor schema issues: M1 exclusion_reason_type, M2 is_critical rename, M4 updated_at

Changes:
  - M1: overlap_analyses — add exclusion_reason_type enum column alongside existing
        exclusion_reason text column. Backfills from existing string data.
  - M2: attestation_responses — rename is_critical column to criticality_assessment.
        Repairs the silent bug where the frontend expected criticality_assessment
        but the backend was sending is_critical (always undefined on the frontend).
  - M4: scenario_actions — add updated_at TIMESTAMPTZ column for action-level
        audit trails on implementation tracking changes.

Revision ID: p11a1b2c3d4e5
Revises: p10a1b2c3d4e5
Create Date: 2026-02-20
"""

from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'p11a1b2c3d4e5'
down_revision: Union[str, tuple, None] = 'p10a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── M1: Add exclusion_reason_type to overlap_analyses ────────────────────
    # The OverlapExclusionReason enum already exists in the DB from earlier migrations.
    # We add a new nullable column alongside the existing exclusion_reason text column.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'overlapexclusionreason') THEN
                CREATE TYPE overlapexclusionreason AS ENUM (
                    'REGULATORY_COMPLIANCE',
                    'BUSINESS_CONTINUITY',
                    'DIFFERENT_USER_GROUPS',
                    'CONTRACTUAL_OBLIGATION',
                    'OTHER'
                );
            END IF;
        END
        $$;
    """)

    op.add_column(
        'overlap_analyses',
        sa.Column(
            'exclusion_reason_type',
            sa.Enum(
                'REGULATORY_COMPLIANCE',
                'BUSINESS_CONTINUITY',
                'DIFFERENT_USER_GROUPS',
                'CONTRACTUAL_OBLIGATION',
                'OTHER',
                name='overlapexclusionreason',
                create_type=False,
            ),
            nullable=True,
        ),
    )

    # Backfill exclusion_reason_type from existing exclusion_reason text data.
    # The service previously stored "[ENUM_VALUE] justification text", so we
    # extract the enum value from the bracketed prefix.
    op.execute("""
        UPDATE overlap_analyses
        SET exclusion_reason_type = CASE
            WHEN exclusion_reason LIKE '[REGULATORY_COMPLIANCE]%' THEN 'REGULATORY_COMPLIANCE'::overlapexclusionreason
            WHEN exclusion_reason LIKE '[BUSINESS_CONTINUITY]%'   THEN 'BUSINESS_CONTINUITY'::overlapexclusionreason
            WHEN exclusion_reason LIKE '[DIFFERENT_USER_GROUPS]%' THEN 'DIFFERENT_USER_GROUPS'::overlapexclusionreason
            WHEN exclusion_reason LIKE '[CONTRACTUAL_OBLIGATION]%' THEN 'CONTRACTUAL_OBLIGATION'::overlapexclusionreason
            WHEN exclusion_reason LIKE '[OTHER]%'                  THEN 'OTHER'::overlapexclusionreason
            ELSE NULL
        END
        WHERE is_excluded = TRUE AND exclusion_reason IS NOT NULL
    """)

    # ── M2: Rename is_critical → criticality_assessment in attestation_responses ──
    # This fixes the silent bug: the frontend type expects criticality_assessment
    # but the DB column was named is_critical, so the field was always undefined
    # after JSON deserialization on the frontend.
    op.alter_column(
        'attestation_responses',
        'is_critical',
        new_column_name='criticality_assessment',
    )

    # ── M4: Add updated_at to scenario_actions ───────────────────────────────
    # ScenarioAction gained mutable Phase 9A fields (action_status, actual_savings,
    # etc.) but never had updated_at, making it impossible to audit when an
    # action's status last changed.
    op.add_column(
        'scenario_actions',
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text('now()'),
        ),
    )


def downgrade() -> None:
    # ── M4: Remove updated_at from scenario_actions ──────────────────────────
    op.drop_column('scenario_actions', 'updated_at')

    # ── M2: Rename criticality_assessment → is_critical ──────────────────────
    op.alter_column(
        'attestation_responses',
        'criticality_assessment',
        new_column_name='is_critical',
    )

    # ── M1: Remove exclusion_reason_type from overlap_analyses ───────────────
    op.drop_column('overlap_analyses', 'exclusion_reason_type')
