"""Validation logic for SUBSCRIPTIONS template rows."""

from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.subscriptions import ValidatedSubscriptionRow
from app.domains.ingestion.validators.base import (
    VALID_CURRENCY_CODES,
    _LookupCache,
    _add_error,
    _build_lookup_cache,
    _parse_bool,
    _parse_date,
    _parse_decimal,
    _parse_int,
)
from app.domains.taxonomy import repository as taxonomy_repo
from app.shared.enums import CostAllocationMethod, OwnershipRole, PaymentFrequency

_VALID_PAYMENT_FREQUENCIES = frozenset(e.value for e in PaymentFrequency)
_VALID_COST_ALLOCATION_METHODS = frozenset(e.value for e in CostAllocationMethod)
_VALID_OWNERSHIP_ROLES = frozenset(e.value for e in OwnershipRole)


def _validate_subscription_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
    valid_regulatory_relevance: frozenset[str] = frozenset(),
) -> ValidatedSubscriptionRow | None:
    """Validate a single subscription row.

    Returns ValidatedSubscriptionRow with resolved UUIDs if valid, None if invalid.
    """
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}

    # ── Required: vendor_name ────────────────────────────────────────────
    vendor_name = row.get("vendor_name", "").strip()
    if not vendor_name:
        _add_error(
            errors, row_number, "vendor_name", "REQUIRED",
            "Non-empty text", "", "vendor_name is required",
        )
    else:
        vendor, suggestion = cache.find_vendor(vendor_name)
        if not vendor:
            hint = f" Did you mean '{suggestion}'?" if suggestion else ""
            _add_error(
                errors, row_number, "vendor_name", "REFERENTIAL_INTEGRITY",
                "Existing vendor name or alias", vendor_name,
                f"Vendor '{vendor_name}' not found.{hint}",
            )
        else:
            validated["vendor_name"] = vendor.vendor_name
            validated["vendor_id"] = str(vendor.vendor_id)

    # ── Required: product_name ───────────────────────────────────────────
    product_name = row.get("product_name", "").strip()
    if not product_name:
        _add_error(
            errors, row_number, "product_name", "REQUIRED",
            "Non-empty text", "", "product_name is required",
        )
    elif "vendor_id" in validated:
        product = cache.find_product(UUID(validated["vendor_id"]), product_name)
        if not product:
            _add_error(
                errors, row_number, "product_name", "REFERENTIAL_INTEGRITY",
                f"Existing product for vendor '{vendor_name}'", product_name,
                f"Product '{product_name}' not found for vendor '{vendor_name}'",
            )
        else:
            validated["product_name"] = product.product_name
            validated["product_id"] = str(product.product_id)

    # ── Required: business_unit_name ─────────────────────────────────────
    bu_name = row.get("business_unit_name", "").strip()
    if not bu_name:
        _add_error(
            errors, row_number, "business_unit_name", "REQUIRED",
            "Non-empty text", "", "business_unit_name is required",
        )
    else:
        bu = cache.find_business_unit(bu_name)
        if not bu:
            _add_error(
                errors, row_number, "business_unit_name", "REFERENTIAL_INTEGRITY",
                "Existing business unit name", bu_name,
                f"Business unit '{bu_name}' not found",
            )
        else:
            validated["business_unit_name"] = bu.unit_name
            validated["business_unit_id"] = str(bu.business_unit_id)

    # ── Required: contract_start_date ────────────────────────────────────
    start_str = row.get("contract_start_date", "").strip()
    start_date: date | None = None
    if not start_str:
        _add_error(
            errors, row_number, "contract_start_date", "REQUIRED",
            "ISO 8601 date (YYYY-MM-DD)", "",
            "contract_start_date is required",
        )
    else:
        start_date = _parse_date(start_str)
        if not start_date:
            _add_error(
                errors, row_number, "contract_start_date", "FORMAT",
                "ISO 8601 date (YYYY-MM-DD)", start_str,
                f"Invalid date format: '{start_str}'",
            )
        else:
            # R-ING-01: must not be in the future > 1 year
            max_future = date.today() + timedelta(days=365)
            if start_date > max_future:
                _add_error(
                    errors, row_number, "contract_start_date", "BUSINESS_RULE",
                    "Not more than 1 year in the future", start_str,
                    f"contract_start_date ({start_str}) is more than 1 year "
                    f"in the future",
                )
            else:
                validated["contract_start_date"] = start_date.isoformat()

    # ── Required: contract_end_date ──────────────────────────────────────
    end_str = row.get("contract_end_date", "").strip()
    end_date: date | None = None
    if not end_str:
        _add_error(
            errors, row_number, "contract_end_date", "REQUIRED",
            "ISO 8601 date (YYYY-MM-DD)", "",
            "contract_end_date is required",
        )
    else:
        end_date = _parse_date(end_str)
        if not end_date:
            _add_error(
                errors, row_number, "contract_end_date", "FORMAT",
                "ISO 8601 date (YYYY-MM-DD)", end_str,
                f"Invalid date format: '{end_str}'",
            )
        else:
            validated["contract_end_date"] = end_date.isoformat()

    # Business rule: end > start
    if start_date and end_date and end_date <= start_date:
        _add_error(
            errors, row_number, "contract_end_date", "BUSINESS_RULE",
            "After contract_start_date", end_str,
            "contract_end_date must be after contract_start_date",
        )

    # ── Required: annual_cost ────────────────────────────────────────────
    cost_str = row.get("annual_cost", "").strip()
    if not cost_str:
        _add_error(
            errors, row_number, "annual_cost", "REQUIRED",
            "Decimal > 0", "", "annual_cost is required",
        )
    else:
        cost = _parse_decimal(cost_str)
        if cost is None:
            _add_error(
                errors, row_number, "annual_cost", "FORMAT",
                "Decimal number", cost_str,
                f"Invalid decimal: '{cost_str}'",
            )
        elif cost <= 0:
            _add_error(
                errors, row_number, "annual_cost", "BUSINESS_RULE",
                "Decimal > 0", cost_str,
                "annual_cost must be greater than 0",
            )
        else:
            validated["annual_cost"] = str(cost)

    # ── Required: currency_code ──────────────────────────────────────────
    currency = row.get("currency_code", "").strip().upper()
    if not currency:
        _add_error(
            errors, row_number, "currency_code", "REQUIRED",
            "ISO 4217 code", "", "currency_code is required",
        )
    elif currency not in VALID_CURRENCY_CODES:
        _add_error(
            errors, row_number, "currency_code", "VALIDATION",
            "Valid ISO 4217 code (e.g. USD, EUR, GBP)", currency,
            f"Invalid currency code: '{currency}'",
        )
    else:
        validated["currency_code"] = currency

    # ── Optional: licensed_seats ─────────────────────────────────────────
    seats_str = row.get("licensed_seats", "").strip()
    if seats_str:
        seats = _parse_int(seats_str)
        if seats is None:
            _add_error(
                errors, row_number, "licensed_seats", "FORMAT",
                "Integer > 0", seats_str,
                f"Invalid integer: '{seats_str}'",
            )
        elif seats <= 0:
            _add_error(
                errors, row_number, "licensed_seats", "BUSINESS_RULE",
                "Integer > 0", seats_str,
                "licensed_seats must be greater than 0",
            )
        else:
            validated["licensed_seats"] = seats
    else:
        validated["licensed_seats"] = None

    # ── Optional: internal_owner_email ───────────────────────────────────
    owner_email = row.get("internal_owner_email", "").strip()
    if owner_email:
        user = cache.find_user_by_email(owner_email)
        if not user:
            _add_error(
                errors, row_number, "internal_owner_email",
                "REFERENTIAL_INTEGRITY",
                "Existing user email", owner_email,
                f"User with email '{owner_email}' not found",
            )
        else:
            validated["internal_owner_email"] = user.email
            validated["internal_owner_id"] = str(user.user_id)
    else:
        validated["internal_owner_email"] = None
        validated["internal_owner_id"] = None

    # ── Optional: auto_renewal ───────────────────────────────────────────
    auto_str = row.get("auto_renewal", "").strip()
    if auto_str:
        auto_val = _parse_bool(auto_str)
        if auto_val is None:
            _add_error(
                errors, row_number, "auto_renewal", "FORMAT",
                "TRUE/FALSE/YES/NO", auto_str,
                f"Invalid boolean: '{auto_str}'",
            )
        else:
            validated["auto_renewal"] = auto_val
    else:
        validated["auto_renewal"] = False

    # ── Optional: notice_period_days ─────────────────────────────────────
    notice_str = row.get("notice_period_days", "").strip()
    if notice_str:
        notice = _parse_int(notice_str)
        if notice is None:
            _add_error(
                errors, row_number, "notice_period_days", "FORMAT",
                "Integer > 0", notice_str,
                f"Invalid integer: '{notice_str}'",
            )
        elif notice <= 0:
            _add_error(
                errors, row_number, "notice_period_days", "BUSINESS_RULE",
                "Integer > 0", notice_str,
                "notice_period_days must be greater than 0",
            )
        elif start_date and end_date:
            duration = (end_date - start_date).days
            if notice >= duration:
                _add_error(
                    errors, row_number, "notice_period_days", "BUSINESS_RULE",
                    f"< contract duration ({duration} days)", notice_str,
                    f"notice_period_days ({notice}) must be less than "
                    f"contract duration ({duration} days)",
                )
            else:
                validated["notice_period_days"] = notice
        else:
            validated["notice_period_days"] = notice
    else:
        validated["notice_period_days"] = None

    # ── Optional: commodity_focus (validated against COMMODITY taxonomy) ──
    commodity_raw = row.get("commodity_focus", "").strip()
    if commodity_raw:
        invalid_commodities = cache.validate_commodity_focus(commodity_raw)
        if invalid_commodities:
            _add_error(
                errors, row_number, "commodity_focus", "REFERENTIAL_INTEGRITY",
                "Comma-separated commodity names from taxonomy",
                commodity_raw,
                f"Unknown commodities: {', '.join(invalid_commodities)}",
            )
        validated["commodity_focus"] = commodity_raw
    else:
        validated["commodity_focus"] = None

    # ── Optional: contract_reference ─────────────────────────────────────
    validated["contract_reference"] = row.get("contract_reference", "").strip() or None

    # ── Optional: payment_frequency ──────────────────────────────────────
    pay_freq = row.get("payment_frequency", "").strip().upper()
    if pay_freq:
        if pay_freq not in _VALID_PAYMENT_FREQUENCIES:
            _add_error(
                errors, row_number, "payment_frequency", "VALIDATION",
                f"One of: {', '.join(sorted(_VALID_PAYMENT_FREQUENCIES))}", pay_freq,
                f"Invalid payment_frequency: '{pay_freq}'",
            )
        else:
            validated["payment_frequency"] = pay_freq
    else:
        validated["payment_frequency"] = None

    # ── Optional: auto_renewal_term_months ───────────────────────────────
    term_str = row.get("auto_renewal_term_months", "").strip()
    if term_str:
        term = _parse_int(term_str)
        if term is None:
            _add_error(
                errors, row_number, "auto_renewal_term_months", "FORMAT",
                "Integer > 0", term_str,
                f"Invalid integer: '{term_str}'",
            )
        elif term <= 0:
            _add_error(
                errors, row_number, "auto_renewal_term_months", "BUSINESS_RULE",
                "Integer > 0", term_str,
                "auto_renewal_term_months must be greater than 0",
            )
        else:
            validated["auto_renewal_term_months"] = term
    else:
        validated["auto_renewal_term_months"] = None

    # ── Optional: contract_notes ──────────────────────────────────────────
    validated["contract_notes"] = row.get("contract_notes", "").strip() or None

    # ── Optional: cost_allocation_method (default: DIRECT if empty) ──────
    alloc_str = row.get("cost_allocation_method", "").strip().upper()
    if alloc_str:
        if alloc_str not in _VALID_COST_ALLOCATION_METHODS:
            _add_error(
                errors, row_number, "cost_allocation_method", "VALIDATION",
                f"One of: {', '.join(sorted(_VALID_COST_ALLOCATION_METHODS))}", alloc_str,
                f"Invalid cost_allocation_method: '{alloc_str}'",
            )
        else:
            validated["cost_allocation_method"] = alloc_str
    else:
        validated["cost_allocation_method"] = CostAllocationMethod.DIRECT.value

    # ── Optional: business_justification ─────────────────────────────────
    validated["business_justification"] = row.get("business_justification", "").strip() or None

    # ── Optional: backup_owner_email ─────────────────────────────────────
    backup_email = row.get("backup_owner_email", "").strip()
    if backup_email:
        backup_user = cache.find_user_by_email(backup_email)
        if not backup_user:
            _add_error(
                errors, row_number, "backup_owner_email",
                "REFERENTIAL_INTEGRITY",
                "Existing user email", backup_email,
                f"User with email '{backup_email}' not found",
            )
        else:
            validated["backup_owner_email"] = backup_user.email
            validated["backup_owner_id"] = str(backup_user.user_id)
    else:
        validated["backup_owner_email"] = None
        validated["backup_owner_id"] = None

    # ── Optional: ownership_role (default: RESPONSIBLE if empty) ─────────
    role_str = row.get("ownership_role", "").strip().upper()
    if role_str:
        if role_str not in _VALID_OWNERSHIP_ROLES:
            _add_error(
                errors, row_number, "ownership_role", "VALIDATION",
                f"One of: {', '.join(sorted(_VALID_OWNERSHIP_ROLES))}", role_str,
                f"Invalid ownership_role: '{role_str}'",
            )
        else:
            validated["ownership_role"] = role_str
    else:
        validated["ownership_role"] = OwnershipRole.RESPONSIBLE.value

    # ── Optional: regulatory_relevance ───────────────────────────────────────
    rr_raw = row.get("regulatory_relevance", "").strip().upper()
    if rr_raw:
        if rr_raw not in valid_regulatory_relevance:
            _add_error(
                errors, row_number, "regulatory_relevance", "VALIDATION",
                f"One of: {', '.join(sorted(valid_regulatory_relevance))}", rr_raw,
                f"Invalid regulatory_relevance: '{rr_raw}'",
            )
        else:
            validated["regulatory_relevance"] = rr_raw
    else:
        validated["regulatory_relevance"] = None

    # Return validated row only if no errors were added
    if len(errors) > row_errors_before:
        return None
    return ValidatedSubscriptionRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_subscription_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedSubscriptionRow], list[dict]]:
    """Validate all subscription rows.

    Returns:
        (validated_rows, errors) where validated_rows contain resolved UUIDs.
    """
    cache = await _build_lookup_cache(session)

    # Pre-load regulatory relevance codes from DB once per batch (Pattern B)
    valid_regulatory_relevance = frozenset(
        r.code for r in await taxonomy_repo.list_regulatory_relevance(session)
    )

    validated_rows: list[ValidatedSubscriptionRow] = []
    errors: list[dict] = []

    for idx, row in enumerate(rows):
        row_number = idx + 1  # 1-indexed for user display
        result = _validate_subscription_row(
            row, row_number, cache, errors, valid_regulatory_relevance
        )
        if result is not None:
            validated_rows.append(result)

    return validated_rows, errors
