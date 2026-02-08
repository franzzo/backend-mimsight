"""CSV template definitions for each TemplateType (R-ING-01).

Each template defines column headers, metadata, and example rows.
"""

import csv
import io
from dataclasses import dataclass

from app.shared.enums import TemplateType


@dataclass(frozen=True)
class ColumnDef:
    name: str
    required: bool
    data_type: str  # text, date, decimal, integer, boolean, email
    description: str


# ─── Subscription Template (R-ING-01) ───────────────────────────────────────

SUBSCRIPTIONS_COLUMNS: list[ColumnDef] = [
    ColumnDef("vendor_name", True, "text", "Must match an existing vendor name or alias"),
    ColumnDef("product_name", True, "text", "Must match an existing vendor product"),
    ColumnDef("business_unit_name", True, "text", "Must match an existing business unit"),
    ColumnDef("contract_start_date", True, "date", "ISO 8601 (YYYY-MM-DD)"),
    ColumnDef("contract_end_date", True, "date", "ISO 8601 (YYYY-MM-DD), must be after start_date"),
    ColumnDef("annual_cost", True, "decimal", "Must be > 0"),
    ColumnDef("currency_code", True, "text", "ISO 4217 (e.g. USD, EUR, GBP)"),
    ColumnDef("licensed_seats", False, "integer", "Must be > 0 if provided"),
    ColumnDef("internal_owner_email", False, "email", "Must match an existing user account"),
    ColumnDef("auto_renewal", False, "boolean", "TRUE/FALSE/YES/NO"),
    ColumnDef("notice_period_days", False, "integer", "Must be > 0 and < contract duration"),
    ColumnDef("commodity_focus", False, "text", "Comma-separated list"),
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
    },
]


# ─── Usage Data Template ─────────────────────────────────────────────────────

USAGE_DATA_COLUMNS: list[ColumnDef] = [
    ColumnDef("vendor_name", True, "text", "Must match an existing vendor"),
    ColumnDef("product_name", True, "text", "Must match an existing vendor product"),
    ColumnDef("business_unit_name", True, "text", "Must match an existing business unit"),
    ColumnDef("period_start", True, "date", "ISO 8601 (YYYY-MM-DD)"),
    ColumnDef("period_end", True, "date", "ISO 8601 (YYYY-MM-DD)"),
    ColumnDef(
        "usage_type", True, "text",
        "LOGIN_COUNT, ACTIVE_USERS, API_CALLS, DATA_DOWNLOADS, "
        "SESSION_HOURS, PAGE_VIEWS, REPORT_DOWNLOADS",
    ),
    ColumnDef("usage_value", True, "decimal", "Numeric usage value"),
    ColumnDef("licensed_capacity", False, "decimal", "Licensed capacity (e.g. total seats)"),
    ColumnDef(
        "data_source", True, "text",
        "CLIENT_PROVIDED, VENDOR_REPORT, SELF_REPORTED, ESTIMATED",
    ),
    ColumnDef("confidence_level", False, "text", "HIGH, MEDIUM, LOW (defaults to MEDIUM)"),
    ColumnDef("notes", False, "text", "Additional context"),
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


# ─── Vendor Notes Template ───────────────────────────────────────────────────

VENDOR_NOTES_COLUMNS: list[ColumnDef] = [
    ColumnDef("vendor_name", True, "text", "Must match an existing vendor"),
    ColumnDef(
        "note_type", True, "text",
        "RELATIONSHIP_QUALITY, NEGOTIATION_HISTORY, INTERNAL_RATING, GENERAL",
    ),
    ColumnDef("note_content", True, "text", "Note content"),
]

VENDOR_NOTES_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "note_type": "RELATIONSHIP_QUALITY",
        "note_content": "Strong relationship with account manager. Responsive to support requests.",
    },
]


# ─── Cost Update Template ────────────────────────────────────────────────────

COST_UPDATE_COLUMNS: list[ColumnDef] = [
    ColumnDef("vendor_name", True, "text", "Must match an existing vendor"),
    ColumnDef("product_name", True, "text", "Must match an existing vendor product"),
    ColumnDef("business_unit_name", True, "text", "Must match an existing business unit"),
    ColumnDef("period_start", True, "date", "ISO 8601 (YYYY-MM-DD)"),
    ColumnDef("period_end", True, "date", "ISO 8601 (YYYY-MM-DD)"),
    ColumnDef("annual_cost", True, "decimal", "New annual cost"),
    ColumnDef("currency_code", True, "text", "ISO 4217 code"),
    ColumnDef(
        "change_reason", False, "text",
        "NEW, RENEWAL, RENEGOTIATION, ESCALATION, SEAT_CHANGE, SCOPE_CHANGE",
    ),
    ColumnDef("notes", False, "text", "Additional context"),
]

COST_UPDATE_EXAMPLES: list[dict[str, str]] = [
    {
        "vendor_name": "Bloomberg",
        "product_name": "Bloomberg Terminal",
        "business_unit_name": "Trading Desk",
        "period_start": "2025-01-01",
        "period_end": "2025-12-31",
        "annual_cost": "55000.00",
        "currency_code": "USD",
        "change_reason": "RENEWAL",
        "notes": "Annual renewal with 10% escalation",
    },
]


# ─── Template Registry ────────────────────────────────────────────────────────

TEMPLATE_REGISTRY: dict[TemplateType, tuple[list[ColumnDef], list[dict[str, str]]]] = {
    TemplateType.SUBSCRIPTIONS: (SUBSCRIPTIONS_COLUMNS, SUBSCRIPTIONS_EXAMPLES),
    TemplateType.USAGE_DATA: (USAGE_DATA_COLUMNS, USAGE_DATA_EXAMPLES),
    TemplateType.VENDOR_NOTES: (VENDOR_NOTES_COLUMNS, VENDOR_NOTES_EXAMPLES),
    TemplateType.COST_UPDATE: (COST_UPDATE_COLUMNS, COST_UPDATE_EXAMPLES),
}


def generate_template_csv(template_type: TemplateType) -> str:
    """Generate a CSV string with headers, column descriptions, and example rows.

    First row after headers contains descriptions explaining valid values
    (prefixed with # to indicate it's a comment row that should be deleted
    before uploading).
    """
    columns, examples = TEMPLATE_REGISTRY[template_type]
    output = io.StringIO()
    fieldnames = [c.name for c in columns]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()

    # Description row with valid value hints
    desc_row = {}
    for col in columns:
        required = "REQUIRED" if col.required else "optional"
        desc_row[col.name] = f"# [{required}] {col.description}"
    writer.writerow(desc_row)

    for example in examples:
        writer.writerow(example)
    return output.getvalue()


def get_template_headers(template_type: TemplateType) -> list[str]:
    """Return column names for a template type."""
    columns, _ = TEMPLATE_REGISTRY[template_type]
    return [c.name for c in columns]


def get_required_columns(template_type: TemplateType) -> set[str]:
    """Return the set of required column names."""
    columns, _ = TEMPLATE_REGISTRY[template_type]
    return {c.name for c in columns if c.required}


def get_column_defs(template_type: TemplateType) -> list[ColumnDef]:
    """Return column definitions for a template type."""
    columns, _ = TEMPLATE_REGISTRY[template_type]
    return columns
