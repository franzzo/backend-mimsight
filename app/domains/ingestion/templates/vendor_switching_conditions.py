"""Column definitions and examples for the VENDOR_SWITCHING_CONDITIONS template.

This template upserts VendorSwitchingDifficultyCondition records in the shared
`vendor_switching_difficulty_conditions` table. One row per vendor + usage_context
combination. Unlike all other ingestion templates, this writes to a non-tenant-scoped
shared table. Loading requires PLATFORM_ADMIN role.
"""

from app.domains.ingestion.templates.base import TAXONOMY_TEMPLATE_FACTORIES, ColumnDef
from app.shared.enums import SwitchingDifficulty, TemplateType


def _build_vendor_switching_conditions_columns(
    valid_taxonomy: dict[str, list[str]],
) -> list[ColumnDef]:
    """Build VENDOR_SWITCHING_CONDITIONS column definitions using live taxonomy values from DB."""
    usage_contexts = valid_taxonomy.get("usage_contexts", [])
    switching_difficulty_values = [e.value for e in SwitchingDifficulty]

    return [
        ColumnDef(
            "vendor_name", True, "text",
            "Must match an existing vendor in the vendor catalog",
            label="Vendor Name",
        ),
        ColumnDef(
            "usage_context", True, "text",
            ", ".join(usage_contexts),
            label="Usage Context",
            enum_values=tuple(usage_contexts),
        ),
        ColumnDef(
            "switching_difficulty", True, "text",
            ", ".join(switching_difficulty_values),
            label="Switching Difficulty",
            enum_values=tuple(switching_difficulty_values),
        ),
        ColumnDef(
            "context_notes", False, "text",
            "Free-text explanation of what drives this difficulty level in this usage context",
            label="Context Notes",
        ),
    ]


VENDOR_SWITCHING_CONDITIONS_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "IIR",
        "usage_context": "EMBEDDED_IN_SYSTEM",
        "switching_difficulty": "VERY_HIGH",
        "context_notes": (
            "Wired into supply-chain tracking systems; replacing requires "
            "renegotiating data feed contracts with counterparties"
        ),
    },
    {
        "vendor_name": "IIR",
        "usage_context": "RESEARCH_ONLY",
        "switching_difficulty": "MEDIUM",
        "context_notes": (
            "Analyst desktop access only; substitutable with ICIS or Wood Mackenzie "
            "refinery intelligence"
        ),
    },
]


def _vendor_switching_conditions_factory(
    valid_taxonomy: dict[str, list[str]],
) -> tuple[list[ColumnDef], list[dict[str, str]]]:
    return _build_vendor_switching_conditions_columns(valid_taxonomy), VENDOR_SWITCHING_CONDITIONS_EXAMPLES


TAXONOMY_TEMPLATE_FACTORIES[TemplateType.VENDOR_SWITCHING_CONDITIONS] = _vendor_switching_conditions_factory
