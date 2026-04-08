"""Column definitions and examples for the PRODUCT_DELIVERY_METHODS template.

This template upserts delivery method mappings per vendor product in the
shared `product_delivery_methods` junction table. One row = one delivery
method for one product (vendor × product × delivery_method_code).

Requires PLATFORM_ADMIN role (shared catalog, not tenant-scoped).
"""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import TemplateType

_PRODUCT_DELIVERY_METHODS_COLUMNS: list[ColumnDef] = [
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
    # ── Delivery Method ───────────────────────────────────────────────────────
    ColumnDef(
        "delivery_method_code", True, "text",
        (
            "Delivery method code from the taxonomy_delivery_methods table "
            "(e.g. API, WEB_PLATFORM, EXCEL_ADDIN). "
            "One row per delivery method per product."
        ),
        label="Delivery Method Code",
    ),
    # ── Commercial Metadata ───────────────────────────────────────────────────
    ColumnDef(
        "is_included", False, "boolean",
        (
            "TRUE if this delivery method is included in the base subscription price. "
            "FALSE if it is an add-on. Defaults to TRUE if omitted."
        ),
        label="Is Included",
    ),
    ColumnDef(
        "add_on_cost", False, "decimal",
        (
            "Annual add-on cost for this delivery method when is_included=FALSE. "
            "Leave blank when is_included=TRUE. Decimal number (e.g. 5000.00)."
        ),
        label="Add-On Cost",
    ),
]

_PRODUCT_DELIVERY_METHODS_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Argus Media",
        "product_name": "Argus Crude",
        "delivery_method_code": "WEB_PLATFORM",
        "is_included": "TRUE",
        "add_on_cost": "",
    },
    {
        "vendor_name": "Argus Media",
        "product_name": "Argus Crude",
        "delivery_method_code": "API",
        "is_included": "FALSE",
        "add_on_cost": "5000.00",
    },
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "delivery_method_code": "TERMINAL",
        "is_included": "TRUE",
        "add_on_cost": "",
    },
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "delivery_method_code": "EXCEL_ADDIN",
        "is_included": "TRUE",
        "add_on_cost": "",
    },
]

TEMPLATE_REGISTRY[TemplateType.PRODUCT_DELIVERY_METHODS] = (
    _PRODUCT_DELIVERY_METHODS_COLUMNS,
    _PRODUCT_DELIVERY_METHODS_EXAMPLES,
)
