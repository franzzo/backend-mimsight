"""portfolio_insights: add pricing_model + license_structure dimensions

Revision ID: p131a1b2c3d4e5
Revises: p130a1b2c3d4e5
Create Date: 2026-05-28

DDL changes (Fix 6, 7, 8 from Portfolio-insights-instruction prompt):
  1. actionable_insights   — add LICENSE_RISK to ck_ai_insight_type CHECK constraint
  2. subscription_switching_scores — add pricing_model + license_structure FK columns
  3. product_switching_scores      — add dominant_pricing_model + dominant_license_structure columns

No RLS changes needed — these tables already have RLS enabled.
Uses op.execute() (raw SQL) per project Raw SQL migration pattern — columns are
nullable with no default, so op.add_column() with server_default is not appropriate.
"""

from alembic import op

revision = "p131a1b2c3d4e5"
down_revision = "p130a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. actionable_insights: extend insight_type CHECK to include LICENSE_RISK ──
    op.execute(
        "ALTER TABLE actionable_insights DROP CONSTRAINT IF EXISTS ck_ai_insight_type;"
    )
    op.execute(
        """
        ALTER TABLE actionable_insights ADD CONSTRAINT ck_ai_insight_type
            CHECK (insight_type IN (
                'MARKET_PRICING',
                'OVERLAP_ALERT',
                'HIGH_RISK_RENEWAL',
                'EMBEDDEDNESS_ALERT',
                'CONCENTRATION_RISK',
                'GOVERNANCE_GAP',
                'USAGE_WASTE',
                'LICENSE_RISK'
            ));
        """
    )

    # ── 2. subscription_switching_scores: add pricing_model + license_structure ──
    op.execute(
        """
        ALTER TABLE subscription_switching_scores
            ADD COLUMN pricing_model VARCHAR(100)
                REFERENCES taxonomy_pricing_models(code) ON DELETE RESTRICT;
        """
    )
    op.execute(
        """
        ALTER TABLE subscription_switching_scores
            ADD COLUMN license_structure VARCHAR(100)
                REFERENCES taxonomy_license_structures(code) ON DELETE RESTRICT;
        """
    )

    # ── 3. product_switching_scores: add dominant pricing/license columns ─────────
    # No FK — derived majority-vote fields, not user input.
    op.execute(
        """
        ALTER TABLE product_switching_scores
            ADD COLUMN dominant_pricing_model VARCHAR(100);
        """
    )
    op.execute(
        """
        ALTER TABLE product_switching_scores
            ADD COLUMN dominant_license_structure VARCHAR(100);
        """
    )


def downgrade() -> None:
    # ── 3. product_switching_scores ───────────────────────────────────────────────
    op.execute(
        "ALTER TABLE product_switching_scores DROP COLUMN IF EXISTS dominant_license_structure;"
    )
    op.execute(
        "ALTER TABLE product_switching_scores DROP COLUMN IF EXISTS dominant_pricing_model;"
    )

    # ── 2. subscription_switching_scores ─────────────────────────────────────────
    op.execute(
        "ALTER TABLE subscription_switching_scores DROP COLUMN IF EXISTS license_structure;"
    )
    op.execute(
        "ALTER TABLE subscription_switching_scores DROP COLUMN IF EXISTS pricing_model;"
    )

    # ── 1. actionable_insights: restore original CHECK constraint ─────────────────
    op.execute(
        "ALTER TABLE actionable_insights DROP CONSTRAINT IF EXISTS ck_ai_insight_type;"
    )
    op.execute(
        """
        ALTER TABLE actionable_insights ADD CONSTRAINT ck_ai_insight_type
            CHECK (insight_type IN (
                'MARKET_PRICING',
                'OVERLAP_ALERT',
                'HIGH_RISK_RENEWAL',
                'EMBEDDEDNESS_ALERT',
                'CONCENTRATION_RISK',
                'GOVERNANCE_GAP',
                'USAGE_WASTE'
            ));
        """
    )
