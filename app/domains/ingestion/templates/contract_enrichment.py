"""Column definitions and examples for the CONTRACT_ENRICHMENT template."""

from app.domains.ingestion.templates.base import TEMPLATE_REGISTRY, ColumnDef
from app.shared.enums import ClauseType, EscalationType, RenewalRelevance, TemplateType

CONTRACT_ENRICHMENT_COLUMNS: list[ColumnDef] = [
    # ── Required for ALL rows ─────────────────────────────────────────────────
    ColumnDef(
        "enrichment_type", True, "text",
        "CLAUSE or ESCALATION_TERM",
        label="Enrichment Type",
        enum_values=("CLAUSE", "ESCALATION_TERM"),
    ),
    ColumnDef(
        "vendor_name", True, "text",
        "Must match an existing vendor",
        label="Vendor Name",
    ),
    ColumnDef(
        "contract_lookup", True, "text",
        "Either the contract_reference value, OR start and end dates in format "
        "YYYY-MM-DD|YYYY-MM-DD (pipe-separated). Example: '2024-01-01|2025-12-31'",
        label="Contract Lookup",
    ),
    # ── CLAUSE fields ─────────────────────────────────────────────────────────
    ColumnDef(
        "clause_type", False, "text",
        ", ".join(e.value for e in ClauseType) + " (required for CLAUSE rows)",
        label="Clause Type",
        enum_values=tuple(e.value for e in ClauseType),
    ),
    ColumnDef(
        "clause_summary", False, "text",
        "Summary of the clause (required for CLAUSE rows)",
        label="Clause Summary",
    ),
    ColumnDef(
        "is_favorable", False, "boolean",
        "TRUE/FALSE — whether clause favours the tenant",
        label="Is Favorable",
    ),
    ColumnDef(
        "renewal_relevance", False, "text",
        ", ".join(e.value for e in RenewalRelevance) + " (default: INFORMATIONAL)",
        label="Renewal Relevance",
        enum_values=tuple(e.value for e in RenewalRelevance),
    ),
    ColumnDef(
        "source_reference", False, "text",
        "Document reference or page number",
        label="Source Reference",
    ),
    # ── ESCALATION_TERM fields ────────────────────────────────────────────────
    ColumnDef(
        "escalation_type", False, "text",
        ", ".join(e.value for e in EscalationType) + " (required for ESCALATION_TERM rows)",
        label="Escalation Type",
        enum_values=tuple(e.value for e in EscalationType),
    ),
    ColumnDef(
        "fixed_rate_pct", False, "decimal",
        "Fixed escalation % (for FIXED_PERCENTAGE type)",
        label="Fixed Rate %",
    ),
    ColumnDef(
        "cpi_spread_pct", False, "decimal",
        "Spread above CPI (for CPI_PLUS)",
        label="CPI Spread %",
    ),
    ColumnDef(
        "cap_pct", False, "decimal",
        "Maximum cap % for escalation",
        label="Cap %",
    ),
    ColumnDef(
        "floor_pct", False, "decimal",
        "Minimum floor %",
        label="Floor %",
    ),
    ColumnDef(
        "applies_from_year", False, "integer",
        "Contract year escalation starts (default: 1)",
        label="Applies From Year",
    ),
    ColumnDef(
        "applies_until_year", False, "integer",
        "Contract year escalation ends (optional)",
        label="Applies Until Year",
    ),
    ColumnDef(
        "notes", False, "text",
        "Additional context",
        label="Notes",
    ),
]

CONTRACT_ENRICHMENT_EXAMPLES: list[dict[str, str]] = [
    {
        "enrichment_type": "CLAUSE",
        "vendor_name": "Bloomberg",
        "contract_lookup": "BLG-2024-001",
        "clause_type": "MFN",
        "clause_summary": "Most favoured nation clause — vendor must offer us pricing no worse than best comparable client.",
        "is_favorable": "TRUE",
        "renewal_relevance": "CRITICAL",
        "source_reference": "Section 7.3, Page 14",
        "escalation_type": "",
        "fixed_rate_pct": "",
        "cpi_spread_pct": "",
        "cap_pct": "",
        "floor_pct": "",
        "applies_from_year": "",
        "applies_until_year": "",
        "notes": "",
    },
    {
        "enrichment_type": "ESCALATION_TERM",
        "vendor_name": "Refinitiv",
        "contract_lookup": "2024-01-01|2025-12-31",
        "clause_type": "",
        "clause_summary": "",
        "is_favorable": "",
        "renewal_relevance": "",
        "source_reference": "",
        "escalation_type": "CPI_PLUS",
        "fixed_rate_pct": "",
        "cpi_spread_pct": "1.5",
        "cap_pct": "5.0",
        "floor_pct": "0.0",
        "applies_from_year": "2",
        "applies_until_year": "",
        "notes": "CPI + 1.5% capped at 5% starting from year 2",
    },
]

TEMPLATE_REGISTRY[TemplateType.CONTRACT_ENRICHMENT] = (
    CONTRACT_ENRICHMENT_COLUMNS,
    CONTRACT_ENRICHMENT_EXAMPLES,
)
