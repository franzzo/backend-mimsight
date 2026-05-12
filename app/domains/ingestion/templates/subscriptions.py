"""Column definitions and examples for the SUBSCRIPTIONS template."""

from app.domains.ingestion.templates.base import TAXONOMY_TEMPLATE_FACTORIES, ColumnDef
from app.shared.enums import CostAllocationMethod, OwnershipRole, PaymentFrequency, TemplateType


def _build_subscriptions_columns(
    valid_taxonomy: dict[str, list[str]],
) -> list[ColumnDef]:
    """Build SUBSCRIPTIONS column definitions using live taxonomy values from DB.

    Only regulatory_relevance is taxonomy-driven; all other enum-backed columns
    continue to use Python enums (they are not DB-managed taxonomy).
    """
    regulatory_relevance_codes = valid_taxonomy.get("regulatory_relevance_codes", [])

    return [
        ColumnDef(
            "vendor_name", True, "text",
            "Must match an existing vendor name or alias",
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
            "contract_start_date", True, "date",
            "ISO 8601 (YYYY-MM-DD)",
            label="Contract Start Date",
        ),
        ColumnDef(
            "contract_end_date", True, "date",
            "ISO 8601 (YYYY-MM-DD), must be after start_date",
            label="Contract End Date",
        ),
        ColumnDef(
            "annual_cost", True, "decimal",
            "Must be > 0",
            label="Annual Cost",
        ),
        ColumnDef(
            "currency_code", True, "text",
            "ISO 4217 (e.g. USD, EUR, GBP)",
            label="Currency",
        ),
        ColumnDef(
            "licensed_seats", False, "integer",
            "Must be > 0 if provided",
            label="Licensed Seats",
        ),
        ColumnDef(
            "internal_owner_email", False, "email",
            "Must match an existing user account",
            label="Owner Email",
        ),
        ColumnDef(
            "auto_renewal", False, "boolean",
            "TRUE/FALSE/YES/NO",
            label="Auto-Renewal",
        ),
        ColumnDef(
            "notice_period_days", False, "integer",
            "Must be > 0 and < contract duration",
            label="Notice Period (Days)",
        ),
        ColumnDef(
            "commodity_focus", False, "text",
            "Comma-separated list",
            label="Commodity Focus",
        ),
        ColumnDef(
            "contract_reference", False, "text",
            "Internal PO or contract reference number",
            label="Contract Reference",
        ),
        ColumnDef(
            "payment_frequency", False, "text",
            ", ".join(e.value for e in PaymentFrequency),
            label="Payment Frequency",
            enum_values=tuple(e.value for e in PaymentFrequency),
        ),
        ColumnDef(
            "auto_renewal_term_months", False, "integer",
            "Renewal term length in months if auto-renewal is active",
            label="Auto-Renewal Term (Months)",
        ),
        ColumnDef(
            "contract_notes", False, "text",
            "Internal notes about this contract",
            label="Contract Notes",
        ),
        ColumnDef(
            "cost_allocation_method", False, "text",
            ", ".join(e.value for e in CostAllocationMethod) + " (default: DIRECT)",
            label="Cost Allocation Method",
            enum_values=tuple(e.value for e in CostAllocationMethod),
        ),
        ColumnDef(
            "business_justification", False, "text",
            "Business reason for this subscription",
            label="Business Justification",
        ),
        ColumnDef(
            "backup_owner_email", False, "email",
            "Must match an existing user account",
            label="Backup Owner Email",
        ),
        ColumnDef(
            "ownership_role", False, "text",
            ", ".join(e.value for e in OwnershipRole) + " (default: RESPONSIBLE)",
            label="Ownership Role",
            enum_values=tuple(e.value for e in OwnershipRole),
        ),
        ColumnDef(
            "regulatory_relevance", False, "text",
            ", ".join(regulatory_relevance_codes),
            label="Regulatory Relevance",
            enum_values=tuple(regulatory_relevance_codes),
        ),
    ]


SUBSCRIPTIONS_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "business_unit_name": "Trading Desk",
        "contract_start_date": "2024-01-01",
        "contract_end_date": "2024-12-31",
        "annual_cost": "50000.00",
        "currency_code": "USD",
        "licensed_seats": "10",
        "internal_owner_email": "john.doe@example.com",
        "auto_renewal": "TRUE",
        "notice_period_days": "90",
        "commodity_focus": "Crude Oil, Natural Gas",
        "contract_reference": "PO-2024-001",
        "payment_frequency": "ANNUAL",
        "auto_renewal_term_months": "12",
        "contract_notes": "Negotiated 5% discount on renewal",
        "cost_allocation_method": "DIRECT",
        "business_justification": "Primary trading data source for all desks",
        "backup_owner_email": "",
        "ownership_role": "RESPONSIBLE",
        "regulatory_relevance": "",
    },
    {
        "vendor_name": "Refinitiv",
        "product_name": "Eikon",
        "business_unit_name": "Research",
        "contract_start_date": "2024-03-01",
        "contract_end_date": "2025-02-28",
        "annual_cost": "35000.00",
        "currency_code": "EUR",
        "licensed_seats": "5",
        "internal_owner_email": "",
        "auto_renewal": "FALSE",
        "notice_period_days": "",
        "commodity_focus": "Metals, Agriculture",
        "contract_reference": "",
        "payment_frequency": "QUARTERLY",
        "auto_renewal_term_months": "",
        "contract_notes": "",
        "cost_allocation_method": "",
        "business_justification": "",
        "backup_owner_email": "",
        "ownership_role": "",
        "regulatory_relevance": "MIFID_II",
    },
]


def _subscriptions_factory(
    valid_taxonomy: dict[str, list[str]],
) -> tuple[list[ColumnDef], list[dict[str, str]]]:
    return _build_subscriptions_columns(valid_taxonomy), SUBSCRIPTIONS_EXAMPLES


TAXONOMY_TEMPLATE_FACTORIES[TemplateType.SUBSCRIPTIONS] = _subscriptions_factory
