"""Column definitions and examples for the PRODUCT_COVERAGE template.

This template upserts commodity, geography, and datatype coverage records
for vendor products in the shared catalog tables:
  - product_commodity_coverages
  - product_geography_coverages
  - product_datatype_coverages

One row = one coverage mapping (product ↔ commodity | geography | data_type).
Requires PLATFORM_ADMIN role (shared catalog, not tenant-scoped).
"""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import (
    CommodityCoverageDepth,
    DatatypeCoverageDepth,
    GeographyCoverageDepth,
    TemplateType,
)

_COMMODITY_DEPTHS = [e.value for e in CommodityCoverageDepth]
_GEOGRAPHY_DEPTHS = [e.value for e in GeographyCoverageDepth]
_DATATYPE_DEPTHS = [e.value for e in DatatypeCoverageDepth]

# All unique depth values across all coverage types (for description row)
_ALL_DEPTHS = list(dict.fromkeys(_COMMODITY_DEPTHS + _GEOGRAPHY_DEPTHS + _DATATYPE_DEPTHS))

_COVERAGE_TYPES = ("COMMODITY", "GEOGRAPHY", "DATATYPE")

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
        "COMMODITY, GEOGRAPHY, or DATATYPE — determines which coverage table is written to",
        label="Coverage Type",
        enum_values=_COVERAGE_TYPES,
    ),
    ColumnDef(
        "item_name", True, "text",
        (
            "Name of the commodity, geography, or data type to cover. "
            "For COMMODITY: commodity_name (e.g. 'Crude Oil'). "
            "For GEOGRAPHY: geography_name (e.g. 'North Sea'). "
            "For DATATYPE: data type name (e.g. 'Price Assessment')."
        ),
        label="Item Name",
    ),
    ColumnDef(
        "coverage_depth", True, "text",
        (
            "Depth of coverage. Valid values depend on coverage_type: "
            f"COMMODITY — {', '.join(_COMMODITY_DEPTHS)}. "
            f"GEOGRAPHY — {', '.join(_GEOGRAPHY_DEPTHS)}. "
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
            "Ignored for GEOGRAPHY and DATATYPE rows (those tables have no notes column)."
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
        "coverage_type": "GEOGRAPHY",
        "item_name": "North Sea",
        "coverage_depth": "DEEP",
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
