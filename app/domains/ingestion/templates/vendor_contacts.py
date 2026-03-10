"""Column definitions and examples for the VENDOR_CONTACTS template."""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import ContactRole, TemplateType

VENDOR_CONTACTS_COLUMNS: list[ColumnDef] = [
    ColumnDef(
        "vendor_name", True, "text",
        "Must match an existing vendor",
        label="Vendor Name",
    ),
    ColumnDef(
        "contact_name", True, "text",
        "Full name of the contact person",
        label="Contact Name",
    ),
    ColumnDef(
        "contact_role", True, "text",
        ", ".join(e.value for e in ContactRole),
        label="Contact Role",
        enum_values=tuple(e.value for e in ContactRole),
    ),
    ColumnDef(
        "contact_title", False, "text",
        "Job title",
        label="Contact Title",
    ),
    ColumnDef(
        "contact_email", False, "email",
        "Business email",
        label="Contact Email",
    ),
    ColumnDef(
        "contact_phone", False, "text",
        "Phone number including country code",
        label="Contact Phone",
    ),
    ColumnDef(
        "is_primary", False, "boolean",
        "TRUE/FALSE — mark as primary contact (default FALSE)",
        label="Is Primary",
    ),
    ColumnDef(
        "is_active", False, "boolean",
        "TRUE/FALSE — defaults to TRUE on INSERT if omitted; set FALSE to deactivate a contact",
        label="Is Active",
    ),
    ColumnDef(
        "notes", False, "text",
        "Additional context",
        label="Notes",
    ),
]

VENDOR_CONTACTS_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "contact_name": "Sarah Chen",
        "contact_role": "ACCOUNT_MANAGER",
        "contact_title": "Senior Account Manager",
        "contact_email": "sarah.chen@bloomberg.com",
        "contact_phone": "+44 20 7392 6300",
        "is_primary": "TRUE",
        "is_active": "TRUE",
        "notes": "Primary negotiation contact since 2022",
    },
    {
        "vendor_name": "Refinitiv",
        "contact_name": "James Patel",
        "contact_role": "SALES_DIRECTOR",
        "contact_title": "Regional Sales Director — EMEA",
        "contact_email": "james.patel@refinitiv.com",
        "contact_phone": "+44 20 7250 1122",
        "is_primary": "FALSE",
        "is_active": "TRUE",
        "notes": "",
    },
]

TEMPLATE_REGISTRY[TemplateType.VENDOR_CONTACTS] = (VENDOR_CONTACTS_COLUMNS, VENDOR_CONTACTS_EXAMPLES)
