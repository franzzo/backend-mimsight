"""Column definitions and examples for the SUBSCRIPTION_DEPENDENCIES template.

Per ingestion CLAUDE.md rule #4: never hardcode enum values in ColumnDef descriptions.
dependency_type and criticality are DB-backed taxonomy — values loaded at template build time
in TAXONOMY_TEMPLATE_FACTORIES (see dispatch.py / service.py template building).

NOTE: This template is registered in TEMPLATE_REGISTRY (not TAXONOMY_TEMPLATE_FACTORIES)
because it does not use the live-taxonomy column factory pattern. The column descriptions
for dependency_type and criticality use a placeholder that is populated at validation time
(validator loads valid codes from DB). Column labels serve as guidance; validators enforce.
"""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import TemplateType

SUBSCRIPTION_DEPENDENCIES_COLUMNS: list[ColumnDef] = [
    # ── Required columns ──────────────────────────────────────────────────────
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
        "Business unit of the subscription",
        label="Business Unit",
    ),
    ColumnDef(
        "dependency_type", True, "text",
        "Valid dependency type code (see /taxonomy/dependency-types for current values)",
        label="Dependency Type",
    ),
    ColumnDef(
        "criticality", True, "text",
        "Valid criticality code (see /taxonomy/criticalities for current values)",
        label="Criticality",
    ),
    ColumnDef(
        "dependent_process", True, "text",
        "Description of the business process",
        label="Dependent Process",
    ),
    ColumnDef(
        "last_assessed_date", True, "date",
        "ISO 8601 (YYYY-MM-DD)",
        label="Last Assessed Date",
    ),
    ColumnDef(
        "assessed_by_email", True, "email",
        "Must match an existing user — hard error if not found",
        label="Assessed By Email",
    ),
    # ── Optional columns ──────────────────────────────────────────────────────
    ColumnDef(
        "dependent_business_unit", False, "text",
        "BU that owns the dependent process (name lookup)",
        label="Dependent Business Unit",
    ),
    ColumnDef(
        "switchover_time_days", False, "integer",
        "Estimated days to switch to alternative (> 0)",
        label="Switchover Time (Days)",
    ),
    ColumnDef(
        "switchover_cost_estimate", False, "decimal",
        # NOTE: no currency_code column — value assumed to be in tenant default
        # currency. A currency_code column will be added in a future phase.
        "Estimated cost to switch (> 0). Value assumed to be in tenant default currency.",
        label="Switchover Cost Estimate",
    ),
    ColumnDef(
        "alternative_vendor", False, "text",
        "Vendor name of alternative product (if any)",
        label="Alternative Vendor",
    ),
    ColumnDef(
        "alternative_product", False, "text",
        "Product name of alternative",
        label="Alternative Product",
    ),
    ColumnDef(
        "regulatory_reference", False, "text",
        "Regulatory rule or reference number",
        label="Regulatory Reference",
    ),
    ColumnDef(
        "notes", False, "text",
        "Additional context",
        label="Notes",
    ),
]

SUBSCRIPTION_DEPENDENCIES_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "business_unit_name": "Trading Desk",
        "dependency_type": "PRICING_BENCHMARK",
        "criticality": "MISSION_CRITICAL",
        "dependent_process": "Daily crude oil price benchmarking for settlement",
        "last_assessed_date": "2024-01-15",
        "assessed_by_email": "john.smith@example.com",
        "dependent_business_unit": "Trading Desk",
        "switchover_time_days": "90",
        "switchover_cost_estimate": "50000.00",
        "alternative_vendor": "Refinitiv",
        "alternative_product": "Eikon",
        "regulatory_reference": "",
        "notes": "Critical for daily settlement pricing",
    },
    {
        "vendor_name": "Refinitiv",
        "product_name": "Eikon",
        "business_unit_name": "Research",
        "dependency_type": "REGULATORY_REQUIREMENT",
        "criticality": "IMPORTANT",
        "dependent_process": "MiFID II pre-trade transparency reporting",
        "last_assessed_date": "2024-06-01",
        "assessed_by_email": "alice.jones@example.com",
        "dependent_business_unit": "",
        "switchover_time_days": "",
        "switchover_cost_estimate": "",
        "alternative_vendor": "",
        "alternative_product": "",
        "regulatory_reference": "MiFID II Article 14",
        "notes": "",
    },
]

TEMPLATE_REGISTRY[TemplateType.SUBSCRIPTION_DEPENDENCIES] = (
    SUBSCRIPTION_DEPENDENCIES_COLUMNS,
    SUBSCRIPTION_DEPENDENCIES_EXAMPLES,
)
