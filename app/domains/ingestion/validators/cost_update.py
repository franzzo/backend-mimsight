"""Validation logic for COST_UPDATE template rows."""

from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.cost_update import ValidatedCostUpdateRow
from app.domains.ingestion.validators.base import (
    VALID_CURRENCY_CODES,
    _LookupCache,
    _add_error,
    _build_lookup_cache,
    _parse_date,
    _parse_decimal,
)
from app.shared.enums import CostChangeReason

_VALID_CHANGE_REASONS = frozenset(e.value for e in CostChangeReason)


def _validate_cost_update_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
) -> ValidatedCostUpdateRow | None:
    """Validate a single cost update row."""
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}

    # vendor_name (required)
    vendor_name = row.get("vendor_name", "").strip()
    if not vendor_name:
        _add_error(errors, row_number, "vendor_name", "REQUIRED",
                   "Non-empty text", "", "vendor_name is required")
    else:
        vendor, suggestion = cache.find_vendor(vendor_name)
        if not vendor:
            hint = f" Did you mean '{suggestion}'?" if suggestion else ""
            _add_error(errors, row_number, "vendor_name", "REFERENTIAL_INTEGRITY",
                       "Existing vendor name or alias", vendor_name,
                       f"Vendor '{vendor_name}' not found.{hint}")
        else:
            validated["vendor_name"] = vendor.vendor_name
            validated["vendor_id"] = str(vendor.vendor_id)

    # product_name (required)
    product_name = row.get("product_name", "").strip()
    if not product_name:
        _add_error(errors, row_number, "product_name", "REQUIRED",
                   "Non-empty text", "", "product_name is required")
    elif "vendor_id" in validated:
        product = cache.find_product(UUID(validated["vendor_id"]), product_name)
        if not product:
            _add_error(errors, row_number, "product_name", "REFERENTIAL_INTEGRITY",
                       "Existing product for vendor", product_name,
                       f"Product '{product_name}' not found")
        else:
            validated["product_name"] = product.product_name
            validated["product_id"] = str(product.product_id)

    # business_unit_name (required)
    bu_name = row.get("business_unit_name", "").strip()
    if not bu_name:
        _add_error(errors, row_number, "business_unit_name", "REQUIRED",
                   "Non-empty text", "", "business_unit_name is required")
    else:
        bu = cache.find_business_unit(bu_name)
        if not bu:
            _add_error(errors, row_number, "business_unit_name", "REFERENTIAL_INTEGRITY",
                       "Existing business unit name", bu_name,
                       f"Business unit '{bu_name}' not found")
        else:
            validated["business_unit_name"] = bu.unit_name
            validated["business_unit_id"] = str(bu.business_unit_id)

    # period_start (required)
    start_str = row.get("period_start", "").strip()
    start_date: date | None = None
    if not start_str:
        _add_error(errors, row_number, "period_start", "REQUIRED",
                   "ISO 8601 date (YYYY-MM-DD)", "", "period_start is required")
    else:
        start_date = _parse_date(start_str)
        if not start_date:
            _add_error(errors, row_number, "period_start", "FORMAT",
                       "ISO 8601 date (YYYY-MM-DD)", start_str,
                       f"Invalid date format: '{start_str}'")
        else:
            validated["period_start"] = start_date.isoformat()

    # period_end (required)
    end_str = row.get("period_end", "").strip()
    end_date: date | None = None
    if not end_str:
        _add_error(errors, row_number, "period_end", "REQUIRED",
                   "ISO 8601 date (YYYY-MM-DD)", "", "period_end is required")
    else:
        end_date = _parse_date(end_str)
        if not end_date:
            _add_error(errors, row_number, "period_end", "FORMAT",
                       "ISO 8601 date (YYYY-MM-DD)", end_str,
                       f"Invalid date format: '{end_str}'")
        else:
            validated["period_end"] = end_date.isoformat()

    if start_date and end_date and end_date <= start_date:
        _add_error(errors, row_number, "period_end", "BUSINESS_RULE",
                   "After period_start", end_str,
                   "period_end must be after period_start")

    # annual_cost (required)
    cost_str = row.get("annual_cost", "").strip()
    if not cost_str:
        _add_error(errors, row_number, "annual_cost", "REQUIRED",
                   "Decimal > 0", "", "annual_cost is required")
    else:
        cost = _parse_decimal(cost_str)
        if cost is None:
            _add_error(errors, row_number, "annual_cost", "FORMAT",
                       "Decimal number", cost_str, f"Invalid decimal: '{cost_str}'")
        elif cost <= 0:
            _add_error(errors, row_number, "annual_cost", "BUSINESS_RULE",
                       "Decimal > 0", cost_str, "annual_cost must be greater than 0")
        else:
            validated["annual_cost"] = str(cost)

    # currency_code (required)
    currency = row.get("currency_code", "").strip().upper()
    if not currency:
        _add_error(errors, row_number, "currency_code", "REQUIRED",
                   "ISO 4217 code", "", "currency_code is required")
    elif currency not in VALID_CURRENCY_CODES:
        _add_error(errors, row_number, "currency_code", "VALIDATION",
                   "Valid ISO 4217 code (e.g. USD, EUR, GBP)", currency,
                   f"Invalid currency code: '{currency}'")
    else:
        validated["currency_code"] = currency

    # change_reason (optional, enum)
    reason = row.get("change_reason", "").strip().upper()
    if reason:
        if reason not in _VALID_CHANGE_REASONS:
            _add_error(errors, row_number, "change_reason", "VALIDATION",
                       f"One of: {', '.join(sorted(_VALID_CHANGE_REASONS))}", reason,
                       f"Invalid change_reason: '{reason}'")
        else:
            validated["change_reason"] = reason
    else:
        validated["change_reason"] = None

    # notes (optional)
    validated["notes"] = row.get("notes", "").strip() or None

    if len(errors) > row_errors_before:
        return None
    return ValidatedCostUpdateRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_cost_update_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedCostUpdateRow], list[dict]]:
    """Validate all cost update rows."""
    cache = await _build_lookup_cache(session)
    validated_rows: list[ValidatedCostUpdateRow] = []
    errors: list[dict] = []
    for idx, row in enumerate(rows):
        result = _validate_cost_update_row(row, idx + 1, cache, errors)
        if result is not None:
            validated_rows.append(result)
    return validated_rows, errors
