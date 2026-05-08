"""Restructure scoring presets: replace COMMODITY_TRADING + FINANCIAL_SERVICES with
three industry-grounded presets calibrated to this product's actual market segments.

New presets
-----------
PHYSICAL_COMMODITY (default for new tenants)
    Pure physical commodity merchants — crude oil, LNG, natural gas, power, metals,
    agricultural.  No financial instruments book.
    Dominant lock-in: sw_weight_no_alternative (0.40) — price indices are named
    explicitly in physical supply contract pricing clauses; switching requires bilateral
    counterparty renegotiation, not just internal migration.
    Regulatory weight low (0.05): REMIT / CFTC commodity-side only, no MiFID II scope.

INTEGRATED_COMMODITY
    Firms running both a physical delivery book AND a financial derivatives book —
    energy majors, commodity merchants with paper trading arms (Vitol, Trafigura,
    BP Trading, Shell Trading, Glencore).  Dual-regulated: REMIT (physical) + EMIR
    (OTC derivatives as commodity dealer).
    Dominant lock-in: sw_weight_no_alternative (0.35) — same Platts/Argus assessment
    referenced in both physical supply contracts AND financial derivative settlement
    terms simultaneously; renegotiation required on both books with overlapping
    counterparty sets.
    Regulatory weight (0.10): REMIT + EMIR dual obligation, no full MiFID II financial
    counterparty scope.

CAPITAL_MARKETS
    Investment bank trading desks, equity/fixed income hedge funds, asset managers —
    trading financial instruments under full MiFID II/EMIR financial counterparty scope.
    Dominant lock-in: sw_weight_regulatory (0.35) — switching Bloomberg or Refinitiv
    is a regulated change management event: parallel-run period, regulatory notification,
    audit trail continuity, best execution reporting chain integrity, supervised
    communication channel (Bloomberg Chat) migration.

Preset lifecycle
----------------
COMMODITY_TRADING  → deactivated; existing tenant configs migrated → PHYSICAL_COMMODITY
FINANCIAL_SERVICES → deactivated; existing tenant configs migrated → INTEGRATED_COMMODITY
GENERIC            → retained as neutral fallback (onboarding edge-case guard)

The is_active=False approach is used instead of DELETE because the preset_code FK
in tenant_scoring_configs is RESTRICT — hard deletion is only safe after migration.

Revision ID: p89a1b2c3d4e5
Revises: p88a1b2c3d4e5
"""

from alembic import op
import sqlalchemy as sa

revision = "p89a1b2c3d4e5"
down_revision = "p88a1b2c3d4e5"
branch_labels = None
depends_on = None

# ── Preset definitions ────────────────────────────────────────────────────────

