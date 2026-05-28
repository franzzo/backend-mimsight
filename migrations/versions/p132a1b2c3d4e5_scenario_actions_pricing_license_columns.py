"""scenarios: add pricing_model, license_structure, proposed_pricing_model,
proposed_license_structure to scenario_actions

Revision ID: p132a1b2c3d4e5
Revises: p131a1b2c3d4e5
Create Date: 2026-05-28

DDL changes:
  scenario_actions — add four nullable VARCHAR(100) FK columns:
    * pricing_model         → taxonomy_pricing_models(code)   ON DELETE SET NULL
    * license_structure     → taxonomy_license_structures(code) ON DELETE SET NULL
    * proposed_pricing_model      → taxonomy_pricing_models(code)   ON DELETE SET NULL
    * proposed_license_structure  → taxonomy_license_structures(code) ON DELETE SET NULL

  pricing_model / license_structure are snapshot columns capturing the subscription's
  values at action-creation time; ON DELETE SET NULL keeps historical rows intact when
  a taxonomy code is retired.

  proposed_* columns hold the negotiation target for RENEGOTIATE_PRICE actions; NULL
  for all other action types.

No new RLS policy needed — scenario_actions already has RLS enabled.

DML backfill: populates pricing_model and license_structure for existing rows from
the linked subscriptions row via subscription_id JOIN.
"""

from alembic import op

revision = "p132a1b2c3d4e5"
down_revision = "p131a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── snapshot columns ────────────────────────────────────────────────────
    op.execute(
        """
        ALTER TABLE scenario_actions
            ADD COLUMN pricing_model VARCHAR(100)
                REFERENCES taxonomy_pricing_models(code) ON DELETE SET NULL;
        """
    )
    op.execute(
        """
        ALTER TABLE scenario_actions
            ADD COLUMN license_structure VARCHAR(100)
                REFERENCES taxonomy_license_structures(code) ON DELETE SET NULL;
        """
    )

    # ── proposal columns (RENEGOTIATE_PRICE target) ─────────────────────────
    op.execute(
        """
        ALTER TABLE scenario_actions
            ADD COLUMN proposed_pricing_model VARCHAR(100)
                REFERENCES taxonomy_pricing_models(code) ON DELETE SET NULL;
        """
    )
    op.execute(
        """
        ALTER TABLE scenario_actions
            ADD COLUMN proposed_license_structure VARCHAR(100)
                REFERENCES taxonomy_license_structures(code) ON DELETE SET NULL;
        """
    )

    # ── backfill snapshot columns from linked subscriptions ─────────────────
    op.execute(
        """
        UPDATE scenario_actions sa
        SET pricing_model     = s.pricing_model,
            license_structure = s.license_structure
        FROM subscriptions s
        WHERE sa.subscription_id = s.subscription_id;
        """
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE scenario_actions DROP COLUMN IF EXISTS proposed_license_structure;"
    )
    op.execute(
        "ALTER TABLE scenario_actions DROP COLUMN IF EXISTS proposed_pricing_model;"
    )
    op.execute(
        "ALTER TABLE scenario_actions DROP COLUMN IF EXISTS license_structure;"
    )
    op.execute(
        "ALTER TABLE scenario_actions DROP COLUMN IF EXISTS pricing_model;"
    )
