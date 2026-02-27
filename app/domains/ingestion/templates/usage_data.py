"""Column definitions and examples for the USAGE_DATA template."""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import ConfidenceLevel, DataSource, TemplateType, UsageType

USAGE_DATA_COLUMNS: list[ColumnDef] = [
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
        "usage_type", True, "text",
        ", ".join(e.value for e in UsageType),
        label="Usage Type",
        enum_values=tuple(e.value for e in UsageType),
    ),
    ColumnDef(
        "usage_value", True, "decimal",
        "Numeric usage value",
        label="Usage Value",
    ),
    ColumnDef(
        "licensed_capacity", False, "decimal",
        "Licensed capacity (e.g. total seats)",
        label="Licensed Capacity",
    ),
    ColumnDef(
        "data_source", True, "text",
        ", ".join(e.value for e in DataSource),
        label="Data Source",
        enum_values=tuple(e.value for e in DataSource),
    ),
    ColumnDef(
        "confidence_level", False, "text",
        ", ".join(e.value for e in ConfidenceLevel) + " (defaults to MEDIUM)",
        label="Confidence Level",
        enum_values=tuple(e.value for e in ConfidenceLevel),
    ),
    ColumnDef(
        "notes", False, "text",
        "Additional context",
        label="Notes",
    ),
    ColumnDef(
        "confidence_reason", False, "text",
        "Explanation of the confidence level assigned (max 500 characters)",
        label="Confidence Reason",
    ),
]

USAGE_DATA_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "business_unit_name": "Trading Desk",
        "period_start": "2024-01-01",
        "period_end": "2024-01-31",
        "usage_type": "ACTIVE_USERS",
        "usage_value": "8",
        "licensed_capacity": "10",
        "data_source": "CLIENT_PROVIDED",
        "confidence_level": "HIGH",
        "notes": "January usage report",
    },
]

TEMPLATE_REGISTRY[TemplateType.USAGE_DATA] = (USAGE_DATA_COLUMNS, USAGE_DATA_EXAMPLES)
