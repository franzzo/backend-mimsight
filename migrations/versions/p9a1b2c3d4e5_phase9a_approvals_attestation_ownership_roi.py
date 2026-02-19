"""Phase 9A: Approval Workflows, Attestation, Contract Ownership & ROI Verification

Changes:
  - Alters scenario_actions: adds action_status, implemented_date, implemented_by,
      actual_savings, variance_notes
  - Alters contracts: adds backup_owner_id, ownership_role, owner_name_legacy
  - Creates approval_chains table
  - Creates approval_requests table
  - Creates approval_decisions table
  - Creates attestation_campaigns table
  - Creates attestation_responses table

Revision ID: p9a1b2c3d4e5
Revises: p7a1b2c3d4e5
Create Date: 2026-02-19
"""

from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'p9a1b2c3d4e5'
down_revision: Union[str, tuple, None] = 'p7a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 9A.1: Alter scenario_actions ─────────────────────────────────────────
    # Add ADD_SEATS to existing scenarioactiontype enum
    op.execute("ALTER TYPE scenarioactiontype ADD VALUE IF NOT EXISTS 'ADD_SEATS'")

    # Create actionstatus enum
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'actionstatus') THEN
                CREATE TYPE actionstatus AS ENUM (
                    'PENDING', 'IN_PROGRESS', 'COMPLETED', 'BLOCKED', 'DEFERRED'
                );
            END IF;
        END
        $$;
    """)

    op.add_column('scenario_actions', sa.Column(
        'action_status',
        sa.Enum('PENDING', 'IN_PROGRESS', 'COMPLETED', 'BLOCKED', 'DEFERRED',
                name='actionstatus', create_type=False),
        nullable=False,
        server_default='PENDING',
    ))
    op.add_column('scenario_actions', sa.Column(
        'implemented_date', sa.Date(), nullable=True,
    ))
    op.add_column('scenario_actions', sa.Column(
        'implemented_by', sa.Uuid(), nullable=True,
    ))
    op.add_column('scenario_actions', sa.Column(
        'actual_savings', sa.Numeric(15, 2), nullable=True,
    ))
    op.add_column('scenario_actions', sa.Column(
        'variance_notes', sa.Text(), nullable=True,
    ))
    op.create_foreign_key(
        'fk_scenario_actions_implemented_by',
        'scenario_actions', 'user_accounts',
        ['implemented_by'], ['user_id'],
    )

    # ── 9A.2: Alter contracts — add ownership fields ──────────────────────────
    # Create ownershiprole enum
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ownershiprole') THEN
                CREATE TYPE ownershiprole AS ENUM (
                    'RESPONSIBLE', 'ACCOUNTABLE', 'CONSULTED', 'INFORMED'
                );
            END IF;
        END
        $$;
    """)

    op.add_column('contracts', sa.Column(
        'backup_owner_id', sa.Uuid(), nullable=True,
    ))
    op.add_column('contracts', sa.Column(
        'ownership_role',
        sa.Enum('RESPONSIBLE', 'ACCOUNTABLE', 'CONSULTED', 'INFORMED',
                name='ownershiprole', create_type=False),
        nullable=False,
        server_default='RESPONSIBLE',
    ))
    op.add_column('contracts', sa.Column(
        'owner_name_legacy', sa.String(255), nullable=True,
    ))
    op.create_foreign_key(
        'fk_contracts_backup_owner_id',
        'contracts', 'user_accounts',
        ['backup_owner_id'], ['user_id'],
    )

    # ── 9A.3: Create approval_chains ─────────────────────────────────────────
    # Create approvalentitytype enum
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'approvalentitytype') THEN
                CREATE TYPE approvalentitytype AS ENUM ('SCENARIO', 'CONTRACT', 'BUDGET');
            END IF;
        END
        $$;
    """)

    op.create_table(
        'approval_chains',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('chain_id', sa.Uuid(), nullable=False),
        sa.Column('chain_name', sa.String(255), nullable=False),
        sa.Column(
            'entity_type',
            sa.Enum('SCENARIO', 'CONTRACT', 'BUDGET',
                    name='approvalentitytype', create_type=False),
            nullable=False,
        ),
        sa.Column('value_threshold_min', sa.Numeric(15, 2), nullable=True),
        sa.Column('value_threshold_max', sa.Numeric(15, 2), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column(
            'steps',
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.PrimaryKeyConstraint('chain_id'),
    )
    op.create_index('ix_approval_chains_tenant_id', 'approval_chains', ['tenant_id'])

    # ── 9A.3: Create approval_requests ───────────────────────────────────────
    # Create approvalstatus enum
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'approvalstatus') THEN
                CREATE TYPE approvalstatus AS ENUM (
                    'PENDING', 'IN_PROGRESS', 'APPROVED', 'REJECTED', 'WITHDRAWN'
                );
            END IF;
        END
        $$;
    """)

    op.create_table(
        'approval_requests',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('request_id', sa.Uuid(), nullable=False),
        sa.Column('chain_id', sa.Uuid(), nullable=False),
        sa.Column('entity_type', sa.String(50), nullable=False),
        sa.Column('entity_id', sa.Uuid(), nullable=False),
        sa.Column('requested_by', sa.Uuid(), nullable=False),
        sa.Column('current_step', sa.Integer(), nullable=False, server_default='1'),
        sa.Column(
            'overall_status',
            sa.Enum('PENDING', 'IN_PROGRESS', 'APPROVED', 'REJECTED', 'WITHDRAWN',
                    name='approvalstatus', create_type=False),
            nullable=False,
            server_default='PENDING',
        ),
        sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.ForeignKeyConstraint(['chain_id'], ['approval_chains.chain_id']),
        sa.ForeignKeyConstraint(['requested_by'], ['user_accounts.user_id']),
        sa.PrimaryKeyConstraint('request_id'),
    )
    op.create_index('ix_approval_requests_tenant_id', 'approval_requests', ['tenant_id'])
    op.create_index('ix_approval_requests_chain_id', 'approval_requests', ['chain_id'])
    op.create_index('ix_approval_requests_entity_id', 'approval_requests', ['entity_id'])

    # ── 9A.3: Create approval_decisions ──────────────────────────────────────
    # Create approvaldecisiontype enum
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'approvaldecisiontype') THEN
                CREATE TYPE approvaldecisiontype AS ENUM (
                    'APPROVED', 'REJECTED', 'APPROVED_WITH_CONDITIONS'
                );
            END IF;
        END
        $$;
    """)

    op.create_table(
        'approval_decisions',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('decision_id', sa.Uuid(), nullable=False),
        sa.Column('request_id', sa.Uuid(), nullable=False),
        sa.Column('step_order', sa.Integer(), nullable=False),
        sa.Column('approver_id', sa.Uuid(), nullable=False),
        sa.Column(
            'decision',
            sa.Enum('APPROVED', 'REJECTED', 'APPROVED_WITH_CONDITIONS',
                    name='approvaldecisiontype', create_type=False),
            nullable=False,
        ),
        sa.Column('conditions', sa.Text(), nullable=True),
        sa.Column('comments', sa.Text(), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.ForeignKeyConstraint(['request_id'], ['approval_requests.request_id']),
        sa.ForeignKeyConstraint(['approver_id'], ['user_accounts.user_id']),
        sa.PrimaryKeyConstraint('decision_id'),
    )
    op.create_index('ix_approval_decisions_tenant_id', 'approval_decisions', ['tenant_id'])
    op.create_index('ix_approval_decisions_request_id', 'approval_decisions', ['request_id'])

    # ── 9A.4: Create attestation_campaigns ───────────────────────────────────
    # Create attestationcampaigntype enum
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'attestationcampaigntype') THEN
                CREATE TYPE attestationcampaigntype AS ENUM (
                    'QUARTERLY_REVIEW', 'PRE_RENEWAL', 'AD_HOC'
                );
            END IF;
        END
        $$;
    """)

    # Create attestationcampaignstatus enum
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'attestationcampaignstatus') THEN
                CREATE TYPE attestationcampaignstatus AS ENUM (
                    'DRAFT', 'ACTIVE', 'CLOSED', 'CANCELLED'
                );
            END IF;
        END
        $$;
    """)

    op.create_table(
        'attestation_campaigns',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('campaign_name', sa.String(255), nullable=False),
        sa.Column(
            'campaign_type',
            sa.Enum('QUARTERLY_REVIEW', 'PRE_RENEWAL', 'AD_HOC',
                    name='attestationcampaigntype', create_type=False),
            nullable=False,
        ),
        sa.Column('created_by', sa.Uuid(), nullable=False),
        sa.Column(
            'target_subscriptions',
            postgresql.ARRAY(sa.String(36)),
            nullable=False,
            server_default=sa.text("'{}'::varchar[]"),
        ),
        sa.Column(
            'target_business_units',
            postgresql.ARRAY(sa.String(36)),
            nullable=True,
        ),
        sa.Column('due_date', sa.Date(), nullable=False),
        sa.Column(
            'status',
            sa.Enum('DRAFT', 'ACTIVE', 'CLOSED', 'CANCELLED',
                    name='attestationcampaignstatus', create_type=False),
            nullable=False,
            server_default='DRAFT',
        ),
        sa.Column('response_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('total_recipients', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.ForeignKeyConstraint(['created_by'], ['user_accounts.user_id']),
        sa.PrimaryKeyConstraint('campaign_id'),
    )
    op.create_index('ix_attestation_campaigns_tenant_id', 'attestation_campaigns', ['tenant_id'])

    # ── 9A.4: Create attestation_responses ───────────────────────────────────
    # Create criticalityassessment enum
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'criticalityassessment') THEN
                CREATE TYPE criticalityassessment AS ENUM (
                    'YES_NO_ALTERNATIVE',
                    'PARTIALLY_HAVE_ALTERNATIVES',
                    'NO_COULD_DO_WITHOUT'
                );
            END IF;
        END
        $$;
    """)

    op.create_table(
        'attestation_responses',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('response_id', sa.Uuid(), nullable=False),
        sa.Column('campaign_id', sa.Uuid(), nullable=False),
        sa.Column('subscription_id', sa.Uuid(), nullable=False),
        sa.Column('respondent_id', sa.Uuid(), nullable=False),
        sa.Column(
            'usage_frequency',
            sa.Enum('DAILY', 'WEEKLY', 'MONTHLY', 'RARELY', 'NEVER',
                    name='accessfrequency', create_type=False),
            nullable=False,
        ),
        sa.Column(
            'is_critical',
            sa.Enum('YES_NO_ALTERNATIVE', 'PARTIALLY_HAVE_ALTERNATIVES', 'NO_COULD_DO_WITHOUT',
                    name='criticalityassessment', create_type=False),
            nullable=False,
        ),
        sa.Column('would_recommend_renewal', sa.Boolean(), nullable=True),
        sa.Column('comments', sa.Text(), nullable=True),
        sa.Column('responded_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.ForeignKeyConstraint(['campaign_id'], ['attestation_campaigns.campaign_id']),
        sa.ForeignKeyConstraint(['subscription_id'], ['subscriptions.subscription_id']),
        sa.ForeignKeyConstraint(['respondent_id'], ['user_accounts.user_id']),
        sa.PrimaryKeyConstraint('response_id'),
    )
    op.create_index('ix_attestation_responses_tenant_id', 'attestation_responses', ['tenant_id'])
    op.create_index('ix_attestation_responses_campaign_id', 'attestation_responses', ['campaign_id'])
    op.create_index('ix_attestation_responses_subscription_id', 'attestation_responses', ['subscription_id'])


def downgrade() -> None:
    # Drop tables in reverse dependency order
    op.drop_table('attestation_responses')
    op.drop_table('attestation_campaigns')
    op.drop_table('approval_decisions')
    op.drop_table('approval_requests')
    op.drop_table('approval_chains')

    # Drop enums
    op.execute("DROP TYPE IF EXISTS criticalityassessment")
    op.execute("DROP TYPE IF EXISTS attestationcampaignstatus")
    op.execute("DROP TYPE IF EXISTS attestationcampaigntype")
    op.execute("DROP TYPE IF EXISTS approvaldecisiontype")
    op.execute("DROP TYPE IF EXISTS approvalstatus")
    op.execute("DROP TYPE IF EXISTS approvalentitytype")

    # Drop contracts columns
    op.drop_constraint('fk_contracts_backup_owner_id', 'contracts', type_='foreignkey')
    op.drop_column('contracts', 'owner_name_legacy')
    op.drop_column('contracts', 'ownership_role')
    op.drop_column('contracts', 'backup_owner_id')
    op.execute("DROP TYPE IF EXISTS ownershiprole")

    # Drop scenario_actions columns
    op.drop_constraint('fk_scenario_actions_implemented_by', 'scenario_actions', type_='foreignkey')
    op.drop_column('scenario_actions', 'variance_notes')
    op.drop_column('scenario_actions', 'actual_savings')
    op.drop_column('scenario_actions', 'implemented_by')
    op.drop_column('scenario_actions', 'implemented_date')
    op.drop_column('scenario_actions', 'action_status')
    op.execute("DROP TYPE IF EXISTS actionstatus")
