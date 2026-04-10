"""Column definitions and examples for the VENDOR_CATALOG template.

This template upserts vendors in the shared `vendors` table.
Unlike all other ingestion templates, this writes to a non-tenant-scoped
shared table. Loading requires PLATFORM_ADMIN role.
"""

from app.domains.ingestion.templates.base import TAXONOMY_TEMPLATE_FACTORIES, ColumnDef
from app.shared.enums import SwitchingDifficulty, TemplateType


def _build_vendor_catalog_columns(
    valid_taxonomy: dict[str, list[str]],
) -> list[ColumnDef]:
    """Build VENDOR_CATALOG column definitions using live taxonomy values from DB."""
    vendor_categories = valid_taxonomy.get("vendor_categories", [])
    market_segments = valid_taxonomy.get("market_segments", [])
    market_sectors = valid_taxonomy.get("market_sectors", [])
    regions = valid_taxonomy.get("regions", [])
    pricing_models = valid_taxonomy.get("pricing_models", [])
    switching_difficulty_values = [e.value for e in SwitchingDifficulty]

    return [
        # ── Identity & Classification ────────────────────────────────────────────
        ColumnDef(
            "vendor_name", True, "text",
            "Match key for upsert — must be unique across the vendor catalog",
            label="Vendor Name",
        ),
        ColumnDef(
            "vendor_type", True, "text",
            ", ".join(vendor_categories),
            label="Vendor Type",
            enum_values=tuple(vendor_categories),
        ),
        ColumnDef(
            "primary_segment", True, "text",
            ", ".join(market_segments),
            label="Primary Segment",
            enum_values=tuple(market_segments),
        ),
        ColumnDef(
            "secondary_segments", False, "text",
            (
                "Comma-separated segment codes. "
                f"Valid values: {', '.join(market_segments)}. "
                'Example: "CHEMICALS_DOWNSTREAM,POWER_GAS"'
            ),
            label="Secondary Segments",
        ),
        ColumnDef(
            "market_sector", False, "text",
            (
                "Primary commodity or financial market sector this vendor covers (Layer C). "
                f"Valid values: {', '.join(market_sectors)}. "
                'Example: "CRUDE_PRODUCTS"'
            ),
            label="Market Sector",
            enum_values=tuple(market_sectors),
        ),
        ColumnDef(
            "primary_region", False, "text",
            (
                "Primary geographic region of vendor coverage (Layer D). "
                f"Valid values: {', '.join(regions)}. "
                'Example: "ASIA_PACIFIC"'
            ),
            label="Primary Region",
            enum_values=tuple(regions),
        ),
        ColumnDef(
            "is_active", False, "boolean",
            "TRUE/FALSE — defaults to TRUE on INSERT if omitted; set FALSE to deactivate a vendor",
            label="Is Active",
        ),
        # ── Firmographic ────────────────────────────────────────────────────────
        ColumnDef(
            "headquarters_country", False, "text",
            'ISO 2-letter country code e.g. "GB", "US", "SG"',
            label="Headquarters Country",
        ),
        ColumnDef(
            "website_url", False, "text",
            "Vendor website URL",
            label="Website URL",
        ),
        ColumnDef(
            "logo_url", False, "text",
            "URL to the vendor's company logo image (PNG, SVG, or JPEG). Used for display in the Vendor Library.",
            label="Logo URL",
        ),
        ColumnDef(
            "year_founded", False, "integer",
            "Four-digit year e.g. 1981",
            label="Year Founded",
        ),
        ColumnDef(
            "parent_company", False, "text",
            "Parent company name if applicable",
            label="Parent Company",
        ),
        ColumnDef(
            "vendor_aliases", False, "text",
            (
                "Comma-separated alternate or short names used to match this vendor in other templates. "
                'Stored as an array. Example: "Platts,S&P Platts,SPGCI"'
            ),
            label="Vendor Aliases",
        ),
        # ── Market Intelligence ──────────────────────────────────────────────────
        ColumnDef(
            "vendor_description", False, "text",
            "Free-text description of the vendor",
            label="Vendor Description",
        ),
        ColumnDef(
            "market_positioning", False, "text",
            "How the vendor positions itself in the market",
            label="Market Positioning",
        ),
        ColumnDef(
            "key_strengths", False, "text",
            "Key strengths of this vendor",
            label="Key Strengths",
        ),
        ColumnDef(
            "key_limitations", False, "text",
            "Known limitations or weaknesses",
            label="Key Limitations",
        ),
        # ── Vendor-Level Pricing Structure ───────────────────────────────────────
        ColumnDef(
            "pricing_by_market_data", False, "text",
            f"Pricing model applied to market data products. Valid values: {', '.join(pricing_models)}.",
            label="Pricing by Market Data",
            enum_values=tuple(pricing_models),
        ),
        ColumnDef(
            "pricing_by_terminal", False, "text",
            f"Pricing model applied to terminal/desktop products. Valid values: {', '.join(pricing_models)}.",
            label="Pricing by Terminal",
            enum_values=tuple(pricing_models),
        ),
        ColumnDef(
            "pricing_by_region", False, "text",
            f"Pricing model applied when pricing is geography-based. Valid values: {', '.join(pricing_models)}.",
            label="Pricing by Region",
            enum_values=tuple(pricing_models),
        ),
        ColumnDef(
            "pricing_by_enterprise", False, "text",
            f"Pricing model applied at enterprise/group level. Valid values: {', '.join(pricing_models)}.",
            label="Pricing by Enterprise",
            enum_values=tuple(pricing_models),
        ),
        # ── Procurement Intelligence ─────────────────────────────────────────────
        ColumnDef(
            "typical_discount_range_low", False, "number",
            "Typical discount low end as a percentage e.g. 5.00 means 5%",
            label="Typical Discount Range Low (%)",
        ),
        ColumnDef(
            "typical_discount_range_high", False, "number",
            "Typical discount high end as a percentage e.g. 20.00 means 20%",
            label="Typical Discount Range High (%)",
        ),
        ColumnDef(
            "typical_annual_uplift_low", False, "number",
            "Typical annual price uplift low end as a percentage e.g. 3.00 means 3%",
            label="Typical Annual Uplift Low (%)",
        ),
        ColumnDef(
            "typical_annual_uplift_high", False, "number",
            "Typical annual price uplift high end as a percentage e.g. 8.00 means 8%",
            label="Typical Annual Uplift High (%)",
        ),
        ColumnDef(
            "switching_difficulty", False, "text",
            ", ".join(switching_difficulty_values),
            label="Switching Difficulty",
            enum_values=tuple(switching_difficulty_values),
        ),
        ColumnDef(
            "switching_difficulty_notes", False, "text",
            "Explanation of what drives switching difficulty for this vendor",
            label="Switching Difficulty Notes",
        ),
        ColumnDef(
            "procurement_negotiation_leverage_notes", False, "text",
            "Negotiation and procurement leverage notes (e.g. alternatives, multi-year commitment, bundling tactics)",
            label="Procurement & Negotiation Leverage Notes",
        ),
        ColumnDef(
            "typical_annual_uplift_notes", False, "text",
            "Qualitative context on annual uplift (e.g. 'Often tied to scope expansion rather than flat %')",
            label="Typical Annual Uplift Notes",
        ),
        ColumnDef(
            "parent_vendor_name", False, "text",
            "Exact name of the parent vendor (e.g. 'S&P Global' for IHS division). Leave blank if top-level vendor.",
            label="Parent Vendor Name",
        ),
    ]

