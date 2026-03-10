"""Fix CSV taxonomy gaps and seed vendor intelligence data.

Pure data migration — no schema changes. All 7 gap categories identified
against the 4 CSV source files are addressed here:

  Gap 1 — taxonomy_segments:
      INSERT METALS_MINING (present in CSV Layer A; parent for CRU Group
      secondary segment and METALS_COST_CURVES subsegment).

  Gap 2 — taxonomy_subsegments: fix orphaned segment_code values:
      METALS_COST_CURVES  → METALS_MINING
      CARBON_MARKETS      → CHEMICALS_DOWNSTREAM

  Gap 3 — taxonomy_product_categories: INSERT 5 missing Layer C data types:
      FORWARD_CURVES, SATELLITE_DERIVED_METRICS, COST_CURVES,
      TRANSACTION_DATA, AI_ANALYTICS

  Gap 4 — taxonomy_pricing_models:
      INSERT USAGE_BASED (CSV Layer E "Usage-Based").

  Gap 5 — vendors: populate pricing_by_market_data / pricing_by_terminal /
      pricing_by_region / pricing_by_enterprise for all vendors with CSV
      data. All 4 columns were 0-populated after p0a1b2c3d4e5.

  Gap 6 — vendor_switching_difficulty_conditions: INSERT conditional
      switching difficulty rows for 10 vendors whose CSV entries describe
      context-dependent difficulty. Table existed but had 0 rows.

  Gap 7 — vendors.secondary_segments: add METALS_MINING to CRU Group
      (was NULL despite CSV mapping CRU to "Metals & Mining Markets").

  Gap 8 (vendor name mismatches — S&P Global, Refinitiv) — intentionally
      skipped. Names are recognisable and can be updated via the API.
      Renaming vendor_name at this stage risks breaking subscription joins.

Taxonomy inserts use ON CONFLICT (code) DO NOTHING — safe to re-run.
Switching-condition inserts use NOT EXISTS — safe to re-run (no unique
constraint exists on (vendor_id, usage_context)).

Not tenant-scoped — taxonomy_* and vendors tables have no RLS.

Merges two existing heads: p29a1b2c3d4e5 + p6b_vendor_catalog_pc.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "p30a1b2c3d4e5"
down_revision: str | tuple | None = ("p29a1b2c3d4e5", "p6b_vendor_catalog_pc")
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    # ── Gap 1: INSERT METALS_MINING segment ──────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_segments
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'METALS_MINING',
            'Metals & Mining',
            'Deep industry cost curves, supply/demand modeling, metals price intelligence, and mining market analytics.',
            100,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 2: Fix orphaned subsegment segment_codes ──────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_subsegments
        SET segment_code = 'METALS_MINING', updated_at = now()
        WHERE code = 'METALS_COST_CURVES' AND deleted_at IS NULL
    """))

    op.execute(sa.text("""
        UPDATE taxonomy_subsegments
        SET segment_code = 'CHEMICALS_DOWNSTREAM', updated_at = now()
        WHERE code = 'CARBON_MARKETS' AND deleted_at IS NULL
    """))

    # ── Gap 3: INSERT 5 missing product categories (Layer C data types) ───────
    op.execute(sa.text("""
        INSERT INTO taxonomy_product_categories
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES
            (
                gen_random_uuid(),
                'FORWARD_CURVES',
                'Forward Curves',
                'Forward price curves and historical curve libraries for commodities analysis, structuring, and backtesting.',
                100, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'SATELLITE_DERIVED_METRICS',
                'Satellite-Derived Metrics',
                'Geospatial and satellite-derived measurements including storage levels, activity monitoring, and emissions detection.',
                110, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'COST_CURVES',
                'Cost Curves',
                'Industry-level production cost curves, marginal cost analysis, and mine or refinery economics.',
                120, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'TRANSACTION_DATA',
                'Transaction Data',
                'Cleared and reported transaction data including trade flows, deal volumes, and settlement records.',
                130, true, now(), now()
            ),
            (
                gen_random_uuid(),
                'AI_ANALYTICS',
                'AI Analytics',
                'Machine learning and AI-driven analytics including pattern recognition, predictive signals, and automated intelligence.',
                140, true, now(), now()
            )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 4: INSERT USAGE_BASED pricing model ───────────────────────────────
    op.execute(sa.text("""
        INSERT INTO taxonomy_pricing_models
            (id, code, label, description, display_order, is_active, created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'USAGE_BASED',
            'Usage Based',
            'Pricing determined by volume of usage such as API calls, data queries, or consumption metrics.',
            100,
            true,
            now(),
            now()
        )
        ON CONFLICT (code) DO NOTHING
    """))

    # ── Gap 5: Populate pricing_by_* columns for all vendors with CSV data ────
    # Source: sheet_Vendor Library.csv — 4 pricing dimension columns per vendor.
    # Columns: by Market Data | by Terminal or Desktop | by Regions | by Enterprise
    # Vendors with no clear CSV pricing data for a dimension are left NULL.
    # All codes reference taxonomy_pricing_models.code (varchar — validated at API layer).
    pricing_updates = [
        # (vendor_name, by_market_data, by_terminal, by_region, by_enterprise)
        ("Argus Media",                              "MODULE_BASED",        "PER_SEAT",           "REGIONAL_BASED",    "BUNDLED"),
        ("Bloomberg",                                None,                  "PER_SEAT",           None,                "ENTERPRISE_LICENSE"),
        ("Clarksons Research",                       "PER_DATASET",         "PER_SEAT",           None,                "ENTERPRISE_LICENSE"),
        ("Energy Aspects",                           "ENTERPRISE_LICENSE",  "ENTERPRISE_LICENSE", "REGIONAL_BASED",    "ENTERPRISE_LICENSE"),
        ("Facts Global Energy (FGE)",                "ENTERPRISE_LICENSE",  "ENTERPRISE_LICENSE", "REGIONAL_BASED",    None),
        ("ICIS",                                     "MODULE_BASED",        None,                 "REGIONAL_BASED",    None),
        ("International Institute for Research (IIR)", "PER_DATASET",      "PER_DATASET",        "PER_DATASET",       None),
        ("Kpler",                                    "MODULE_BASED",        "ENTERPRISE_LICENSE", "ENTERPRISE_LICENSE", None),
        ("Middle East Economic Survey (MEES)",       "PER_SEAT",            "PER_SEAT",           "PER_SEAT",          None),
        ("Quantum Commodity Intelligence",           "TIERED",              "TIERED",             "TIERED",            None),
        ("Refinitiv",                                "MODULE_BASED",        "PER_SEAT",           None,                None),
        ("S&P Global Commodity Insights",            "MODULE_BASED",        "MODULE_BASED",       "REGIONAL_BASED",    None),
        ("Sparta Commodities",                       "PER_SEAT",            "PER_SEAT",           "REGIONAL_BASED",    None),
        ("Vortexa",                                  "ENTERPRISE_LICENSE",  "ENTERPRISE_LICENSE", "REGIONAL_BASED",    None),
        ("Wood Mackenzie",                           "ENTERPRISE_LICENSE",  "ENTERPRISE_LICENSE", "ENTERPRISE_LICENSE", "ENTERPRISE_LICENSE"),
        ("FactSet",                                  "PER_SEAT",            None,                 None,                "ENTERPRISE_LICENSE"),
        ("OPIS",                                     "REGIONAL_BASED",      None,                 None,                None),
        ("Rystad Energy",                            "ENTERPRISE_LICENSE",  None,                 None,                None),
        ("Kayrros",                                  "ENTERPRISE_LICENSE",  None,                 None,                None),
        ("ICE Data Services",                        "DATA_FEED_LICENSING", None,                 None,                None),
        ("Curve Series",                             "PER_SEAT",            None,                 None,                None),
        ("General Index",                            "TIERED",              None,                 None,                None),
        ("CRU Group",                                "MODULE_BASED",        None,                 "REGIONAL_BASED",    "ENTERPRISE_LICENSE"),
    ]

    for vendor_name, by_md, by_term, by_reg, by_ent in pricing_updates:
        op.execute(
            sa.text("""
                UPDATE vendors
                SET
                    pricing_by_market_data = :by_md,
                    pricing_by_terminal    = :by_term,
                    pricing_by_region      = :by_reg,
                    pricing_by_enterprise  = :by_ent,
                    updated_at             = now()
                WHERE vendor_name = :vendor_name
                  AND deleted_at IS NULL
            """).bindparams(
                vendor_name=vendor_name,
                by_md=by_md,
                by_term=by_term,
                by_reg=by_reg,
                by_ent=by_ent,
            )
        )

    # ── Gap 6: Seed vendor_switching_difficulty_conditions ────────────────────
    # Source: sheet_Vendor Library.csv — "Switching Difficulty" column.
    # Vendors whose CSV entry describes a single unconditional value already
    # have vendors.switching_difficulty set — no rows needed here for them.
    # These 10 vendors have explicit context-dependent descriptions in the CSV.
    #
    # usage_context  → varchar(100), references taxonomy_usage_contexts.code
    # switching_difficulty → switchingdifficulty PostgreSQL enum
    #
    # INSERT uses NOT EXISTS for idempotency (no unique constraint on the table).
    switching_conditions = [
        # (vendor_name, usage_context, switching_difficulty, context_notes)
        (
            "Braemar Securities",
            "RESEARCH_ONLY", "MEDIUM",
            "Primarily analyst research usage — limited operational dependency.",
        ),
        (
            "Braemar Securities",
            "CONTRACT_BENCHMARK_USE", "HIGH",
            "Used as a pricing or reference source for internal valuation models or recurring reporting.",
        ),
        (
            "Clarksons Research",
            "EMBEDDED_IN_SYSTEM", "HIGH",
            "Embedded in chartering, fleet valuation, or shipping strategy dashboards used as reference dataset across teams.",
        ),
        (
            "Clarksons Research",
            "RESEARCH_ONLY", "MEDIUM",
            "Used by a small group as read-only research.",
        ),
        (
            "International Institute for Research (IIR)",
            "EMBEDDED_IN_SYSTEM", "VERY_HIGH",
            "Embedded in trading systems — hard to replace due to deep system integration.",
        ),
        (
            "International Institute for Research (IIR)",
            "RESEARCH_ONLY", "MEDIUM",
            "Used as read-only research or market awareness — moderate switching cost.",
        ),
        (
            "Kayrros",
            "TRADING_MODEL_INPUT", "HIGH",
            "Core signal in internal analytics or risk processes — teams build process, trust, and calibration around it.",
        ),
        (
            "Kayrros",
            "RESEARCH_ONLY", "MEDIUM",
            "Ad hoc investigations — limited operational dependency.",
        ),
        (
            "ICE Data Services",
            "EMBEDDED_IN_SYSTEM", "HIGH",
            "Feeds embedded into pricing or risk systems powering calculations, curves, and compliance reporting.",
        ),
        (
            "ICE Data Services",
            "RESEARCH_ONLY", "MEDIUM",
            "Discretionary desktop or viewer usage only.",
        ),
        (
            "Curve Series",
            "RESEARCH_ONLY", "LOW",
            "Reference tool usage — minimal operational dependency.",
        ),
        (
            "Curve Series",
            "TRADING_MODEL_INPUT", "HIGH",
            "Curve-history pipelines baked into quant models or backtests.",
        ),
        (
            "CRU Group",
            "EMBEDDED_IN_SYSTEM", "HIGH",
            "Cost curves embedded into capital investment decisions or used as corporate standard reference dataset.",
        ),
        (
            "CRU Group",
            "STRATEGIC_PLANNING", "MEDIUM",
            "Budget assumptions, procurement price forecasting, or annual strategy decks.",
        ),
        (
            "CRU Group",
            "RESEARCH_ONLY", "LOW",
            "Occasional reference research or non-critical planning.",
        ),
        (
            "Rystad Energy",
            "RESEARCH_ONLY", "MEDIUM",
            "Used as research inputs only.",
        ),
        (
            "Rystad Energy",
            "EMBEDDED_IN_SYSTEM", "HIGH",
            "Data or models wired into planning dashboards, investment committees, or automated analytics pipelines.",
        ),
        (
            "OPIS",
            "OPERATIONAL_WORKFLOW", "HIGH",
            "Embedded in fuel purchasing or invoicing automation — price files feeding ERP, dispatch, or fuel billing.",
        ),
        (
            "OPIS",
            "RESEARCH_ONLY", "MEDIUM",
            "Read-only market awareness usage.",
        ),
        (
            "General Index",
            "CONTRACT_BENCHMARK_USE", "HIGH",
            "Used for contract indexation or regulated benchmark reliance.",
        ),
        (
            "General Index",
            "RESEARCH_ONLY", "MEDIUM",
            "Comparative price reference only.",
        ),
    ]

    for vendor_name, usage_ctx, difficulty, notes in switching_conditions:
        op.execute(
            sa.text("""
                INSERT INTO vendor_switching_difficulty_conditions
                    (id, vendor_id, usage_context, switching_difficulty, context_notes, created_at, updated_at)
                SELECT
                    gen_random_uuid(),
                    v.vendor_id,
                    :usage_ctx,
                    CAST(:difficulty AS switchingdifficulty),
                    :notes,
                    now(),
                    now()
                FROM vendors v
                WHERE v.vendor_name = :vendor_name
                  AND v.deleted_at IS NULL
                  AND NOT EXISTS (
                      SELECT 1
                      FROM vendor_switching_difficulty_conditions c
                      WHERE c.vendor_id    = v.vendor_id
                        AND c.usage_context = :usage_ctx
                        AND c.deleted_at   IS NULL
                  )
            """).bindparams(
                vendor_name=vendor_name,
                usage_ctx=usage_ctx,
                difficulty=difficulty,
                notes=notes,
            )
        )

    # ── Gap 7: CRU Group — add METALS_MINING secondary segment ───────────────
    # CSV: CRU Group secondary segment = "Metals & Mining Markets"
    # Guard: only updates if METALS_MINING is not already present in the array.
    op.execute(sa.text("""
        UPDATE vendors
        SET
            secondary_segments = ARRAY['METALS_MINING'],
            updated_at         = now()
        WHERE vendor_name = 'CRU Group'
          AND deleted_at  IS NULL
          AND (
              secondary_segments IS NULL
              OR NOT ('METALS_MINING' = ANY(secondary_segments))
          )
    """))


def downgrade() -> None:
    # ── Reverse Gap 7 ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        UPDATE vendors
        SET secondary_segments = NULL, updated_at = now()
        WHERE vendor_name = 'CRU Group' AND deleted_at IS NULL
    """))

    # ── Reverse Gap 6 ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        DELETE FROM vendor_switching_difficulty_conditions
        WHERE vendor_id IN (
            SELECT vendor_id FROM vendors
            WHERE vendor_name IN (
                'Braemar Securities',
                'Clarksons Research',
                'International Institute for Research (IIR)',
                'Kayrros',
                'ICE Data Services',
                'Curve Series',
                'CRU Group',
                'Rystad Energy',
                'OPIS',
                'General Index'
            )
            AND deleted_at IS NULL
        )
    """))

    # ── Reverse Gap 5 ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        UPDATE vendors
        SET
            pricing_by_market_data = NULL,
            pricing_by_terminal    = NULL,
            pricing_by_region      = NULL,
            pricing_by_enterprise  = NULL,
            updated_at             = now()
        WHERE vendor_name IN (
            'Argus Media',
            'Bloomberg',
            'Clarksons Research',
            'Energy Aspects',
            'Facts Global Energy (FGE)',
            'ICIS',
            'International Institute for Research (IIR)',
            'Kpler',
            'Middle East Economic Survey (MEES)',
            'Quantum Commodity Intelligence',
            'Refinitiv',
            'S&P Global Commodity Insights',
            'Sparta Commodities',
            'Vortexa',
            'Wood Mackenzie',
            'FactSet',
            'OPIS',
            'Rystad Energy',
            'Kayrros',
            'ICE Data Services',
            'Curve Series',
            'General Index',
            'CRU Group'
        )
        AND deleted_at IS NULL
    """))

    # ── Reverse Gap 4 ─────────────────────────────────────────────────────────
    op.execute(sa.text(
        "DELETE FROM taxonomy_pricing_models WHERE code = 'USAGE_BASED'"
    ))

    # ── Reverse Gap 3 ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        DELETE FROM taxonomy_product_categories
        WHERE code IN (
            'FORWARD_CURVES',
            'SATELLITE_DERIVED_METRICS',
            'COST_CURVES',
            'TRANSACTION_DATA',
            'AI_ANALYTICS'
        )
    """))

    # ── Reverse Gap 2 ─────────────────────────────────────────────────────────
    op.execute(sa.text("""
        UPDATE taxonomy_subsegments
        SET segment_code = NULL, updated_at = now()
        WHERE code IN ('METALS_COST_CURVES', 'CARBON_MARKETS')
          AND deleted_at IS NULL
    """))

    # ── Reverse Gap 1 ─────────────────────────────────────────────────────────
    op.execute(sa.text(
        "DELETE FROM taxonomy_segments WHERE code = 'METALS_MINING'"
    ))
