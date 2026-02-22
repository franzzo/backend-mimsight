"""Persist RenewalRiskLevel and EscalationFlag as DB columns.

Architecture decision (from audit report):
  Both values are currently computed in-memory per-request and returned in
  API responses but are never stored.  This means:
    - Risk level at the time a renewal decision was made cannot be queried
      historically ("show all contracts that were CRITICAL risk in Q3 2024").
    - Escalation classification at each cost-change point is lost —
      institutional memory for vendor negotiations is degraded.

  Per the governing principle: data whose historical significance is
  independent of its recomputability MUST be persisted at write time, not
  read time.

Changes:
  renewal_milestones.risk_level (renewalrisklevel, nullable)
    — set by the renewal service when a milestone is created.

  subscription_cost_histories.escalation_flag (escalationflag, nullable)
    — set by the cost history service when a cost change is recorded.

Both PostgreSQL types are created in migration p15a1b2c3d4e5 (parent).

Revision ID: p16a1b2c3d4e5
Revises: p15a1b2c3d4e5
Create Date: 2026-02-22
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "p16a1b2c3d4e5"
down_revision: Union[str, tuple, None] = "p15a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── renewal_milestones.risk_level ──────────────────────────────────────
    op.add_column(
        "renewal_milestones",
        sa.Column(
            "risk_level",
            sa.Enum(
                "CRITICAL", "HIGH", "MEDIUM", "LOW",
                name="renewalrisklevel",
                create_type=False,  # type created in p15
            ),
            nullable=True,
            comment=(
                "Renewal risk level at the time this milestone was triggered. "
                "Computed by _classify_risk() in renewals/service.py and "
                "persisted so that historical risk trends are queryable."
            ),
        ),
    )

    # ── subscription_cost_histories.escalation_flag ────────────────────────
    op.add_column(
        "subscription_cost_histories",
        sa.Column(
            "escalation_flag",
            sa.Enum(
                "NONE", "ABOVE_MARKET", "SIGNIFICANT",
                name="escalationflag",
                create_type=False,  # type created in p15
            ),
            nullable=True,
            comment=(
                "Escalation classification at the time of each cost change. "
                "Computed by _classify_escalation() in renewals/service.py. "
                "ABOVE_MARKET = >5% average escalation, "
                "SIGNIFICANT = >10% average escalation. "
                "Persisted here to enable vendor-negotiation playbook building."
            ),
        ),
    )


def downgrade() -> None:
    op.drop_column("subscription_cost_histories", "escalation_flag")
    op.drop_column("renewal_milestones", "risk_level")
