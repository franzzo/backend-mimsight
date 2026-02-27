"""Validation logic for USAGE_DATA template rows."""

from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.usage_data import ValidatedUsageDataRow
from app.domains.ingestion.validators.base import (
    _LookupCache,
    _add_error,
    _build_lookup_cache,
    _parse_date,
    _parse_decimal,
)
from app.shared.enums import ConfidenceLevel, DataSource, UsageType

_VALID_USAGE_TYPES = frozenset(e.value for e in UsageType)
_VALID_DATA_SOURCES = frozenset(e.value for e in DataSource)
_VALID_CONFIDENCE_LEVELS = frozenset(e.value for e in ConfidenceLevel)


def _validate_usage_data_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
) -> ValidatedUsageDataRow | None:
    """Validate a single usage data row."""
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
                       f"Existing product for vendor", product_name,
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

    # usage_type (required, enum)
    usage_type = row.get("usage_type", "").strip().upper()
    if not usage_type:
        _add_error(errors, row_number, "usage_type", "REQUIRED",
                   f"One of: {', '.join(sorted(_VALID_USAGE_TYPES))}", "",
                   "usage_type is required")
    elif usage_type not in _VALID_USAGE_TYPES:
        _add_error(errors, row_number, "usage_type", "VALIDATION",
                   f"One of: {', '.join(sorted(_VALID_USAGE_TYPES))}", usage_type,
                   f"Invalid usage_type: '{usage_type}'")
    else:
        validated["usage_type"] = usage_type

    # usage_value (required, decimal)
    value_str = row.get("usage_value", "").strip()
    if not value_str:
        _add_error(errors, row_number, "usage_value", "REQUIRED",
                   "Decimal number", "", "usage_value is required")
    else:
        value = _parse_decimal(value_str)
        if value is None:
            _add_error(errors, row_number, "usage_value", "FORMAT",
                       "Decimal number", value_str, f"Invalid decimal: '{value_str}'")
        else:
            validated["usage_value"] = str(value)

    # data_source (required, enum)
    data_source = row.get("data_source", "").strip().upper()
    if not data_source:
        _add_error(errors, row_number, "data_source", "REQUIRED",
                   f"One of: {', '.join(sorted(_VALID_DATA_SOURCES))}", "",
                   "data_source is required")
    elif data_source not in _VALID_DATA_SOURCES:
        _add_error(errors, row_number, "data_source", "VALIDATION",
                   f"One of: {', '.join(sorted(_VALID_DATA_SOURCES))}", data_source,
                   f"Invalid data_source: '{data_source}'")
    else:
        validated["data_source"] = data_source

    # licensed_capacity (optional, decimal)
    cap_str = row.get("licensed_capacity", "").strip()
    if cap_str:
        cap = _parse_decimal(cap_str)
        if cap is None:
            _add_error(errors, row_number, "licensed_capacity", "FORMAT",
                       "Decimal number", cap_str, f"Invalid decimal: '{cap_str}'")
        else:
            validated["licensed_capacity"] = str(cap)
    else:
        validated["licensed_capacity"] = None

    # confidence_level (optional, enum, defaults to MEDIUM)
    conf = row.get("confidence_level", "").strip().upper()
    if conf:
        if conf not in _VALID_CONFIDENCE_LEVELS:
            _add_error(errors, row_number, "confidence_level", "VALIDATION",
                       f"One of: {', '.join(sorted(_VALID_CONFIDENCE_LEVELS))}", conf,
                       f"Invalid confidence_level: '{conf}'")
        else:
            validated["confidence_level"] = conf
    else:
        validated["confidence_level"] = ConfidenceLevel.MEDIUM.value

    # notes (optional)
    validated["notes"] = row.get("notes", "").strip() or None

    # confidence_reason (optional, max 500 characters)
    confidence_reason = row.get("confidence_reason", "").strip()
    if confidence_reason:
        if len(confidence_reason) > 500:
            _add_error(errors, row_number, "confidence_reason", "VALIDATION",
                       "Max 500 characters", confidence_reason[:50] + "...",
                       f"confidence_reason exceeds 500 characters (got {len(confidence_reason)})")
        else:
            validated["confidence_reason"] = confidence_reason
    else:
        validated["confidence_reason"] = None

    if len(errors) > row_errors_before:
        return None
    return ValidatedUsageDataRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_usage_data_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedUsageDataRow], list[dict]]:
    """Validate all usage data rows."""
    cache = await _build_lookup_cache(session)
    validated_rows: list[ValidatedUsageDataRow] = []
    errors: list[dict] = []
    for idx, row in enumerate(rows):
        result = _validate_usage_data_row(row, idx + 1, cache, errors)
        if result is not None:
            validated_rows.append(result)
    return validated_rows, errors
