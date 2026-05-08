"""Add tenant-configurable switching_difficulty formula weights to scoring_presets and tenant_scoring_configs.

Two-tier design mirrors embeddedness indicator weights and criticality weight overrides:
  Tier 1 (platform): scoring_presets.sw_weight_* — industry-vertical defaults set by PLATFORM_ADMIN
  Tier 2 (tenant):   tenant_scoring_configs.sw_weight_* — per-tenant overrides by PROCUREMENT_MANAGER

Six new columns per table:
  sw_weight_embed          Numeric(4,3)  — embeddedness depth component weight
  sw_weight_time           Numeric(4,3)  — switchover time component weight
  sw_weight_cost           Numeric(4,3)  — switchover cost component weight
  sw_weight_no_alternative Numeric(4,3)  — no-alternative dependency component weight
  sw_weight_regulatory     Numeric(4,3)  — regulatory reference component weight
  sw_time_normaliser_days  Integer       — days at which time component reaches max score

CHECK constraint: five weights must sum to 1.000 (same pattern as risk factor weights).
CHECK constraint: normaliser BETWEEN 30 AND 730.

Preset weights are grounded in real-world commodity and financial market industry standards.
GENERIC preset preserves the spirit of the previous hardcoded 50/20/20/10/5 point allocation.

Revision ID: p88a1b2c3d4e5
Revises: p87a1b2c3d4e5
"""

from alembic import op
import sqlalchemy as sa

revision = "p88a1b2c3d4e5"
down_revision = "p87a1b2c3d4e5"
branch_labels = None
depends_on = None


# ── Preset seed data ──────────────────────────────────────────────────────────
# Each row: (preset_code, w_embed, w_time, w_cost, w_no_alt, w_reg, normaliser_days)
#
# GENERIC   — neutral defaults; preserves spirit of hardcoded 50/20/20/10/5 allocation.
#             Time normaliser 90 days (unchanged from prior hardcode).
#
# COMMODITY_TRADING — default for this product's primary market.
#   • Switchover time weighted higher (0.25): commodity data integrations (Argus, Platts,
#     ICIS APIs, physical flow feeds) take 3–6 months to reintegrate and validate.
#   • Embeddedness slightly lower (0.40): commodity data market has more vendor
#     alternatives than pure financial data (multiple PRA sources, multiple benchmark
#     price providers).
#   • No-alternative higher (0.12): specialised regulatory data (REMIT assessments,
#     Platts official prices used in physical contracts) has very limited substitutes.
#   • Regulatory low (0.03): physical commodity trading (non-financial) has fewer
#     mandatory data regulatory requirements than MiFID II / EMIR scope.
#   • 180-day normaliser: 6 months = "a long switchover" for commodity data migrations.
#
# FINANCIAL_SERVICES
#   • Regulatory dominant (0.35): MiFID II (systematic internaliser reporting),
#     EMIR (transaction reporting), SFTR (securities financing), FCA data requirements
#     make switching regulated data vendors a regulatory event requiring notice periods,
#     audit trail continuity, and regulator notification.
#   • Embeddedness significant but secondary (0.25).
#   • No-alternative meaningful (0.13): Bloomberg, Refinitiv reference data often
#     has no functionally equivalent substitute for regulatory reporting.
#   • 365-day normaliser: financial system migrations require regulatory approvals,
#     parallel-run periods, and validation — 12 months = full-score switchover time.

_PRESET_WEIGHTS = {
    "GENERIC": {
        "sw_weight_embed":          "0.450",
        "sw_weight_time":           "0.200",
        "sw_weight_cost":           "0.200",
        "sw_weight_no_alternative": "0.100",
        "sw_weight_regulatory":     "0.050",
        "sw_time_normaliser_days":  90,
    },
    "COMMODITY_TRADING": {
        "sw_weight_embed":          "0.400",
        "sw_weight_time":           "0.250",
        "sw_weight_cost":           "0.200",
        "sw_weight_no_alternative": "0.120",
        "sw_weight_regulatory":     "0.030",
        "sw_time_normaliser_days":  180,
    },
    "FINANCIAL_SERVICES": {
        "sw_weight_embed":          "0.250",
        "sw_weight_time":           "0.150",
        "sw_weight_cost":           "0.120",
        "sw_weight_no_alternative": "0.130",
        "sw_weight_regulatory":     "0.350",
        "sw_time_normaliser_days":  365,
    },
}


