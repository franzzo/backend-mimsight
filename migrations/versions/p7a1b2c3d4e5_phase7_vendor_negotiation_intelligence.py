"""Phase 7: Vendor Negotiation Intelligence

Creates 5 new tables:
  - vendor_contacts
  - vendor_relationship_scores
  - negotiation_playbooks
  - negotiation_events
  - negotiation_outcomes

Revision ID: p7a1b2c3d4e5
Revises: p6a1b2c3d4e5
Create Date: 2026-02-19
"""

from typing import Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = 'p7a1b2c3d4e5'
down_revision: Union[str, tuple, None] = 'p6a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── vendor_contacts ───────────────────────────────────────────────────────
    op.create_table(
        'vendor_contacts',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('contact_id', sa.Uuid(), nullable=False),
        sa.Column('vendor_id', sa.Uuid(), nullable=False),
        sa.Column('contact_name', sa.String(255), nullable=False),
        sa.Column('contact_title', sa.String(255), nullable=True),
        sa.Column('contact_email', sa.String(255), nullable=True),
        sa.Column('contact_phone', sa.String(50), nullable=True),
        sa.Column(
            'contact_role',
            sa.Enum(
                'ACCOUNT_MANAGER', 'SALES_DIRECTOR', 'SUPPORT',
                'LEGAL', 'EXECUTIVE', 'TECHNICAL',
                name='contactrole',
            ),
            nullable=False,
        ),
        sa.Column('is_primary', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.ForeignKeyConstraint(['vendor_id'], ['vendors.vendor_id']),
        sa.PrimaryKeyConstraint('contact_id'),
    )
    op.create_index('ix_vendor_contacts_tenant_id', 'vendor_contacts', ['tenant_id'])
    op.create_index('ix_vendor_contacts_vendor_id', 'vendor_contacts', ['vendor_id'])

    # ── vendor_relationship_scores ────────────────────────────────────────────
    op.create_table(
        'vendor_relationship_scores',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('score_id', sa.Uuid(), nullable=False),
        sa.Column('vendor_id', sa.Uuid(), nullable=False),
        sa.Column('assessment_date', sa.Date(), nullable=False),
        sa.Column('assessed_by', sa.Uuid(), nullable=False),
        sa.Column('overall_score', sa.Integer(), nullable=False),
        sa.Column('responsiveness_score', sa.Integer(), nullable=False),
        sa.Column('flexibility_score', sa.Integer(), nullable=False),
        sa.Column('product_quality_score', sa.Integer(), nullable=False),
        sa.Column('value_for_money_score', sa.Integer(), nullable=False),
        sa.Column(
            'strategic_importance',
            sa.Enum(
                'CRITICAL', 'IMPORTANT', 'STANDARD', 'MARGINAL',
                name='strategicimportance',
            ),
            nullable=False,
        ),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.CheckConstraint('overall_score BETWEEN 1 AND 5', name='ck_vrs_overall_score'),
        sa.CheckConstraint('responsiveness_score BETWEEN 1 AND 5', name='ck_vrs_responsiveness'),
        sa.CheckConstraint('flexibility_score BETWEEN 1 AND 5', name='ck_vrs_flexibility'),
        sa.CheckConstraint('product_quality_score BETWEEN 1 AND 5', name='ck_vrs_quality'),
        sa.CheckConstraint('value_for_money_score BETWEEN 1 AND 5', name='ck_vrs_value'),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.ForeignKeyConstraint(['vendor_id'], ['vendors.vendor_id']),
        sa.ForeignKeyConstraint(['assessed_by'], ['user_accounts.user_id']),
        sa.PrimaryKeyConstraint('score_id'),
    )
    op.create_index('ix_vendor_relationship_scores_tenant_id', 'vendor_relationship_scores', ['tenant_id'])
    op.create_index('ix_vendor_relationship_scores_vendor_id', 'vendor_relationship_scores', ['vendor_id'])

    # ── negotiation_playbooks ─────────────────────────────────────────────────
    op.create_table(
        'negotiation_playbooks',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('playbook_id', sa.Uuid(), nullable=False),
        sa.Column('vendor_id', sa.Uuid(), nullable=True),
        sa.Column('scenario_type', sa.String(100), nullable=False),
        sa.Column('playbook_name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_template', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.ForeignKeyConstraint(['vendor_id'], ['vendors.vendor_id']),
        sa.PrimaryKeyConstraint('playbook_id'),
    )
    op.create_index('ix_negotiation_playbooks_tenant_id', 'negotiation_playbooks', ['tenant_id'])
    op.create_index('ix_negotiation_playbooks_vendor_id', 'negotiation_playbooks', ['vendor_id'])

    # ── negotiation_events ────────────────────────────────────────────────────
    op.create_table(
        'negotiation_events',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('event_id', sa.Uuid(), nullable=False),
        sa.Column('contract_id', sa.Uuid(), nullable=False),
        sa.Column(
            'event_type',
            sa.Enum(
                'INITIAL_OFFER', 'COUNTER_OFFER', 'FINAL_AGREEMENT',
                'WALK_AWAY', 'ESCALATION_TO_LEADERSHIP', 'RFI_ISSUED',
                'ALTERNATIVE_PRESENTED', 'INTENT_TO_NOT_RENEW',
                name='negotiationeventtype',
            ),
            nullable=False,
        ),
        sa.Column('event_date', sa.Date(), nullable=False),
        sa.Column('conducted_by', sa.Uuid(), nullable=False),
        sa.Column('vendor_contact_id', sa.Uuid(), nullable=True),
        sa.Column('vendor_initial_ask', sa.Numeric(15, 2), nullable=True),
        sa.Column('our_target', sa.Numeric(15, 2), nullable=True),
        sa.Column('agreed_amount', sa.Numeric(15, 2), nullable=True),
        sa.Column('discount_achieved_pct', sa.Numeric(5, 2), nullable=True),
        sa.Column('leverage_used', postgresql.ARRAY(sa.String(100)), nullable=False, server_default=sa.text("'{}'::varchar[]")),
        sa.Column(
            'outcome_assessment',
            sa.Enum('EXCELLENT', 'GOOD', 'ACCEPTABLE', 'POOR', name='outcomeassessment'),
            nullable=True,
        ),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('lessons_learned', sa.Text(), nullable=True),
        sa.Column('linked_scenario_id', sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.ForeignKeyConstraint(['contract_id'], ['contracts.contract_id']),
        sa.ForeignKeyConstraint(['conducted_by'], ['user_accounts.user_id']),
        sa.ForeignKeyConstraint(['vendor_contact_id'], ['vendor_contacts.contact_id']),
        sa.ForeignKeyConstraint(['linked_scenario_id'], ['optimisation_scenarios.scenario_id']),
        sa.PrimaryKeyConstraint('event_id'),
    )
    op.create_index('ix_negotiation_events_tenant_id', 'negotiation_events', ['tenant_id'])
    op.create_index('ix_negotiation_events_contract_id', 'negotiation_events', ['contract_id'])

    # ── negotiation_outcomes ──────────────────────────────────────────────────
    op.create_table(
        'negotiation_outcomes',
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('outcome_id', sa.Uuid(), nullable=False),
        sa.Column('contract_id', sa.Uuid(), nullable=False),
        sa.Column('vendor_id', sa.Uuid(), nullable=False),
        sa.Column('negotiation_year', sa.Integer(), nullable=False),
        sa.Column('starting_position', sa.Numeric(15, 2), nullable=True),
        sa.Column('target_position', sa.Numeric(15, 2), nullable=True),
        sa.Column('final_outcome', sa.Numeric(15, 2), nullable=True),
        sa.Column('discount_from_ask_pct', sa.Numeric(5, 2), nullable=True),
        sa.Column('discount_from_list_pct', sa.Numeric(5, 2), nullable=True),
        sa.Column('tactics_used', postgresql.ARRAY(sa.String(100)), nullable=False, server_default=sa.text("'{}'::varchar[]")),
        sa.Column('vendor_concessions', sa.Text(), nullable=True),
        sa.Column('duration_days', sa.Integer(), nullable=True),
        sa.Column(
            'batna_strength_at_start',
            sa.Enum('STRONG', 'MODERATE', 'WEAK', name='batnastrength'),
            nullable=True,
        ),
        sa.Column(
            'outcome_rating',
            sa.Enum('EXCELLENT', 'GOOD', 'ACCEPTABLE', 'POOR', name='outcomeassessment', create_type=False),
            nullable=False,
        ),
        sa.Column('conducted_by', sa.Uuid(), nullable=False),
        sa.Column('playbook_id', sa.Uuid(), nullable=True),
        sa.Column('lessons_learned', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['tenant_id'], ['tenants.tenant_id']),
        sa.ForeignKeyConstraint(['contract_id'], ['contracts.contract_id']),
        sa.ForeignKeyConstraint(['vendor_id'], ['vendors.vendor_id']),
        sa.ForeignKeyConstraint(['conducted_by'], ['user_accounts.user_id']),
        sa.ForeignKeyConstraint(['playbook_id'], ['negotiation_playbooks.playbook_id']),
        sa.PrimaryKeyConstraint('outcome_id'),
    )
    op.create_index('ix_negotiation_outcomes_tenant_id', 'negotiation_outcomes', ['tenant_id'])
    op.create_index('ix_negotiation_outcomes_contract_id', 'negotiation_outcomes', ['contract_id'])
    op.create_index('ix_negotiation_outcomes_vendor_id', 'negotiation_outcomes', ['vendor_id'])


def downgrade() -> None:
    op.drop_table('negotiation_outcomes')
    op.drop_table('negotiation_events')
    op.drop_table('negotiation_playbooks')
    op.drop_table('vendor_relationship_scores')
    op.drop_table('vendor_contacts')
    op.execute("DROP TYPE IF EXISTS batnastrength")
    op.execute("DROP TYPE IF EXISTS outcomeassessment")
    op.execute("DROP TYPE IF EXISTS negotiationeventtype")
    op.execute("DROP TYPE IF EXISTS strategicimportance")
    op.execute("DROP TYPE IF EXISTS contactrole")
