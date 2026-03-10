"""Seed vendor taxonomy and procurement intelligence for 28 vendors.

Data migration (NOT a schema migration) — upserts curated vendor intelligence
from 4 CSV source files into the vendors table:
  - sheet_Core Segmentation Structure.csv
  - sheet_Vendor Library.csv
  - sheet_Vendor list.csv
  - sheet_Structured Vendor Taxonomy.csv

Strategy:
  ~9 existing vendors (seeded by comprehensive_market_data.py):
      UPSERT → enrich with new taxonomy/procurement fields only.
      Existing fields (vendor_type, description, positioning, aliases) are
      NOT overwritten. key_strengths / key_limitations use COALESCE so the
      richer seed-script text is preserved.

  ~19 new vendors:
      INSERT with full available data. Minimal data for vendors not present
      in the Vendor Library CSV (FENICS, Parameta, Montel, MPX, Orbital Insight).

  Fastmarkets:
      Not present in any CSV — completely untouched; new fields remain NULL.

Prerequisites: Phases 1, 2, and 4 must be applied first (columns must exist).
Vendor table is NOT tenant-scoped — no RLS context needed.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision: str = "p0a1b2c3d4e5"
down_revision: str | tuple | None = "p4b_criticality_embeddedness"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _s(value: str | None) -> str:
    """Return a SQL single-quoted string literal, or NULL."""
    if value is None:
        return "NULL"
    return "'" + value.replace("'", "''") + "'"


def _arr(values: list[str] | None) -> str:
    """Return a PostgreSQL ARRAY literal, or NULL."""
    if not values:
        return "NULL"
    inner = ", ".join(f"'{v}'" for v in values)
    return f"ARRAY[{inner}]"


def _num(value: float | None) -> str:
    """Return a numeric literal, or NULL."""
    if value is None:
        return "NULL"
    return str(value)


def _diff(value: str | None) -> str:
    """Return a switchingdifficulty cast, or NULL."""
    if value is None:
        return "NULL"
    return f"'{value}'::switchingdifficulty"


def _seg(value: str | None) -> str:
    """Return a marketsegment cast, or NULL."""
    if value is None:
        return "NULL"
    return f"'{value}'::marketsegment"


# ---------------------------------------------------------------------------
# Vendor data
# Each dict key maps to a vendors column or special instruction.
#
# "is_existing": True  → this vendor already exists in the DB (from the
#                         comprehensive_market_data.py seed script).
#                         The INSERT uses ON CONFLICT DO UPDATE to update
#                         ONLY the new taxonomy / procurement columns.
#
# "is_existing": False → new vendor, full INSERT.
#
# "db_name": the exact vendor_name value in the database (may differ from
#            the CSV name when the seed script used a different canonical name).
# ---------------------------------------------------------------------------

VENDORS: list[dict] = [
    # -----------------------------------------------------------------------
    # EXISTING VENDORS — upsert taxonomy/procurement fields only
    # -----------------------------------------------------------------------
    {
        "is_existing": True,
        "db_name": "S&P Global Commodity Insights",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "BENCHMARK_PRICE_REPORTING",
        "secondary_segments": ["CHEMICALS_DOWNSTREAM"],
        "discount_low": 5.00, "discount_high": 20.00,
        "uplift_low": 5.00,   "uplift_high": 10.00,
        "switching_difficulty": "VERY_HIGH",
        "switching_difficulty_notes": (
            "Benchmark index criticality — S&P Platts prices are embedded in "
            "physical contracts and used for contract indexation across oil, LNG, "
            "metals, and petrochemicals. Removing or replacing requires renegotiating "
            "underlying contract pricing language."
        ),
        "key_strengths": (
            "Industry benchmark credibility; essential for contract pricing; "
            "global oil & LNG benchmarks; strong compliance alignment."
        ),
        "key_limitations": (
            "Premium pricing; complex licensing terms; "
            "hard to remove once embedded in contract indexation."
        ),
        "negotiation_leverage_notes": (
            "Hard to remove entirely — focus on non-core modules. "
            "Push on non-core modules; bundle across commodities; "
            "leverage Argus for negotiation."
        ),
        "procurement_leverage_notes": (
            "Modular per commodity & region; enterprise contracts common. "
            "Bundle across commodity verticals for better economics."
        ),
    },
    {
        "is_existing": True,
        "db_name": "Bloomberg",
        "vendor_type": "MULTI_ASSET",
        "primary_segment": "FINANCIAL_MULTI_ASSET",
        "secondary_segments": None,
        "discount_low": 0.00, "discount_high": 10.00,
        "uplift_low": 3.00,   "uplift_high": 5.00,
        "switching_difficulty": "VERY_HIGH",
        "switching_difficulty_notes": (
            "Deep workflow + ecosystem lock-in. Bloomberg Terminal is embedded "
            "in daily trading workflows, chat (IB), analytics, and API integrations "
            "across desks. Switching costs are extremely high — workflow disruption, "
            "retraining, and loss of proprietary analytics."
        ),
        "key_strengths": (
            "Multi-asset integration; terminal ecosystem dominance; "
            "API + analytics tools; credit & macro integration."
        ),
        "key_limitations": (
            "Expensive; commodity coverage not as deep as specialists."
        ),
        "negotiation_leverage_notes": (
            "Reduce inactive seats; challenge multi-seat duplication; "
            "benchmark against Refinitiv to create competitive pressure."
        ),
        "procurement_leverage_notes": (
            "License per seat; global license is possible. "
            "Volume discounts available for large seat counts."
        ),
    },
    {
        "is_existing": True,
        "db_name": "Argus Media",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "BENCHMARK_PRICE_REPORTING",
        "secondary_segments": ["CHEMICALS_DOWNSTREAM"],
        "discount_low": 10.00, "discount_high": 25.00,
        "uplift_low": 5.00,    "uplift_high": 10.00,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "Index-linked contracts — Argus prices are referenced in physical "
            "commodity contracts (especially refined products, LPG, fertilizers). "
            "Switching requires renegotiating contract pricing references."
        ),
        "key_strengths": (
            "Strong regional depth (especially refined products); "
            "flexible module packaging; competitive vs S&P Global in niche markets; "
            "strong in LPG, fertilizers, biofuels."
        ),
        "key_limitations": (
            "Less comprehensive than S&P in some commodities."
        ),
        "negotiation_leverage_notes": (
            "Benchmark heavily against S&P Global; "
            "remove overlapping modules by basin; "
            "ask for regional bundling instead of global suite."
        ),
        "procurement_leverage_notes": (
            "License per commodity-based; bundles available. "
            "Strong negotiation leverage vs S&P given independent positioning."
        ),
    },
    {
        "is_existing": True,
        "db_name": "ICIS",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "CHEMICALS_DOWNSTREAM",
        "secondary_segments": ["BENCHMARK_PRICE_REPORTING"],
        "discount_low": 5.00, "discount_high": 20.00,
        "uplift_low": 5.00,   "uplift_high": 10.00,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "Chemical contract benchmark use — ICIS prices are referenced in "
            "petrochemical supply contracts. Switching risk is High if used for "
            "contract price indexation; Medium if used for market intelligence only."
        ),
        "key_strengths": (
            "Deep petrochemical price reporting; strong chemical chain transparency; "
            "regulatory and compliance alignment; recognized price benchmarks in contracts."
        ),
        "key_limitations": (
            "Narrower scope outside chemicals; can overlap with Argus / S&P in LPG "
            "and petrochemicals; UI less integrated compared to terminals."
        ),
        "negotiation_leverage_notes": (
            "Evaluate overlap with Argus and S&P modules; "
            "consolidate regional chemical packages; "
            "remove underused downstream products."
        ),
        "procurement_leverage_notes": (
            "License per module-based; per region. "
            "Consolidate chemical modules to reduce scope and cost."
        ),
    },
    {
        "is_existing": True,
        "db_name": "Wood Mackenzie",
        "vendor_type": "MULTI_ASSET",
        "primary_segment": "FUNDAMENTAL_ENERGY",
        "secondary_segments": ["CHEMICALS_DOWNSTREAM", "POWER_GAS", "FLOWS_PHYSICAL_INTELLIGENCE"],
        "discount_low": 0.00, "discount_high": 15.00,
        "uplift_low": 7.00,   "uplift_high": 7.00,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "High for firms embedded in long-term strategy planning; "
            "Medium for short-term trading desks. WoodMac''s long-term forecasts "
            "and asset-level models are deeply embedded in corporate planning cycles."
        ),
        "key_strengths": (
            "Deep fundamental supply-demand modeling; long-term forecasting capability; "
            "integrated cross-value-chain datasets; strong LNG, upstream, and refining coverage; "
            "strong strategic credibility at board level."
        ),
        "key_limitations": (
            "Higher price point vs research boutiques; can overlap with Energy Aspects / FGE / ICIS "
            "depending on vertical; some short-term traders may find it too fundamental."
        ),
        "negotiation_leverage_notes": (
            "Bundle LNG + NGL + Refining modules; negotiate multi-year deal for price stability; "
            "benchmark against Energy Aspects and FGE for research overlap; "
            "push for enterprise-wide license vs fragmented BU licenses."
        ),
        "procurement_leverage_notes": (
            "Enterprise-based subscription; modular by vertical (Upstream, LNG, NGL, Refining, "
            "Chemicals, Power); data + analytics bundled pricing; API + UI access options."
        ),
    },
    {
        "is_existing": True,
        "db_name": "Refinitiv",
        "vendor_type": "MULTI_ASSET",
        "primary_segment": "FINANCIAL_MULTI_ASSET",
        "secondary_segments": None,
        "discount_low": 5.00, "discount_high": 15.00,
        "uplift_low": 3.00,   "uplift_high": 6.00,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "Terminal + FX integration — Refinitiv Workspace (formerly Eikon) is "
            "embedded in FX and fixed income workflows. Deep system integration "
            "and trading infrastructure dependencies make switching costly."
        ),
        "key_strengths": (
            "FX & rates strength; cost-effective alternative to Bloomberg; "
            "strong integration with trading systems."
        ),
        "key_limitations": (
            "Commodity depth less than pure-play providers."
        ),
        "negotiation_leverage_notes": (
            "Position as Bloomberg alternative — use Bloomberg benchmarking to "
            "drive price competition. Push for FX + commodity bundling."
        ),
        "procurement_leverage_notes": (
            "Modular data feeds; seat-based (Eikon / Workspace). "
            "Strong lever: Bloomberg substitution threat in multi-asset coverage."
        ),
    },
    {
        "is_existing": True,
        "db_name": "Kpler",
        "vendor_type": "NICHE_SPECIALIST",
        "primary_segment": "FLOWS_PHYSICAL_INTELLIGENCE",
        "secondary_segments": None,
        "discount_low": 0.00, "discount_high": 15.00,
        "uplift_low": 3.00,   "uplift_high": 8.00,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "Workflow + API integration — Kpler''s real-time cargo tracking is "
            "integrated into trading workflows and internal systems via API. "
            "Teams build processes and alerts around Kpler data."
        ),
        "key_strengths": (
            "Real-time flow intelligence; clean UI + strong API; "
            "strong LNG tracking."
        ),
        "key_limitations": (
            "Narrow scope — tracking only, not pricing."
        ),
        "negotiation_leverage_notes": (
            "Benchmark against Vortexa; negotiate multi-year commitment; "
            "bundle modules."
        ),
        "procurement_leverage_notes": (
            "Module-based by commodity; enterprise subscription model. "
            "Vortexa is a direct competitor — use for price leverage."
        ),
    },
    {
        "is_existing": True,
        "db_name": "CRU Group",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "FUNDAMENTAL_ENERGY",
        "secondary_segments": None,  # "Metals & Mining Markets" has no enum mapping
        "discount_low": 5.00, "discount_high": 20.00,
        "uplift_low": 5.00,   "uplift_high": 10.00,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "High if cost curves are embedded into capital investment decisions or "
            "used as corporate standard reference dataset (historical backtesting "
            "dependency, board reporting reliance — switching is a multi-month project). "
            "Medium if used for budget assumptions or procurement price forecasting."
        ),
        "key_strengths": (
            "Deep industry cost curves; long-term supply/demand modeling; "
            "strong metals & fertilizer expertise; data + research blend."
        ),
        "key_limitations": (
            "Not a real-time trading platform; not designed for intraday signals; "
            "more strategic than tactical. Overlaps with Wood Mackenzie (fundamental "
            "modeling), ICIS (chemicals pricing), Energy Aspects (energy verticals)."
        ),
        "negotiation_leverage_notes": (
            "Identify if cost curves are mission-critical vs occasional reference. "
            "If mission-critical, negotiate multi-year pricing stability."
        ),
        "procurement_leverage_notes": (
            "Modular by commodity vertical; per dataset vs report access; per region; "
            "per enterprise multi-user access; department-wide licenses; "
            "sometimes includes forecast models + Excel datasets."
        ),
    },
    {
        "is_existing": True,
        "db_name": "Vortexa",
        "vendor_type": "NICHE_SPECIALIST",
        "primary_segment": "FLOWS_PHYSICAL_INTELLIGENCE",
        "secondary_segments": None,
        "discount_low": 5.00, "discount_high": 18.00,
        "uplift_low": 5.00,   "uplift_high": 10.00,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "Medium-High — Vortexa overlaps heavily with Kpler. "
            "Switching difficulty depends on depth of API integration and "
            "whether freight modeling features are embedded in internal tools."
        ),
        "key_strengths": (
            "Strong tanker tracking; freight modeling; good UI + analytics."
        ),
        "key_limitations": (
            "Narrow commodity scope."
        ),
        "negotiation_leverage_notes": (
            "Overlaps heavily with Kpler — push price via direct comparison. "
            "Use Kpler benchmarking aggressively in negotiation."
        ),
        "procurement_leverage_notes": (
            "Enterprise-based; AIS & flow analytics modules. "
            "Kpler is a direct substitute — use competitive tension."
        ),
    },
    # -----------------------------------------------------------------------
    # NEW VENDORS — INSERT (will not conflict if name not in DB)
    # -----------------------------------------------------------------------
    {
        "is_existing": False,
        "db_name": "Braemar Securities",
        "vendor_type": "NICHE_SPECIALIST",
        "primary_segment": "SHIPPING_FREIGHT",
        "secondary_segments": None,
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": "MEDIUM",
        "switching_difficulty_notes": (
            "Medium if primarily analyst research usage. "
            "High if used as a pricing/reference source for internal valuation "
            "models or recurring reporting."
        ),
        "key_strengths": (
            "Strong in shipping market data + research lens (useful for freight, "
            "asset, and commodity-linked shipping views). "
            "Useful for desks that straddle freight + commodities."
        ),
        "key_limitations": (
            "Scope is narrower vs Clarksons for some users depending on dataset needs. "
            "Procurement should validate: who uses it, for what decision, how often?"
        ),
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": (
            "Offers market data / research access tools for shipping & commodity "
            "pricing and analytics clients."
        ),
    },
    {
        "is_existing": False,
        "db_name": "Clarksons Research",
        "vendor_type": "NICHE_SPECIALIST",
        "primary_segment": "SHIPPING_FREIGHT",
        "secondary_segments": None,
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "High if embedded in chartering, fleet valuation, shipping strategy "
            "dashboards, or used as a reference dataset across teams. "
            "Medium if used by a small group as read-only research."
        ),
        "key_strengths": (
            "Deep, widely used maritime shipping intelligence platform; "
            "strong industry entrenchment. Good for procurement because it''s often "
            "a single source of truth in shipping finance and chartering analytics."
        ),
        "key_limitations": (
            "Can be expensive if multiple networks + many users. "
            "If teams only need a subset (e.g., one segment), scope can often be rationalized."
        ),
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": (
            "Subscription access to digital platforms (e.g., Shipping Intelligence "
            "Network); user subscriptions and fees governed by order form."
        ),
    },
    {
        "is_existing": False,
        "db_name": "Curve Series",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "FUNDAMENTAL_ENERGY",
        "secondary_segments": None,
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": "MEDIUM",
        "switching_difficulty_notes": (
            "Low-Medium if used as a reference tool. "
            "High if quants/traders build curve-history pipelines and bake it "
            "into models/backtests."
        ),
        "key_strengths": (
            "Focused on forward curves + historical curve library; "
            "positioned for commodities analysis. "
            "Strong value for teams needing curve history for strategy/structuring/backtesting."
        ),
        "key_limitations": None,
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": (
            "App subscription pricing for access to forward curves + historical data."
        ),
    },
    {
        "is_existing": False,
        "db_name": "Energy Aspects",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "FUNDAMENTAL_ENERGY",
        "secondary_segments": ["NICHE_REGIONAL"],
        "discount_low": 5.00, "discount_high": 20.00,
        "uplift_low": 4.00,   "uplift_high": 8.00,
        "switching_difficulty": "MEDIUM",
        "switching_difficulty_notes": "Medium switching difficulty.",
        "key_strengths": (
            "Strong macro + supply/demand analysis; excellent LNG coverage; "
            "forecast-driven."
        ),
        "key_limitations": None,
        "negotiation_leverage_notes": (
            "Evaluate internal usage of reports; "
            "compare with FGE / WoodMac research."
        ),
        "procurement_leverage_notes": (
            "Research-based; per region; global license is common."
        ),
    },
    {
        "is_existing": False,
        "db_name": "Facts Global Energy (FGE)",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "FUNDAMENTAL_ENERGY",
        "secondary_segments": ["CHEMICALS_DOWNSTREAM"],
        "discount_low": 5.00, "discount_high": 15.00,
        "uplift_low": 4.00,   "uplift_high": 8.00,
        "switching_difficulty": "MEDIUM",
        "switching_difficulty_notes": "Medium switching difficulty.",
        "key_strengths": (
            "Asian oil markets; refinery analysis; petrochemical demand."
        ),
        "key_limitations": None,
        "negotiation_leverage_notes": (
            "Compare with Energy Aspects & WoodMac; "
            "evaluate forecast accuracy relevance."
        ),
        "procurement_leverage_notes": (
            "Research-based; per region."
        ),
    },
    {
        "is_existing": False,
        "db_name": "FactSet",
        "vendor_type": "MULTI_ASSET",
        "primary_segment": "FINANCIAL_MULTI_ASSET",
        "secondary_segments": None,
        "discount_low": 5.00, "discount_high": 15.00,
        "uplift_low": 3.00,   "uplift_high": 5.00,
        "switching_difficulty": "MEDIUM",
        "switching_difficulty_notes": (
            "Low to Medium unless fully embedded in portfolio systems."
        ),
        "key_strengths": (
            "Strong equities & fundamentals; corporate ownership analytics; "
            "portfolio analytics integration; cost-effective alternative to Bloomberg "
            "in some functions."
        ),
        "key_limitations": (
            "Weaker real-time terminal ecosystem vs Bloomberg; "
            "limited deep commodity flow intelligence; "
            "not a substitute for energy-specific platforms."
        ),
        "negotiation_leverage_notes": (
            "Benchmark vs Bloomberg / Refinitiv; "
            "evaluate duplicate macro/equity functionality; "
            "negotiate API bundle discounts."
        ),
        "procurement_leverage_notes": (
            "Seat-based model; enterprise agreements common; "
            "add-on modules (estimates, ownership, screening, API)."
        ),
    },
    {
        # Minimal data — not in Vendor Library CSV
        "is_existing": False,
        "db_name": "FENICS Market Data",
        "vendor_type": "PURE_PLAY_FINANCIAL",
        "primary_segment": "FINANCIAL_MULTI_ASSET",
        "secondary_segments": ["DERIVATIVES_RISK_ANALYTICS"],
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": None,
        "switching_difficulty_notes": None,
        "key_strengths": None,
        "key_limitations": None,
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": None,
    },
    {
        "is_existing": False,
        "db_name": "General Index",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "BENCHMARK_PRICE_REPORTING",
        "secondary_segments": ["CHEMICALS_DOWNSTREAM"],
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "High if used for contract indexation / regulated benchmark reliance. "
            "Medium if used as a comparative price reference."
        ),
        "key_strengths": (
            "Clear focus on methodology consistency + compliance posture "
            "(procurement likes this when contracts/audit are involved). "
            "Export flexibility (CSV/XLS/Python/curl)."
        ),
        "key_limitations": (
            "If customers require a specific legacy benchmark in contracts, "
            "General Index may be additive rather than a replacement. "
            "Adoption depends on whether desks accept the benchmarks."
        ),
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": (
            "Plan-based pricing (free trial + tiered plans); "
            "also distributed via LSEG Workspace."
        ),
    },
    {
        "is_existing": False,
        "db_name": "ICE Data Services",
        "vendor_type": "MULTI_ASSET",
        "primary_segment": "FINANCIAL_MULTI_ASSET",
        "secondary_segments": ["DERIVATIVES_RISK_ANALYTICS"],
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "High if ICE feeds are embedded into pricing/risk systems "
            "(feeds powering calculations, curves, compliance reporting). "
            "Medium if discretionary desktop/viewer only."
        ),
        "key_strengths": (
            "Strong for firms needing exchange/proprietary market data and "
            "standardized delivery options. "
            "Usage rights framing is procurement-relevant (helps control compliance exposure)."
        ),
        "key_limitations": (
            "Complex contracts (rights/redistribution) can be heavy for procurement. "
            "Typically not one UI — it''s data licensing."
        ),
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": (
            "Licensed market data feeds (real-time & historical); "
            "priced by use rights (display vs non-display), distribution, and delivery method."
        ),
    },
    {
        # In Core Segmentation + Vendor Library CSVs but not in Vendor List CSV.
        # Included because it has curated procurement data in both primary CSVs.
        "is_existing": False,
        "db_name": "International Institute for Research (IIR)",
        "vendor_type": "ANALYTICS_PLATFORM",
        "primary_segment": "FLOWS_PHYSICAL_INTELLIGENCE",
        "secondary_segments": ["ALTERNATIVE_SATELLITE"],
        "discount_low": 0.00, "discount_high": 10.00,
        "uplift_low": 3.00,   "uplift_high": 6.00,
        "switching_difficulty": "VERY_HIGH",
        "switching_difficulty_notes": (
            "Very High if embedded in system "
            "(data feeds integrated into trading/operational systems). "
            "Otherwise Medium."
        ),
        "key_strengths": (
            "Real-time refinery intelligence; strong US Gulf focus and global coverage; "
            "strong planned maintenance intelligence."
        ),
        "key_limitations": None,
        "negotiation_leverage_notes": (
            "Hard to replace if embedded in system; "
            "review system dependency risk before negotiation."
        ),
        "procurement_leverage_notes": (
            "Data subscription; often integrated into trading systems; low flexibility."
        ),
    },
    {
        "is_existing": False,
        "db_name": "Kayrros",
        "vendor_type": "ANALYTICS_PLATFORM",
        "primary_segment": "FLOWS_PHYSICAL_INTELLIGENCE",
        "secondary_segments": ["ALTERNATIVE_SATELLITE"],
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": (
            "High if Kayrros data becomes a core signal in internal analytics/risk "
            "processes (teams build process, trust, and calibration around it). "
            "Medium if used ad hoc for investigations."
        ),
        "key_strengths": (
            "Differentiated satellite + geospatial AI measurement "
            "(environment + energy activity observation). "
            "Value is highest when the customer needs independent measurement "
            "(e.g., activity tracking, emissions, asset monitoring)."
        ),
        "key_limitations": (
            "Integration and interpretation effort can be non-trivial "
            "(geo analytics are not plug-and-play). "
            "Use-case specific; not a replacement for PRAs or terminals."
        ),
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": (
            "Generally custom/enterprise pricing (not publicly listed); "
            "sold as geospatial AI / satellite analytics by use case and data scope."
        ),
    },
    {
        "is_existing": False,
        "db_name": "Middle East Economic Survey (MEES)",
        "vendor_type": "NICHE_SPECIALIST",
        "primary_segment": "NICHE_REGIONAL",
        "secondary_segments": None,
        "discount_low": 0.00, "discount_high": 10.00,
        "uplift_low": 3.00,   "uplift_high": 6.00,
        "switching_difficulty": "MEDIUM",
        "switching_difficulty_notes": "Low-Medium switching difficulty.",
        "key_strengths": (
            "Deep Middle East political intelligence; insider reporting; "
            "strong for policy-sensitive traders."
        ),
        "key_limitations": None,
        "negotiation_leverage_notes": (
            "Evaluate real usage frequency; often niche — can reduce seats."
        ),
        "procurement_leverage_notes": (
            "Per-user access; flat subscription; high per-seat cost relative to size."
        ),
    },
    {
        # Minimal data — not in Vendor Library CSV
        "is_existing": False,
        "db_name": "Montel",
        "vendor_type": "NICHE_SPECIALIST",
        "primary_segment": "POWER_GAS",
        "secondary_segments": None,
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": None,
        "switching_difficulty_notes": None,
        "key_strengths": None,
        "key_limitations": None,
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": None,
    },
    {
        # Minimal data — not in Vendor Library CSV
        "is_existing": False,
        "db_name": "MPX (Japan Power)",
        "vendor_type": "NICHE_SPECIALIST",
        "primary_segment": "POWER_GAS",
        "secondary_segments": None,
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": None,
        "switching_difficulty_notes": None,
        "key_strengths": None,
        "key_limitations": None,
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": None,
    },
    {
        "is_existing": False,
        "db_name": "OPIS",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "BENCHMARK_PRICE_REPORTING",
        "secondary_segments": ["CHEMICALS_DOWNSTREAM"],
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": "MEDIUM",
        "switching_difficulty_notes": (
            "Medium-High if OPIS is embedded in fuel purchasing/invoicing automation "
            "(price files feeding ERP/dispatch/fuel billing). "
            "Medium if read-only market awareness."
        ),
        "key_strengths": (
            "Strong for wholesale rack price verification and invoice/contract "
            "reconciliation workflows. "
            "Useful for buyers/sellers needing consistent rack benchmarks and auditing."
        ),
        "key_limitations": (
            "Primarily downstream fuels focus; not a full macro/multi-asset terminal. "
            "Value depends on how much pricing ops/invoicing you run."
        ),
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": (
            "Subscription to pricing reports + tools (rack/spot/retail fuel pricing) "
            "by geography + product set (gasoline, diesel, propane, biodiesel)."
        ),
    },
    {
        # Minimal data — not in Vendor Library CSV
        "is_existing": False,
        "db_name": "Orbital Insight",
        "vendor_type": "ANALYTICS_PLATFORM",
        "primary_segment": "ALTERNATIVE_SATELLITE",
        "secondary_segments": None,
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": None,
        "switching_difficulty_notes": None,
        "key_strengths": None,
        "key_limitations": None,
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": None,
    },
    {
        # Minimal data — not in Vendor Library CSV
        "is_existing": False,
        "db_name": "Parameta Solutions",
        "vendor_type": "PURE_PLAY_FINANCIAL",
        "primary_segment": "FINANCIAL_MULTI_ASSET",
        "secondary_segments": ["DERIVATIVES_RISK_ANALYTICS"],
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": None,
        "switching_difficulty_notes": None,
        "key_strengths": None,
        "key_limitations": None,
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": None,
    },
    {
        "is_existing": False,
        "db_name": "Quantum Commodity Intelligence",
        "vendor_type": "NICHE_SPECIALIST",
        "primary_segment": "NICHE_REGIONAL",
        "secondary_segments": None,
        "discount_low": 10.00, "discount_high": 25.00,
        "uplift_low": 0.00,    "uplift_high": 5.00,
        "switching_difficulty": "LOW",
        "switching_difficulty_notes": "Low switching difficulty.",
        "key_strengths": (
            "Affordable LNG intelligence; nimble team; fast updates."
        ),
        "key_limitations": None,
        "negotiation_leverage_notes": (
            "Use as price anchor vs premium vendors."
        ),
        "procurement_leverage_notes": (
            "Lower-cost subscription; niche focus (LNG); more flexible pricing."
        ),
    },
    {
        "is_existing": False,
        "db_name": "Rystad Energy",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "FUNDAMENTAL_ENERGY",
        "secondary_segments": None,
        "discount_low": None, "discount_high": None,
        "uplift_low": None,   "uplift_high": None,
        "switching_difficulty": "MEDIUM",
        "switching_difficulty_notes": (
            "Medium if used as research inputs only. "
            "High if Rystad data/models are wired into planning dashboards, "
            "investment committees, or automated analytics pipelines "
            "(changing provider = re-validation + backtesting + model governance)."
        ),
        "key_strengths": (
            "Strong energy intelligence + modeling capability "
            "(useful for planning, strategy, and scenario work). "
            "Broad coverage across energy themes; widely used for decision support."
        ),
        "key_limitations": (
            "For short-term desks, can feel more strategic than tactical unless "
            "specific short-term products/models are purchased. "
            "ROI depends on whether teams actually operationalize the datasets."
        ),
        "negotiation_leverage_notes": None,
        "procurement_leverage_notes": (
            "Enterprise + module-based subscriptions; "
            "priced by solution scope / user access rather than simple per-seat."
        ),
    },
    {
        "is_existing": False,
        "db_name": "Sparta Commodities",
        "vendor_type": "NICHE_SPECIALIST",
        "primary_segment": "NICHE_REGIONAL",
        "secondary_segments": ["FLOWS_PHYSICAL_INTELLIGENCE"],
        "discount_low": 5.00, "discount_high": 20.00,
        "uplift_low": 3.00,   "uplift_high": 8.00,
        "switching_difficulty": "MEDIUM",
        "switching_difficulty_notes": "Medium switching difficulty.",
        "key_strengths": (
            "Workflow analytics for commodity traders; "
            "spreadsheet-to-SaaS transition tool; "
            "mid-tier pricing, accessible for smaller desks; "
            "focused on oil/refined products analytics."
        ),
        "key_limitations": None,
        "negotiation_leverage_notes": (
            "Compare against Bloomberg Excel workflow usage; "
            "evaluate user adoption before expansion; "
            "position as cost-effective workflow alternative."
        ),
        "procurement_leverage_notes": (
            "SaaS subscription; seat-based; mid-tier pricing."
        ),
    },
]


# ---------------------------------------------------------------------------
# Migration
# ---------------------------------------------------------------------------

def upgrade() -> None:
    conn = op.get_bind()

    for v in VENDORS:
        name = v["db_name"]
        primary  = v["primary_segment"]
        secondary = v.get("secondary_segments")
        d_low  = v.get("discount_low")
        d_high = v.get("discount_high")
        u_low  = v.get("uplift_low")
        u_high = v.get("uplift_high")
        diff   = v.get("switching_difficulty")
        diff_notes = v.get("switching_difficulty_notes")
        strengths  = v.get("key_strengths")
        limitations = v.get("key_limitations")
        neg_notes  = v.get("negotiation_leverage_notes")
        proc_notes = v.get("procurement_leverage_notes")
        vtype      = v.get("vendor_type", "NICHE_SPECIALIST")

        if v["is_existing"]:
            # UPSERT: insert with full new fields; on conflict update ONLY
            # the taxonomy / procurement columns. Existing fields like
            # vendor_type, vendor_description, market_positioning, and
            # vendor_aliases are deliberately omitted from DO UPDATE SET.
            #
            # key_strengths and key_limitations use COALESCE so the richer
            # text already in the DB is preserved if non-NULL.
            sql = sa.text(f"""
                INSERT INTO vendors (
                    vendor_id, vendor_name, vendor_type,
                    primary_segment, secondary_segments,
                    typical_discount_range_low, typical_discount_range_high,
                    typical_annual_uplift_low, typical_annual_uplift_high,
                    switching_difficulty, switching_difficulty_notes,
                    key_strengths, key_limitations,
                    negotiation_leverage_notes, procurement_leverage_notes,
                    is_active, created_at, updated_at
                ) VALUES (
                    gen_random_uuid(), {_s(name)}, {_s(vtype)},
                    {_seg(primary)}, {_arr(secondary)},
                    {_num(d_low)}, {_num(d_high)},
                    {_num(u_low)}, {_num(u_high)},
                    {_diff(diff)}, {_s(diff_notes)},
                    {_s(strengths)}, {_s(limitations)},
                    {_s(neg_notes)}, {_s(proc_notes)},
                    true, NOW(), NOW()
                )
                ON CONFLICT (vendor_name) DO UPDATE SET
                    primary_segment              = EXCLUDED.primary_segment,
                    secondary_segments           = EXCLUDED.secondary_segments,
                    typical_discount_range_low   = EXCLUDED.typical_discount_range_low,
                    typical_discount_range_high  = EXCLUDED.typical_discount_range_high,
                    typical_annual_uplift_low    = EXCLUDED.typical_annual_uplift_low,
                    typical_annual_uplift_high   = EXCLUDED.typical_annual_uplift_high,
                    switching_difficulty         = EXCLUDED.switching_difficulty,
                    switching_difficulty_notes   = EXCLUDED.switching_difficulty_notes,
                    key_strengths    = COALESCE(vendors.key_strengths, EXCLUDED.key_strengths),
                    key_limitations  = COALESCE(vendors.key_limitations, EXCLUDED.key_limitations),
                    negotiation_leverage_notes   = EXCLUDED.negotiation_leverage_notes,
                    procurement_leverage_notes   = EXCLUDED.procurement_leverage_notes,
                    updated_at                   = NOW();
            """)
        else:
            # Pure INSERT for new vendors — no conflict expected.
            # If re-run, the ON CONFLICT clause still handles idempotency.
            sql = sa.text(f"""
                INSERT INTO vendors (
                    vendor_id, vendor_name, vendor_type,
                    primary_segment, secondary_segments,
                    typical_discount_range_low, typical_discount_range_high,
                    typical_annual_uplift_low, typical_annual_uplift_high,
                    switching_difficulty, switching_difficulty_notes,
                    key_strengths, key_limitations,
                    negotiation_leverage_notes, procurement_leverage_notes,
                    is_active, created_at, updated_at
                ) VALUES (
                    gen_random_uuid(), {_s(name)}, {_s(vtype)},
                    {_seg(primary)}, {_arr(secondary)},
                    {_num(d_low)}, {_num(d_high)},
                    {_num(u_low)}, {_num(u_high)},
                    {_diff(diff)}, {_s(diff_notes)},
                    {_s(strengths)}, {_s(limitations)},
                    {_s(neg_notes)}, {_s(proc_notes)},
                    true, NOW(), NOW()
                )
                ON CONFLICT (vendor_name) DO UPDATE SET
                    primary_segment              = EXCLUDED.primary_segment,
                    secondary_segments           = EXCLUDED.secondary_segments,
                    typical_discount_range_low   = EXCLUDED.typical_discount_range_low,
                    typical_discount_range_high  = EXCLUDED.typical_discount_range_high,
                    typical_annual_uplift_low    = EXCLUDED.typical_annual_uplift_low,
                    typical_annual_uplift_high   = EXCLUDED.typical_annual_uplift_high,
                    switching_difficulty         = EXCLUDED.switching_difficulty,
                    switching_difficulty_notes   = EXCLUDED.switching_difficulty_notes,
                    key_strengths    = COALESCE(vendors.key_strengths, EXCLUDED.key_strengths),
                    key_limitations  = COALESCE(vendors.key_limitations, EXCLUDED.key_limitations),
                    negotiation_leverage_notes   = EXCLUDED.negotiation_leverage_notes,
                    procurement_leverage_notes   = EXCLUDED.procurement_leverage_notes,
                    updated_at                   = NOW();
            """)

        conn.execute(sql)


def downgrade() -> None:
    """
    Null out all taxonomy/procurement fields (safe — they didn't exist before
    Phase 1/2 migrations, so clearing them is a complete rollback of Phase 0's
    data changes).

    Then delete ONLY the newly-added vendors. The original 10 seeded vendors
    are left intact (they are FK-referenced by contracts/subscriptions).

    NOTE: Setting primary_segment = NULL violates the NOT NULL constraint
    added by Phase 1. A full downgrade must therefore run this migration's
    downgrade BEFORE Phase 1's downgrade (Alembic enforces this via the
    down_revision chain when you run `alembic downgrade`).
    """
    conn = op.get_bind()

    # 1. Null out all taxonomy / procurement fields across all vendors
    conn.execute(sa.text("""
        UPDATE vendors SET
            secondary_segments           = NULL,
            typical_discount_range_low   = NULL,
            typical_discount_range_high  = NULL,
            typical_annual_uplift_low    = NULL,
            typical_annual_uplift_high   = NULL,
            switching_difficulty         = NULL,
            switching_difficulty_notes   = NULL,
            negotiation_leverage_notes   = NULL,
            procurement_leverage_notes   = NULL;
    """))

    # primary_segment cannot be set to NULL while NOT NULL constraint is active.
    # The Phase 1 downgrade will drop the column entirely, so we skip it here.
    # If you need to downgrade this migration in isolation (unusual), first
    # ALTER the column to nullable manually, then re-run the downgrade.

    # 2. Delete ONLY the newly-inserted vendors (original 10 are untouched)
    new_vendor_names = [
        "Braemar Securities",
        "Clarksons Research",
        "Curve Series",
        "Energy Aspects",
        "Facts Global Energy (FGE)",
        "FactSet",
        "FENICS Market Data",
        "General Index",
        "ICE Data Services",
        "International Institute for Research (IIR)",
        "Kayrros",
        "Middle East Economic Survey (MEES)",
        "Montel",
        "MPX (Japan Power)",
        "OPIS",
        "Orbital Insight",
        "Parameta Solutions",
        "Quantum Commodity Intelligence",
        "Rystad Energy",
        "Sparta Commodities",
    ]
    placeholders = ", ".join(f"'{n.replace(chr(39), chr(39)*2)}'" for n in new_vendor_names)
    conn.execute(sa.text(f"DELETE FROM vendors WHERE vendor_name IN ({placeholders});"))