def upgrade() -> None:
    # ── 1. Add columns to scoring_presets ────────────────────────────────────
    for col, typ in [
        ("sw_weight_embed",          sa.Numeric(4, 3)),
        ("sw_weight_time",           sa.Numeric(4, 3)),
        ("sw_weight_cost",           sa.Numeric(4, 3)),
        ("sw_weight_no_alternative", sa.Numeric(4, 3)),
        ("sw_weight_regulatory",     sa.Numeric(4, 3)),
        ("sw_time_normaliser_days",  sa.Integer()),
    ]:
        op.add_column("scoring_presets", sa.Column(col, typ, nullable=True))

    op.create_check_constraint(
        "ck_scoring_presets_sw_weights_sum",
        "scoring_presets",
        "sw_weight_embed + sw_weight_time + sw_weight_cost "
        "+ sw_weight_no_alternative + sw_weight_regulatory = 1.000",
    )
    op.create_check_constraint(
        "ck_scoring_presets_sw_normaliser",
        "scoring_presets",
        "sw_time_normaliser_days BETWEEN 30 AND 730",
    )

    # ── 2. Backfill scoring_presets rows ─────────────────────────────────────
    for code, weights in _PRESET_WEIGHTS.items():
        op.execute(sa.text("""
            UPDATE scoring_presets SET
                sw_weight_embed          = CAST(:w_embed AS numeric),
                sw_weight_time           = CAST(:w_time AS numeric),
                sw_weight_cost           = CAST(:w_cost AS numeric),
                sw_weight_no_alternative = CAST(:w_no_alt AS numeric),
                sw_weight_regulatory     = CAST(:w_reg AS numeric),
                sw_time_normaliser_days  = CAST(:normaliser AS integer)
            WHERE preset_code = :code
        """).bindparams(
            w_embed    = weights["sw_weight_embed"],
            w_time     = weights["sw_weight_time"],
            w_cost     = weights["sw_weight_cost"],
            w_no_alt   = weights["sw_weight_no_alternative"],
            w_reg      = weights["sw_weight_regulatory"],
            normaliser = weights["sw_time_normaliser_days"],
            code       = code,
        ))

    # Any unknown preset gets GENERIC defaults
    op.execute(sa.text("""
        UPDATE scoring_presets SET
            sw_weight_embed          = 0.450,
            sw_weight_time           = 0.200,
            sw_weight_cost           = 0.200,
            sw_weight_no_alternative = 0.100,
            sw_weight_regulatory     = 0.050,
            sw_time_normaliser_days  = 90
        WHERE sw_weight_embed IS NULL
    """))

    # Now safe to set NOT NULL
    for col in [
        "sw_weight_embed", "sw_weight_time", "sw_weight_cost",
        "sw_weight_no_alternative", "sw_weight_regulatory", "sw_time_normaliser_days",
    ]:
        op.alter_column("scoring_presets", col, nullable=False)

    # ── 3. Add columns to tenant_scoring_configs ──────────────────────────────
    for col, typ in [
        ("sw_weight_embed",          sa.Numeric(4, 3)),
        ("sw_weight_time",           sa.Numeric(4, 3)),
        ("sw_weight_cost",           sa.Numeric(4, 3)),
        ("sw_weight_no_alternative", sa.Numeric(4, 3)),
        ("sw_weight_regulatory",     sa.Numeric(4, 3)),
        ("sw_time_normaliser_days",  sa.Integer()),
    ]:
        op.add_column("tenant_scoring_configs", sa.Column(col, typ, nullable=True))

    op.create_check_constraint(
        "ck_tenant_scoring_sw_weights_sum",
        "tenant_scoring_configs",
        "sw_weight_embed + sw_weight_time + sw_weight_cost "
        "+ sw_weight_no_alternative + sw_weight_regulatory = 1.000",
    )
    op.create_check_constraint(
        "ck_tenant_scoring_sw_normaliser",
        "tenant_scoring_configs",
        "sw_time_normaliser_days BETWEEN 30 AND 730",
    )

    # ── 4. Backfill tenant_scoring_configs from their preset ──────────────────
    op.execute(sa.text("""
        UPDATE tenant_scoring_configs tsc
        SET
            sw_weight_embed          = sp.sw_weight_embed,
            sw_weight_time           = sp.sw_weight_time,
            sw_weight_cost           = sp.sw_weight_cost,
            sw_weight_no_alternative = sp.sw_weight_no_alternative,
            sw_weight_regulatory     = sp.sw_weight_regulatory,
            sw_time_normaliser_days  = sp.sw_time_normaliser_days
        FROM scoring_presets sp
        WHERE sp.preset_code = tsc.preset_code
    """))

    # Any tenant with a missing preset gets GENERIC defaults
    op.execute(sa.text("""
        UPDATE tenant_scoring_configs SET
            sw_weight_embed          = 0.450,
            sw_weight_time           = 0.200,
            sw_weight_cost           = 0.200,
            sw_weight_no_alternative = 0.100,
            sw_weight_regulatory     = 0.050,
            sw_time_normaliser_days  = 90
        WHERE sw_weight_embed IS NULL
    """))

    for col in [
        "sw_weight_embed", "sw_weight_time", "sw_weight_cost",
        "sw_weight_no_alternative", "sw_weight_regulatory", "sw_time_normaliser_days",
    ]:
        op.alter_column("tenant_scoring_configs", col, nullable=False)


def downgrade() -> None:
    op.drop_constraint("ck_tenant_scoring_sw_normaliser", "tenant_scoring_configs")
    op.drop_constraint("ck_tenant_scoring_sw_weights_sum", "tenant_scoring_configs")
    for col in [
        "sw_weight_embed", "sw_weight_time", "sw_weight_cost",
        "sw_weight_no_alternative", "sw_weight_regulatory", "sw_time_normaliser_days",
    ]:
        op.drop_column("tenant_scoring_configs", col)

    op.drop_constraint("ck_scoring_presets_sw_normaliser", "scoring_presets")
    op.drop_constraint("ck_scoring_presets_sw_weights_sum", "scoring_presets")
    for col in [
        "sw_weight_embed", "sw_weight_time", "sw_weight_cost",
        "sw_weight_no_alternative", "sw_weight_regulatory", "sw_time_normaliser_days",
    ]:
        op.drop_column("scoring_presets", col)
