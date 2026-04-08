"""Column definitions and examples for the PRODUCT_CAPABILITIES template.

This template upserts ProductCapability records in the shared `product_capabilities`
table. One row = one capability for a specific vendor product.

Requires PLATFORM_ADMIN role (shared catalog, not tenant-scoped).
"""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import TemplateType

_PRODUCT_CAPABILITIES_COLUMNS: list[ColumnDef] = [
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
    # ── Capability ────────────────────────────────────────────────────────────
    ColumnDef(
        "capability_code", True, "text",
        "Active capability code from /taxonomy/capabilities (e.g. CUSTOM_ALERTS, CHARTING, SCREENING)",
        label="Capability Code",
    ),
    ColumnDef(
        "capability_detail", False, "text",
        "Optional free-text description of the specific capability feature or limitation",
        label="Capability Detail",
    ),
    ColumnDef(
        "is_included", True, "boolean",
        "TRUE if the capability is included in the base subscription; FALSE if it is an add-on",
        label="Is Included",
    ),
    ColumnDef(
        "add_on_cost", False, "decimal",
        "Annual add-on cost in USD if is_included is FALSE; leave blank if included or unknown",
        label="Add-On Cost (USD/year)",
    ),
]

_PRODUCT_CAPABILITIES_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Argus Media",
        "product_name": "Argus Crude",
        "capability_code": "EXPORT_FORMATS",
        "capability_detail": "CSV and JSON export; 1,000 API calls/day on standard plan",
        "is_included": "TRUE",
        "add_on_cost": "",
    },
    {
        "vendor_name": "Argus Media",
        "product_name": "Argus Crude",
        "capability_code": "CUSTOM_ALERTS",
        "capability_detail": "Price threshold alerts via email",
        "is_included": "FALSE",
        "add_on_cost": "5000.00",
    },
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "capability_code": "CHARTING",
        "capability_detail": "Advanced charting across all asset classes",
        "is_included": "TRUE",
        "add_on_cost": "",
    },
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "capability_code": "PORTFOLIO_TOOLS",
        "capability_detail": "Portfolio analytics and attribution tools",
        "is_included": "TRUE",
        "add_on_cost": "",
    },
]

TEMPLATE_REGISTRY[TemplateType.PRODUCT_CAPABILITIES] = (
    _PRODUCT_CAPABILITIES_COLUMNS,
    _PRODUCT_CAPABILITIES_EXAMPLES,
)