_PRESETS = [
    {
        "preset_code":    "PHYSICAL_COMMODITY",
        "preset_label":   "Physical Commodity Trading",
        "preset_description": (
            "Pure physical commodity merchants — crude oil, LNG, natural gas, power, "
            "metals, agricultural. No financial instruments book. "
            "Regulated under REMIT (EU energy) and/or CFTC (US physical)."
        ),
        # Risk factor weights — heavier on concentration + renewal;
        # governance lower (REMIT is lighter than MiFID II).
        "w_renewal":        "0.250",
        "w_concentration":  "0.250",
        "w_overlap":        "0.150",
        "w_pricing":        "0.200",
        "w_usage":          "0.100",
        "w_governance":     "0.050",
        # Risk band thresholds
        "threshold_high":     "70.0",
        "threshold_moderate": "40.0",
        # Dependency matrix cutoffs
        "criticality_cutoff": "50.0",
        "switching_cutoff":   "50.0",
        # Embeddedness rollup weights
        "ew_cost":        "0.600",
        "ew_seat_count":  "0.250",
        "ew_criticality": "0.150",
        # Insight config
        "insight_cooldown_days":             7,
        "concentration_overlap_threshold":   "40.0",
        "concentration_grey_util_threshold": "30.0",
        "embed_high_band":   "9.0",
        "embed_medium_band": "6.0",
        # Switching difficulty formula weights
        # no_alternative dominant: price index locked into physical supply contracts
        "sw_weight_embed":          "0.300",
        "sw_weight_time":           "0.150",
        "sw_weight_cost":           "0.100",
        "sw_weight_no_alternative": "0.400",
        "sw_weight_regulatory":     "0.050",
        "sw_time_normaliser_days":  270,   # 9 months — counterparty renegotiation cycle
    },
    {
        "preset_code":    "INTEGRATED_COMMODITY",
        "preset_label":   "Integrated Commodity Trading",
        "preset_description": (
            "Firms with both a physical delivery book and a financial derivatives book "
            "— energy majors, large commodity merchants (Vitol, Trafigura, BP Trading). "
            "Dual-regulated: REMIT (physical) + EMIR (OTC derivatives)."
        ),
        "w_renewal":        "0.250",
        "w_concentration":  "0.200",
        "w_overlap":        "0.200",
        "w_pricing":        "0.200",
        "w_usage":          "0.100",
        "w_governance":     "0.050",
        "threshold_high":     "70.0",
        "threshold_moderate": "40.0",
        "criticality_cutoff": "50.0",
        "switching_cutoff":   "50.0",
        "ew_cost":        "0.600",
        "ew_seat_count":  "0.250",
        "ew_criticality": "0.150",
        "insight_cooldown_days":             7,
        "concentration_overlap_threshold":   "40.0",
        "concentration_grey_util_threshold": "30.0",
        "embed_high_band":   "9.0",
        "embed_medium_band": "6.0",
        # no_alternative still dominant but shared with embed;
        # regulatory rises to 0.10 (REMIT + EMIR dual obligation)
        "sw_weight_embed":          "0.300",
        "sw_weight_time":           "0.150",
        "sw_weight_cost":           "0.100",
        "sw_weight_no_alternative": "0.350",
        "sw_weight_regulatory":     "0.100",
        "sw_time_normaliser_days":  300,   # 10 months — both books + EMIR change mgmt
    },
    {
        "preset_code":    "CAPITAL_MARKETS",
        "preset_label":   "Capital Markets Trading",
        "preset_description": (
            "Investment bank trading desks, equity/fixed income hedge funds, asset managers "
            "— trading financial instruments under full MiFID II/EMIR financial counterparty "
            "scope. Bloomberg Terminal deeply embedded across all workflows."
        ),
        # Governance weight higher: MiFID II compliance obligations are heavier.
        "w_renewal":        "0.250",
        "w_concentration":  "0.250",
        "w_overlap":        "0.150",
        "w_pricing":        "0.150",
        "w_usage":          "0.100",
        "w_governance":     "0.100",
        "threshold_high":     "70.0",
        "threshold_moderate": "40.0",
        "criticality_cutoff": "50.0",
        "switching_cutoff":   "50.0",
        "ew_cost":        "0.600",
        "ew_seat_count":  "0.250",
        "ew_criticality": "0.150",
        "insight_cooldown_days":             7,
        "concentration_overlap_threshold":   "40.0",
        "concentration_grey_util_threshold": "30.0",
        "embed_high_band":   "9.0",
        "embed_medium_band": "6.0",
        # regulatory dominant: switching Bloomberg is a MiFID II regulated event
        "sw_weight_embed":          "0.300",
        "sw_weight_time":           "0.100",
        "sw_weight_cost":           "0.050",
        "sw_weight_no_alternative": "0.200",
        "sw_weight_regulatory":     "0.350",
        "sw_time_normaliser_days":  365,   # 12 months — regulatory parallel-run minimum
    },
]

# Old preset codes being superseded and their migration targets
_MIGRATIONS = {
    "COMMODITY_TRADING":  "PHYSICAL_COMMODITY",
    "FINANCIAL_SERVICES": "INTEGRATED_COMMODITY",
}


