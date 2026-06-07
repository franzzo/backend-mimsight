"""Column definitions and examples for the PRODUCT_COVERAGE template.

This template upserts commodity, market, and datatype coverage records
for vendor products in the shared catalog tables:
  - product_commodity_coverages
  - product_market_coverages
  - product_datatype_coverages

One row = one coverage mapping (product ↔ commodity | market | data_type).
Requires PLATFORM_ADMIN role (shared catalog, not tenant-scoped).
"""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import (
    CommodityCoverageDepth,
    DatatypeCoverageDepth,
    MarketCoverageDepth,
    TemplateType,
)

_COMMODITY_DEPTHS = [e.value for e in CommodityCoverageDepth]
_MARKET_DEPTHS = [e.value for e in MarketCoverageDepth]
_DATATYPE_DEPTHS = [e.value for e in DatatypeCoverageDepth]

# All unique depth values across all coverage types (for description row)
_ALL_DEPTHS = list(dict.fromkeys(_COMMODITY_DEPTHS + _MARKET_DEPTHS + _DATATYPE_DEPTHS))

_COVERAGE_TYPES = ("COMMODITY", "MARKET", "DATATYPE")

_PRODUCT_COVERAGE_COLUMNS: list[ColumnDef] = [
    # ── Product Identity ──────────────────────────────────────────────────────
    ColumnDef(
        "vendor_name", True, "text",
        "Must match an existing vendor in the vendor catalog",
        label="Vendor Name",
    ),
    ColumnDef(
        "product_name", True, "text",
        "Must match an existing product for the given vendor in the product catalog",
        label="Product Name",
    ),
    # ── Coverage Dimension ────────────────────────────────────────────────────
    ColumnDef(
        "coverage_type", True, "text",
        "COMMODITY, MARKET, or DATATYPE — determines which coverage table is written to",
        label="Coverage Type",
        enum_values=_COVERAGE_TYPES,
    ),
    ColumnDef(
        "item_name", True, "text",
        (
            "Name of the commodity, market, or data type to cover. "
            "For COMMODITY: commodity_name (e.g. 'Crude Oil'). "
            "For MARKET: market hub label (e.g. 'NBP (UK Gas Hub)'). "
            "For DATATYPE: data type name (e.g. 'Price Assessment')."
        ),
        label="Item Name",
    ),
    ColumnDef(
        "coverage_depth", True, "text",
        (
            "Depth of coverage. Valid values depend on coverage_type: "
            f"COMMODITY — {', '.join(_COMMODITY_DEPTHS)}. "
            f"MARKET — {', '.join(_MARKET_DEPTHS)}. "
            f"DATATYPE — {', '.join(_DATATYPE_DEPTHS)}."
        ),
        label="Coverage Depth",
    ),
    # ── Optional Metadata ─────────────────────────────────────────────────────
    ColumnDef(
        "notes", False, "text",
        (
            "Free-text notes about this coverage mapping. "
            "COMMODITY only — stored in product_commodity_coverages.notes. "
            "Ignored for MARKET and DATATYPE rows (those tables have no notes column)."
        ),
        label="Notes",
    ),
]

_PRODUCT_COVERAGE_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Argus Media",
        "product_name": "Argus Crude",
        "coverage_type": "COMMODITY",
        "item_name": "Crude Oil",
        "coverage_depth": "COMPREHENSIVE",
        "notes": "Covers all major benchmark grades including WTI, Brent, Dubai",
    },
    {
        "vendor_name": "Argus Media",
        "product_name": "Argus Crude",
        "coverage_type": "MARKET",
        "item_name": "NBP (UK Gas Hub)",
        "coverage_depth": "STANDARD",
        "notes": "",
    },
    {
        "vendor_name": "Argus Media",
        "product_name": "Argus Crude",
        "coverage_type": "DATATYPE",
        "item_name": "Price Assessment",
        "coverage_depth": "COMPREHENSIVE",
        "notes": "",
    },
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "coverage_type": "COMMODITY",
        "item_name": "Natural Gas",
        "coverage_depth": "STANDARD",
        "notes": "",
    },
]

TEMPLATE_REGISTRY[TemplateType.PRODUCT_COVERAGE] = (
    _PRODUCT_COVERAGE_COLUMNS,
    _PRODUCT_COVERAGE_EXAMPLES,
)
