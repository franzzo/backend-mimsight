"""Column definitions and examples for the BUSINESS_UNITS template."""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import BusinessUnitType, TemplateType

BUSINESS_UNITS_COLUMNS: list[ColumnDef] = [
    ColumnDef(
        "unit_name", True, "text",
        "Name of the business unit (must be unique within tenant)",
        label="Unit Name",
    ),
    ColumnDef(
        "unit_type", True, "text",
        ", ".join(e.value for e in BusinessUnitType),
        label="Unit Type",
        enum_values=tuple(e.value for e in BusinessUnitType),
    ),
    ColumnDef(
        "unit_code", False, "text",
        "Internal code or cost centre reference",
        label="Unit Code",
    ),
    ColumnDef(
        "parent_unit_name", False, "text",
        "Name of the parent business unit (must exist or appear earlier in this file)",
        label="Parent Unit Name",
    ),
]

BUSINESS_UNITS_EXAMPLES: list[dict[str, str]] = [
    {
        "unit_name": "Trading Division",
        "unit_type": "DIVISION",
        "unit_code": "TRD",
        "parent_unit_name": "",
    },
    {
        "unit_name": "Energy Desk",
        "unit_type": "DESK",
        "unit_code": "TRD-ENE",
        "parent_unit_name": "Trading Division",
    },
]

TEMPLATE_REGISTRY[TemplateType.BUSINESS_UNITS] = (BUSINESS_UNITS_COLUMNS, BUSINESS_UNITS_EXAMPLES)
