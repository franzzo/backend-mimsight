"""Column definitions and examples for the USER_ASSIGNMENTS template."""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import AccessFrequency, TemplateType

USER_ASSIGNMENTS_COLUMNS: list[ColumnDef] = [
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
        "Business unit the subscription belongs to",
        label="Business Unit",
    ),
    ColumnDef(
        "user_identifier", True, "text",
        "Unique identifier for the user (username or email)",
        label="User Identifier",
    ),
    ColumnDef(
        "user_name", True, "text",
        "Full display name of the user",
        label="User Name",
    ),
    ColumnDef(
        "assigned_date", True, "date",
        "ISO 8601 (YYYY-MM-DD)",
        label="Assigned Date",
    ),
    ColumnDef(
        "user_email", False, "email",
        "User's email address",
        label="User Email",
    ),
    ColumnDef(
        "user_department", False, "text",
        "User's department",
        label="User Department",
    ),
    ColumnDef(
        "user_office_location", False, "text",
        "User's office location (e.g. city, campus, or building)",
        label="User Office Location",
    ),
    ColumnDef(
        "user_business_unit", False, "text",
        "User's own business unit (may differ from subscription BU)",
        label="User Business Unit",
    ),
    ColumnDef(
        "last_access_date", False, "date",
        "ISO 8601 (YYYY-MM-DD), must be >= assigned_date",
        label="Last Access Date",
    ),
    ColumnDef(
        "access_frequency", False, "text",
        ", ".join(e.value for e in AccessFrequency) + " (default: NEVER)",
        label="Access Frequency",
        enum_values=tuple(e.value for e in AccessFrequency),
    ),
    ColumnDef(
        "is_primary_user", False, "boolean",
        "TRUE/FALSE (default: FALSE)",
        label="Is Primary User",
    ),
    ColumnDef(
        "removed_date", False, "date",
        "ISO 8601. If set, must be >= assigned_date",
        label="Removed Date",
    ),
    ColumnDef(
        "notes", False, "text",
        "Additional context",
        label="Notes",
    ),
]

USER_ASSIGNMENTS_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "business_unit_name": "Trading Desk",
        "user_identifier": "john.smith@example.com",
        "user_name": "John Smith",
        "assigned_date": "2024-01-15",
        "user_email": "john.smith@example.com",
        "user_department": "Energy Trading",
        "user_office_location": "London",
        "user_business_unit": "Trading Desk",
        "last_access_date": "2024-12-01",
        "access_frequency": "DAILY",
        "is_primary_user": "TRUE",
        "removed_date": "",
        "notes": "Primary terminal user for crude oil desk",
    },
    {
        "vendor_name": "Refinitiv",
        "product_name": "Eikon",
        "business_unit_name": "Research",
        "user_identifier": "alice.jones",
        "user_name": "Alice Jones",
        "assigned_date": "2024-03-01",
        "user_email": "alice.jones@example.com",
        "user_department": "Commodities Research",
        "user_office_location": "",
        "user_business_unit": "",
        "last_access_date": "",
        "access_frequency": "WEEKLY",
        "is_primary_user": "FALSE",
        "removed_date": "",
        "notes": "",
    },
]

TEMPLATE_REGISTRY[TemplateType.USER_ASSIGNMENTS] = (USER_ASSIGNMENTS_COLUMNS, USER_ASSIGNMENTS_EXAMPLES)
