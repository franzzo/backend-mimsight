"""Column definitions and examples for the PRODUCT_CAPABILITIES template.

This template upserts ProductCapability records in the shared `product_capabilities`
table. One row = one capability for a specific vendor product.

Requires PLATFORM_ADMIN role (shared catalog, not tenant-scoped).
"""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import CapabilityType, TemplateType

_CAPABILITY_TYPE_VALUES = tuple(e.value for e in CapabilityType)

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
        "capability_type", True, "text",
        ", ".join(_CAPABILITY_TYPE_VALUES),
        label="Capability Type",
        enum_values=_CAPABILITY_TYPE_VALUES,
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
        "capability_type": "API_ACCESS",
        "capability_detail": "REST API with JSON/CSV output; 1,000 calls/day limit on standard plan",
        "is_included": "TRUE",
        "add_on_cost": "",
    },
    {
        "vendor_name": "Argus Media",
        "product_name": "Argus Crude",
        "capability_type": "HISTORICAL_ARCHIVE",
        "capability_detail": "Full history from 1992 available on request",
        "is_included": "FALSE",
        "add_on_cost": "5000.00",
    },
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "capability_type": "FORWARD_CURVE",
        "capability_detail": "Consensus forward curves across all major commodity groups",
        "is_included": "TRUE",
        "add_on_cost": "",
    },
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "capability_type": "EXCEL_INTEGRATION",
        "capability_detail": "Bloomberg Excel Add-In (BDH/BDP/BDS functions)",
        "is_included": "TRUE",
        "add_on_cost": "",
    },
]

TEMPLATE_REGISTRY[TemplateType.PRODUCT_CAPABILITIES] = (
    _PRODUCT_CAPABILITIES_COLUMNS,
    _PRODUCT_CAPABILITIES_EXAMPLES,
)
