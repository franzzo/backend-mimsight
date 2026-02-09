"""phase5_bugfixes — add missing TenantConfiguration fields, snooze_until, milestone unique constraint

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-02-09 14:00:00.000000

Fixes:
- #5: Add risk score weight fields to tenant_configurations (R-REN-03)
- #6: Add overlap_medium_threshold to tenant_configurations (R-OVL-02)
- #7: Add volume_discount_impact_factor to tenant_configurations (R-CST-03)
- #10: Add snooze_until to renewal_milestones (R-NOT-02)
- #12: Add unique constraint on renewal_milestones to prevent race condition duplicates
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic
revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- TenantConfiguration: R-REN-03 risk score weights ---
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "risk_weight_value",
            sa.Numeric(precision=3, scale=2),
            nullable=False,
            server_default="0.25",
        ),
    )
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "risk_weight_urgency",
            sa.Numeric(precision=3, scale=2),
            nullable=False,
            server_default="0.25",
        ),
    )
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "risk_weight_notice",
            sa.Numeric(precision=3, scale=2),
            nullable=False,
            server_default="0.20",
        ),
    )
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "risk_weight_dependency",
            sa.Numeric(precision=3, scale=2),
            nullable=False,
            server_default="0.15",
        ),
    )
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "risk_weight_alternative",
            sa.Numeric(precision=3, scale=2),
            nullable=False,
            server_default="0.15",
        ),
    )

    # --- TenantConfiguration: R-OVL-02 overlap medium threshold ---
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "overlap_medium_threshold",
            sa.Integer(),
            nullable=False,
            server_default="40",
        ),
    )

    # --- TenantConfiguration: R-CST-03 volume discount impact factor ---
    op.add_column(
        "tenant_configurations",
        sa.Column(
            "volume_discount_impact_factor",
            sa.Numeric(precision=3, scale=2),
            nullable=False,
            server_default="0.85",
        ),
    )

    # --- RenewalMilestone: R-NOT-02 snooze_until ---
    op.add_column(
        "renewal_milestones",
        sa.Column("snooze_until", sa.Date(), nullable=True),
    )

    # --- RenewalMilestone: unique constraint to prevent race condition duplicates ---
    op.create_unique_constraint(
        "uq_milestone_contract_type_date_window",
        "renewal_milestones",
        ["contract_id", "milestone_type", "milestone_date", "window_days"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_milestone_contract_type_date_window",
        "renewal_milestones",
        type_="unique",
    )
    op.drop_column("renewal_milestones", "snooze_until")
    op.drop_column("tenant_configurations", "volume_discount_impact_factor")
    op.drop_column("tenant_configurations", "overlap_medium_threshold")
    op.drop_column("tenant_configurations", "risk_weight_alternative")
    op.drop_column("tenant_configurations", "risk_weight_dependency")
    op.drop_column("tenant_configurations", "risk_weight_notice")
    op.drop_column("tenant_configurations", "risk_weight_urgency")
    op.drop_column("tenant_configurations", "risk_weight_value")
