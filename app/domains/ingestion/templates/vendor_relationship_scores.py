"""Column definitions and examples for the VENDOR_RELATIONSHIP_SCORES template."""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import StrategicImportance, TemplateType

VENDOR_RELATIONSHIP_SCORES_COLUMNS: list[ColumnDef] = [
    ColumnDef(
        "vendor_name", True, "text",
        "Must match an existing vendor",
        label="Vendor Name",
    ),
    ColumnDef(
        "assessment_date", True, "date",
        "ISO 8601 (YYYY-MM-DD)",
        label="Assessment Date",
    ),
    ColumnDef(
        "assessed_by_email", True, "email",
        "Must match an existing user account",
        label="Assessed By Email",
    ),
    ColumnDef(
        "overall_score", True, "integer",
        "1-5",
        label="Overall Score",
    ),
    ColumnDef(
        "responsiveness_score", True, "integer",
        "1-5",
        label="Responsiveness Score",
    ),
    ColumnDef(
        "flexibility_score", True, "integer",
        "1-5",
        label="Flexibility Score",
    ),
    ColumnDef(
        "product_quality_score", True, "integer",
        "1-5",
        label="Product Quality Score",
    ),
    ColumnDef(
        "value_for_money_score", True, "integer",
        "1-5",
        label="Value For Money Score",
    ),
    ColumnDef(
        "strategic_importance", True, "text",
        ", ".join(e.value for e in StrategicImportance),
        label="Strategic Importance",
        enum_values=tuple(e.value for e in StrategicImportance),
    ),
    ColumnDef(
        "notes", False, "text",
        "Assessment notes",
        label="Notes",
    ),
]

VENDOR_RELATIONSHIP_SCORES_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "assessment_date": "2025-01-15",
        "assessed_by_email": "alice.jones@example.com",
        "overall_score": "4",
        "responsiveness_score": "5",
        "flexibility_score": "3",
        "product_quality_score": "4",
        "value_for_money_score": "3",
        "strategic_importance": "CRITICAL",
        "notes": "Strong responsiveness; pricing could be improved",
    },
    {
        "vendor_name": "Refinitiv",
        "assessment_date": "2025-01-15",
        "assessed_by_email": "bob.smith@example.com",
        "overall_score": "3",
        "responsiveness_score": "3",
        "flexibility_score": "4",
        "product_quality_score": "3",
        "value_for_money_score": "4",
        "strategic_importance": "IMPORTANT",
        "notes": "",
    },
]

TEMPLATE_REGISTRY[TemplateType.VENDOR_RELATIONSHIP_SCORES] = (
    VENDOR_RELATIONSHIP_SCORES_COLUMNS,
    VENDOR_RELATIONSHIP_SCORES_EXAMPLES,
)
