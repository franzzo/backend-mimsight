"""Deactivate stale scoring presets no longer required by this product.

COMMODITIES_TRADING — p89 intended to deactivate this but targeted 'COMMODITY_TRADING'
  (no trailing S) while the actual preset_code in this DB is 'COMMODITIES_TRADING'.
  The one-character mismatch made the deactivation a no-op. The preset directly
  overlaps with PHYSICAL_COMMODITY and carries uncalibrated sw_ defaults.
  Any tenant on this preset is migrated to PHYSICAL_COMMODITY first.

INSURANCE — pre-existing preset outside this product's target market (physical and
  financial commodity trading). Carries GENERIC sw_ defaults — wrong for insurance
  even if it were a target market. No tenant is currently on this preset.

Both are soft-deactivated (is_active = false) — FK RESTRICT on
tenant_scoring_configs.preset_code prevents hard DELETE while any tenant row
references the code. Soft deactivation removes them from
GET /scoring-config/presets without breaking referential integrity.

Active presets after this migration:
  PHYSICAL_COMMODITY    — default, pure physical commodity traders
  INTEGRATED_COMMODITY  — physical + financial derivatives book
  CAPITAL_MARKETS       — full MiFID II / EMIR financial counterparty scope
  GENERIC               — neutral fallback (onboarding edge-case guard)

Revision ID: p90a1b2c3d4e5
Revises: p89a1b2c3d4e5
"""

from alembic import op
import sqlalchemy as sa

revision = "p90a1b2c3d4e5"
down_revision = "p89a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. Migrate any tenant on COMMODITIES_TRADING → PHYSICAL_COMMODITY ────
    # Must happen before deactivation (FK RESTRICT blocks orphaning).
    op.execute(sa.text("""
        UPDATE tenant_scoring_configs tsc
        SET
            preset_code              = sp.preset_code,
            sw_weight_embed          = sp.sw_weight_embed,
            sw_weight_time           = sp.sw_weight_time,
            sw_weight_cost           = sp.sw_weight_cost,
            sw_weight_no_alternative = sp.sw_weight_no_alternative,
            sw_weight_regulatory     = sp.sw_weight_regulatory,
            sw_time_normaliser_days  = sp.sw_time_normaliser_days
        FROM scoring_presets sp
        WHERE sp.preset_code = 'PHYSICAL_COMMODITY'
          AND tsc.preset_code = 'COMMODITIES_TRADING'
    """))

    # ── 2. Deactivate both stale presets ──────────────────────────────────────
    op.execute(sa.text("""
        UPDATE scoring_presets
        SET is_active = false
        WHERE preset_code IN ('COMMODITIES_TRADING', 'INSURANCE')
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        UPDATE scoring_presets
        SET is_active = true
        WHERE preset_code IN ('COMMODITIES_TRADING', 'INSURANCE')
    """))
