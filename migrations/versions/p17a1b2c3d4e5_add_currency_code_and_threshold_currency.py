"""Add currency_code to monetary tables and threshold_currency to approval_chains.

ERM §1.1: "All monetary values stored as DECIMAL(15,2) with an explicit
currency_code (ISO 4217). No implicit currency."

Issue from audit report — Business data correctness:
  The following tables store monetary columns without currency_code, making
  financial figures currency-ambiguous and breaking reporting correctness:

  negotiation_events
    vendor_initial_ask, our_target, agreed_amount
    — A "£850,000 agreed" outcome is indistinguishable from "$850,000".
      This breaks Moat M2 negotiation history at its foundation.

  negotiation_outcomes
    starting_position, target_position, final_outcome
    — Same problem for the summary negotiation record.

  optimisation_scenarios
    current_annual_cost, estimated_annual_savings, projected_annual_cost
    — Scenario savings figures have no currency; cross-currency tenants
      produce uncorrectable reporting errors.

  scenario_actions
    current_cost, proposed_cost, savings_amount, actual_savings
    — ROI verification (Issue R5's whole purpose) is broken if currency
      of actual savings is unknown.

  overlap_analyses
    combined_annual_cost, potential_savings_low, potential_savings_high
    — Overlap savings estimates are currency-ambiguous.

  overlap_clusters
    total_combined_cost, minimum_cost_to_maintain_coverage
    — Cluster cost roll-up has no currency context.

threshold_currency (approval_chains):
  Silent data loss fix — ApprovalChainCreate/Read already includes
  threshold_currency in the Pydantic schema but the column was missing from
  the DB and SQLAlchemy model. The ORM silently drops the value on every
  write, so approval thresholds ("escalate to CFO if value > £500K") cannot
  be correctly enforced in multi-currency tenants.

All columns are added as nullable. The service layer is responsible for
setting currency_code from the source record's currency at write time.
A DB default is intentionally NOT used — currency must be explicit.

Revision ID: p17a1b2c3d4e5
Revises: p16a1b2c3d4e5
Create Date: 2026-02-22
"""

from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "p17a1b2c3d4e5"
down_revision: Union[str, tuple, None] = "p16a1b2c3d4e5"
branch_labels = None
depends_on = None

# ISO 4217 currency code column definition (reused across tables)
_CURRENCY_COL = sa.Column(
    "currency_code",
    sa.String(3),
    nullable=True,
    comment="ISO 4217 currency code. Set explicitly by service layer from source record currency.",
)


def upgrade() -> None:
    # ── negotiation_events ─────────────────────────────────────────────────
    op.add_column("negotiation_events", sa.Column(
        "currency_code", sa.String(3), nullable=True,
        comment="ISO 4217 code for vendor_initial_ask, our_target, agreed_amount.",
    ))

    # ── negotiation_outcomes ───────────────────────────────────────────────
    op.add_column("negotiation_outcomes", sa.Column(
        "currency_code", sa.String(3), nullable=True,
        comment="ISO 4217 code for starting_position, target_position, final_outcome.",
    ))

    # ── optimisation_scenarios ─────────────────────────────────────────────
    op.add_column("optimisation_scenarios", sa.Column(
        "currency_code", sa.String(3), nullable=True,
        comment=(
            "ISO 4217 code for current_annual_cost, projected_annual_cost, "
            "estimated_annual_savings."
        ),
    ))

    # ── scenario_actions ───────────────────────────────────────────────────
    op.add_column("scenario_actions", sa.Column(
        "currency_code", sa.String(3), nullable=True,
        comment=(
            "ISO 4217 code for current_cost, proposed_cost, savings_amount, "
            "actual_savings."
        ),
    ))

    # ── overlap_analyses ───────────────────────────────────────────────────
    op.add_column("overlap_analyses", sa.Column(
        "currency_code", sa.String(3), nullable=True,
        comment=(
            "ISO 4217 code for combined_annual_cost, potential_savings_low, "
            "potential_savings_high."
        ),
    ))

    # ── overlap_clusters ───────────────────────────────────────────────────
    op.add_column("overlap_clusters", sa.Column(
        "currency_code", sa.String(3), nullable=True,
        comment=(
            "ISO 4217 code for total_combined_cost and "
            "minimum_cost_to_maintain_coverage."
        ),
    ))

    # ── approval_chains.threshold_currency ─────────────────────────────────
    # Fixes silent data loss: ApprovalChainCreate already accepts this field
    # but the column was missing. Approval routing thresholds ("escalate to
    # CFO if value exceeds £500K") cannot be correctly enforced without this.
    op.add_column("approval_chains", sa.Column(
        "threshold_currency", sa.String(3), nullable=True,
        comment=(
            "ISO 4217 code for value_threshold_min/max. "
            "Fixes silent data loss — Pydantic accepted this field but the "
            "ORM column was absent, dropping the value on every write."
        ),
    ))


def downgrade() -> None:
    op.drop_column("approval_chains", "threshold_currency")
    op.drop_column("overlap_clusters", "currency_code")
    op.drop_column("overlap_analyses", "currency_code")
    op.drop_column("scenario_actions", "currency_code")
    op.drop_column("optimisation_scenarios", "currency_code")
    op.drop_column("negotiation_outcomes", "currency_code")
    op.drop_column("negotiation_events", "currency_code")
