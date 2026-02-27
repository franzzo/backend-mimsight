"""Column definitions and examples for the VENDOR_NOTES template."""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import TemplateType, VendorNoteType

VENDOR_NOTES_COLUMNS: list[ColumnDef] = [
    ColumnDef(
        "vendor_name", True, "text",
        "Must match an existing vendor",
        label="Vendor Name",
    ),
    ColumnDef(
        "note_type", True, "text",
        ", ".join(e.value for e in VendorNoteType),
        label="Note Type",
        enum_values=tuple(e.value for e in VendorNoteType),
    ),
    ColumnDef(
        "note_content", True, "text",
        "Note content",
        label="Note Content",
    ),
]

VENDOR_NOTES_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "note_type": "RELATIONSHIP_QUALITY",
        "note_content": "Strong relationship with account manager. Responsive to support requests.",
    },
]

TEMPLATE_REGISTRY[TemplateType.VENDOR_NOTES] = (VENDOR_NOTES_COLUMNS, VENDOR_NOTES_EXAMPLES)