VENDOR_CATALOG_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Argus Media",
        "vendor_type": "PURE_PLAY_COMMODITY",
        "primary_segment": "BENCHMARK_PRICE_REPORTING",
        "secondary_segments": "CHEMICALS_DOWNSTREAM,POWER_GAS",
        "is_active": "TRUE",
        "headquarters_country": "GB",
        "website_url": "https://www.argusmedia.com",
        "logo_url": "",
        "year_founded": "1970",
        "parent_company": "",
        "vendor_aliases": "Platts,SPGCI",
        "vendor_description": "Independent provider of energy and commodity price benchmarks",
        "market_positioning": "Premium benchmark publisher for physical commodity markets",
        "key_strengths": "Deep physical market coverage; widely used for contract settlement",
        "key_limitations": "Limited financial derivatives data; high per-dataset pricing",
        "typical_discount_range_low": "5.00",
        "typical_discount_range_high": "15.00",
        "typical_annual_uplift_low": "3.00",
        "typical_annual_uplift_high": "7.00",
        "switching_difficulty": "HIGH",
        "switching_difficulty_notes": "Prices embedded in physical contracts; switching requires renegotiating counterparty agreements",
        "procurement_negotiation_leverage_notes": "Alternative: ICIS for petrochemicals; Platts overlap in crude. Multi-year deal with bundled datasets reduces per-dataset cost by ~12%",
        "typical_annual_uplift_notes": "",
        "parent_vendor_name": "",
    },
    {
        "vendor_name": "Bloomberg",
        "vendor_type": "MULTI_ASSET",
        "primary_segment": "FINANCIAL_MULTI_ASSET",
        "secondary_segments": "DERIVATIVES_RISK_ANALYTICS",
        "is_active": "TRUE",
        "headquarters_country": "US",
        "website_url": "https://www.bloomberg.com",
        "logo_url": "",
        "year_founded": "1981",
        "parent_company": "",
        "vendor_aliases": "",
        "vendor_description": "Global provider of financial data, analytics, and terminal platforms",
        "market_positioning": "Dominant terminal and data platform across fixed income and equities",
        "key_strengths": "Unmatched breadth; real-time data; deep derivatives analytics",
        "key_limitations": "High per-seat cost; limited physical commodity benchmark depth",
        "typical_discount_range_low": "3.00",
        "typical_discount_range_high": "10.00",
        "typical_annual_uplift_low": "4.00",
        "typical_annual_uplift_high": "8.00",
        "switching_difficulty": "VERY_HIGH",
        "switching_difficulty_notes": "Terminal deeply embedded in trading workflows and risk systems",
        "procurement_negotiation_leverage_notes": "Seat reduction and API substitution are primary levers. Enterprise licensing available for >50 seats; negotiate at group level",
        "typical_annual_uplift_notes": "",
        "parent_vendor_name": "",
    },
]

def _vendor_catalog_factory(
    valid_taxonomy: dict[str, list[str]],
) -> tuple[list[ColumnDef], list[dict[str, str]]]:
    return _build_vendor_catalog_columns(valid_taxonomy), VENDOR_CATALOG_EXAMPLES


TAXONOMY_TEMPLATE_FACTORIES[TemplateType.VENDOR_CATALOG] = _vendor_catalog_factory