def upgrade() -> None:
    # ── 1. Insert three new preset rows ───────────────────────────────────────
    # Values are embedded directly as SQL literals (not bindparams) to avoid
    # asyncpg inferring Python strings as VARCHAR on numeric columns.
    # All values are hardcoded module-level constants — no user input.
    for p in _PRESETS:
        desc = p["preset_description"].replace("'", "''")  # escape single quotes
        op.execute(sa.text(f"""
            INSERT INTO scoring_presets (
                preset_code, preset_label, preset_description,
                w_renewal, w_concentration, w_overlap, w_pricing, w_usage, w_governance,
                threshold_high, threshold_moderate,
                criticality_cutoff, switching_cutoff,
                ew_cost, ew_seat_count, ew_criticality,
                insight_cooldown_days,
                concentration_overlap_threshold, concentration_grey_util_threshold,
                embed_high_band, embed_medium_band,
                insight_rule_params,
                sw_weight_embed, sw_weight_time, sw_weight_cost,
                sw_weight_no_alternative, sw_weight_regulatory,
                sw_time_normaliser_days,
                is_active,
                created_at, updated_at
            ) VALUES (
                '{p["preset_code"]}', '{p["preset_label"]}', '{desc}',
                {p["w_renewal"]}, {p["w_concentration"]}, {p["w_overlap"]},
                {p["w_pricing"]}, {p["w_usage"]}, {p["w_governance"]},
                {p["threshold_high"]}, {p["threshold_moderate"]},
                {p["criticality_cutoff"]}, {p["switching_cutoff"]},
                {p["ew_cost"]}, {p["ew_seat_count"]}, {p["ew_criticality"]},
                {p["insight_cooldown_days"]},
                {p["concentration_overlap_threshold"]}, {p["concentration_grey_util_threshold"]},
                {p["embed_high_band"]}, {p["embed_medium_band"]},
                '{{}}',
                {p["sw_weight_embed"]}, {p["sw_weight_time"]}, {p["sw_weight_cost"]},
                {p["sw_weight_no_alternative"]}, {p["sw_weight_regulatory"]},
                {p["sw_time_normaliser_days"]},
                true,
                NOW(), NOW()
            )
            ON CONFLICT (preset_code) DO NOTHING
        """))

    # ── 2. Migrate existing tenant configs to new preset codes ─────────────────
    # Must happen before deactivating old presets (FK RESTRICT prevents orphaning).
    for old_code, new_code in _MIGRATIONS.items():
        op.execute(sa.text("""
            UPDATE tenant_scoring_configs
            SET
                preset_code              = :new_code,
                sw_weight_embed          = sp.sw_weight_embed,
                sw_weight_time           = sp.sw_weight_time,
                sw_weight_cost           = sp.sw_weight_cost,
                sw_weight_no_alternative = sp.sw_weight_no_alternative,
                sw_weight_regulatory     = sp.sw_weight_regulatory,
                sw_time_normaliser_days  = sp.sw_time_normaliser_days
            FROM scoring_presets sp
            WHERE sp.preset_code = :new_code
              AND tenant_scoring_configs.preset_code = :old_code
        """).bindparams(old_code=old_code, new_code=new_code))

    # ── 3. Deactivate superseded presets ──────────────────────────────────────
    # Soft-deactivate only — hard DELETE blocked by FK RESTRICT until no tenant
    # references remain. GENERIC is intentionally kept active as fallback.
    if _MIGRATIONS:
        old_codes = list(_MIGRATIONS.keys())
        placeholders = ", ".join(f":c{i}" for i in range(len(old_codes)))
        params = {f"c{i}": code for i, code in enumerate(old_codes)}
        op.execute(sa.text(f"""
            UPDATE scoring_presets
            SET is_active = false
            WHERE preset_code IN ({placeholders})
        """).bindparams(**params))


def downgrade() -> None:
    # Re-activate old presets
    for old_code in _MIGRATIONS:
        op.execute(sa.text("""
            UPDATE scoring_presets SET is_active = true
            WHERE preset_code = :code
        """).bindparams(code=old_code))

    # Migrate tenant configs back to old preset codes
    for old_code, new_code in _MIGRATIONS.items():
        op.execute(sa.text("""
            UPDATE tenant_scoring_configs
            SET preset_code = :old_code
            WHERE preset_code = :new_code
        """).bindparams(old_code=old_code, new_code=new_code))

    # Remove new preset rows
    for p in _PRESETS:
        op.execute(sa.text("""
            DELETE FROM scoring_presets WHERE preset_code = :code
        """).bindparams(code=p["preset_code"]))
