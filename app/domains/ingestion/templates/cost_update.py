"""Column definitions and examples for the COST_UPDATE template."""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import CostChangeReason, TemplateType

COST_UPDATE_COLUMNS: list[ColumnDef] = [
    ColumnDef(
        "vendor_name", True, "text",
        "Must match an existing vendor",
        label="Vendor Name",
    ),
    ColumnDef(
        "product_name", True, "text",
        "Must match an existing vendor product",
        label="Product Name",
    ),
    ColumnDef(
        "business_unit_name", True, "text",
        "Must match an existing business unit",
        label="Business Unit",
    ),
    ColumnDef(
        "period_start", True, "date",
        "ISO 8601 (YYYY-MM-DD)",
        label="Period Start",
    ),
    ColumnDef(
        "period_end", True, "date",
        "ISO 8601 (YYYY-MM-DD)",
        label="Period End",
    ),
    ColumnDef(
        "annual_cost", True, "decimal",
        "New annual cost",
        label="Annual Cost",
    ),
    ColumnDef(
        "currency_code", True, "text",
        "ISO 4217 code",
        label="Currency",
    ),
    ColumnDef(
        "change_reason", False, "text",
        ", ".join(e.value for e in CostChangeReason),
        label="Change Reason",
        enum_values=tuple(e.value for e in CostChangeReason),
    ),
    ColumnDef(
        "notes", False, "text",
        "Additional context",
        label="Notes",
    ),
]

COST_UPDATE_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "business_unit_name": "Trading Desk",
        "period_start": "2025-01-01",
        "period_end": "2025-12-31",
        "annual_cost": "55000.00",
        "currency_code": "USD",
        "change_reason": "RENEWAL",
        "notes": "Annual renewal with 10% escalation",
    },
]

TEMPLATE_REGISTRY[TemplateType.COST_UPDATE] = (COST_UPDATE_COLUMNS, COST_UPDATE_EXAMPLES)
