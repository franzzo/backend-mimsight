"""Fix minor schema issues: M1 exclusion_reason_type, M2 is_critical rename, M4 updated_at

Changes:
  - M1: overlap_analyses — add exclusion_reason_type enum column alongside existing
        exclusion_reason text column. Backfills from existing string data.
  - M2: attestation_responses — three sub-fixes:
        (a) rename is_critical column to criticality_assessment (column-name bug)
        (b) rename criticalityassessment enum values from the p9 placeholders
            (YES_NO_ALTERNATIVE / PARTIALLY_HAVE_ALTERNATIVES / NO_COULD_DO_WITHOUT)
            to the values the Python model actually uses
            (MISSION_CRITICAL / IMPORTANT / NICE_TO_HAVE) and add NOT_NEEDED.
        (c) replace would_recommend_renewal Boolean column with renewal_recommendation
            enum column (renewalrecommendation type: RENEW / RENEGOTIATE / CANCEL /
            UNSURE). Without (b) and (c) every INSERT to attestation_responses
            would fail with a PostgreSQL invalid-enum-value error.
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

    # ── M2a: Rename is_critical → criticality_assessment ─────────────────────
    # Fixes the silent API-contract bug: the frontend type expected criticality_assessment
    # but the DB column was named is_critical (always undefined after deserialization).
    op.alter_column(
        'attestation_responses',
        'is_critical',
        new_column_name='criticality_assessment',
    )

    # ── M2b: Update criticalityassessment enum values ─────────────────────────
    # The p9 migration created this enum with placeholder values that were later
    # replaced in the Python model. Rename each old value to the current one,
    # then add the fourth value (NOT_NEEDED) which did not exist in p9.
    # NOTE: ALTER TYPE … RENAME VALUE requires PostgreSQL ≥ 10.
    op.execute("ALTER TYPE criticalityassessment RENAME VALUE 'YES_NO_ALTERNATIVE' TO 'MISSION_CRITICAL'")
    op.execute("ALTER TYPE criticalityassessment RENAME VALUE 'PARTIALLY_HAVE_ALTERNATIVES' TO 'IMPORTANT'")
    op.execute("ALTER TYPE criticalityassessment RENAME VALUE 'NO_COULD_DO_WITHOUT' TO 'NICE_TO_HAVE'")
    op.execute("ALTER TYPE criticalityassessment ADD VALUE IF NOT EXISTS 'NOT_NEEDED'")

    # ── M2c: Replace would_recommend_renewal (Boolean) with renewal_recommendation (Enum) ──
    # The p9 migration created would_recommend_renewal as a Boolean, but the Python
    # model defines renewal_recommendation as a RenewalRecommendation enum
    # (RENEW / RENEGOTIATE / CANCEL / UNSURE). The model attribute name does not match
    # the DB column name, and the type is wrong — both cause runtime failures.
    op.execute(
        "CREATE TYPE renewalrecommendation AS ENUM "
        "('RENEW', 'RENEGOTIATE', 'CANCEL', 'UNSURE')"
    )
    op.add_column(
        'attestation_responses',
        sa.Column(
            'renewal_recommendation',
            sa.Enum(
                'RENEW', 'RENEGOTIATE', 'CANCEL', 'UNSURE',
                name='renewalrecommendation',
                create_type=False,
            ),
            nullable=True,
        ),
    )
    # Best-effort backfill: True → RENEW, False/NULL → NULL.
    op.execute("""
        UPDATE attestation_responses
        SET renewal_recommendation = CASE
            WHEN would_recommend_renewal = TRUE THEN 'RENEW'::renewalrecommendation
            ELSE NULL
        END
    """)
    op.drop_column('attestation_responses', 'would_recommend_renewal')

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

    # ── M2c: Restore would_recommend_renewal Boolean ─────────────────────────
    op.add_column(
        'attestation_responses',
        sa.Column('would_recommend_renewal', sa.Boolean(), nullable=True),
    )
    # Best-effort reverse backfill: RENEW → True, anything else → NULL.
    op.execute("""
        UPDATE attestation_responses
        SET would_recommend_renewal = CASE
            WHEN renewal_recommendation = 'RENEW' THEN TRUE
            ELSE NULL
        END
    """)
    op.drop_column('attestation_responses', 'renewal_recommendation')
    op.execute("DROP TYPE IF EXISTS renewalrecommendation")

    # ── M2b: Restore criticalityassessment enum values ────────────────────────
    # Rename the three values we changed back to their p9 originals.
    # NOTE: PostgreSQL does not support removing enum values once added, so
    # NOT_NEEDED cannot be dropped here. This is acceptable for downgrade in
    # development — a fresh `alembic downgrade base && upgrade head` restores
    # a clean state via the p9 migration which recreates the type from scratch.
    op.execute("ALTER TYPE criticalityassessment RENAME VALUE 'MISSION_CRITICAL' TO 'YES_NO_ALTERNATIVE'")
    op.execute("ALTER TYPE criticalityassessment RENAME VALUE 'IMPORTANT' TO 'PARTIALLY_HAVE_ALTERNATIVES'")
    op.execute("ALTER TYPE criticalityassessment RENAME VALUE 'NICE_TO_HAVE' TO 'NO_COULD_DO_WITHOUT'")

    # ── M2a: Rename criticality_assessment → is_critical ─────────────────────
    op.alter_column(
        'attestation_responses',
        'criticality_assessment',
        new_column_name='is_critical',
    )

    # ── M1: Remove exclusion_reason_type from overlap_analyses ───────────────
    op.drop_column('overlap_analyses', 'exclusion_reason_type')
