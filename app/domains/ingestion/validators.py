"""Validation logic for ingestion rows (R-ING-01).

Implements:
- Schema validation: required fields, data types, format constraints
- Referential integrity: vendor/product/BU/user lookups with alias support
- Business rules: date ranges, positive costs, notice period constraints
"""

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tenants.models import BusinessUnit, UserAccount
from app.domains.vendors.models import Vendor, VendorProduct
from app.shared.enums import (
    ConfidenceLevel,
    CostChangeReason,
    DataSource,
    UsageType,
    VendorNoteType,
)
from app.shared.reference_data import Commodity


# ─── ISO 4217 Currency Codes ─────────────────────────────────────────────────

VALID_CURRENCY_CODES: frozenset[str] = frozenset({
    "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG", "AZN",
    "BAM", "BBD", "BDT", "BGN", "BHD", "BIF", "BMD", "BND", "BOB", "BRL",
    "BSD", "BTN", "BWP", "BYN", "BZD", "CAD", "CDF", "CHF", "CLP", "CNY",
    "COP", "CRC", "CUP", "CVE", "CZK", "DJF", "DKK", "DOP", "DZD", "EGP",
    "ERN", "ETB", "EUR", "FJD", "FKP", "GBP", "GEL", "GHS", "GIP", "GMD",
    "GNF", "GTQ", "GYD", "HKD", "HNL", "HTG", "HUF", "IDR", "ILS",
    "INR", "IQD", "IRR", "ISK", "JMD", "JOD", "JPY", "KES", "KGS", "KHR",
    "KMF", "KPW", "KRW", "KWD", "KYD", "KZT", "LAK", "LBP", "LKR", "LRD",
    "LSL", "LYD", "MAD", "MDL", "MGA", "MKD", "MMK", "MNT", "MOP", "MRU",
    "MUR", "MVR", "MWK", "MXN", "MYR", "MZN", "NAD", "NGN", "NIO", "NOK",
    "NPR", "NZD", "OMR", "PAB", "PEN", "PGK", "PHP", "PKR", "PLN", "PYG",
    "QAR", "RON", "RSD", "RUB", "RWF", "SAR", "SBD", "SCR", "SDG", "SEK",
    "SGD", "SHP", "SLE", "SOS", "SRD", "SSP", "STN", "SVC", "SYP", "SZL",
    "THB", "TJS", "TMT", "TND", "TOP", "TRY", "TTD", "TWD", "TZS", "UAH",
    "UGX", "USD", "UYU", "UZS", "VES", "VND", "VUV", "WST", "XAF", "XCD",
    "XOF", "XPF", "YER", "ZAR", "ZMW", "ZWL",
})

_TRUE_VALUES = frozenset({"true", "yes", "1", "t", "y"})
_FALSE_VALUES = frozenset({"false", "no", "0", "f", "n"})


# ─── Parsing helpers ─────────────────────────────────────────────────────────


def _parse_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def _parse_decimal(value: str) -> Decimal | None:
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        return None


def _parse_int(value: str) -> int | None:
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def _parse_bool(value: str) -> bool | None:
    lower = value.strip().lower()
    if lower in _TRUE_VALUES:
        return True
    if lower in _FALSE_VALUES:
        return False
    return None


# ─── Lookup Cache ─────────────────────────────────────────────────────────────


FUZZY_MATCH_THRESHOLD = 0.8  # Minimum similarity ratio for fuzzy vendor matching


class _LookupCache:
    """Pre-loaded entity lookups for efficient per-row validation."""

    def __init__(
        self,
        vendors: dict[str, Vendor],
        vendor_aliases: dict[str, Vendor],
        products: dict[tuple[UUID, str], VendorProduct],
        business_units: dict[str, BusinessUnit],
        users_by_email: dict[str, UserAccount],
        commodity_names: frozenset[str],
    ):
        self.vendors = vendors
        self.vendor_aliases = vendor_aliases
        self.products = products
        self.business_units = business_units
        self.users_by_email = users_by_email
        self.commodity_names = commodity_names

    def find_vendor(self, name: str) -> tuple[Vendor | None, str | None]:
        """Find vendor by exact match, alias, or fuzzy match.

        Returns (vendor, suggestion) where suggestion is a close fuzzy match
        hint if exact/alias match fails but a close match exists.
        """
        lower = name.strip().lower()
        # Exact match
        vendor = self.vendors.get(lower)
        if vendor:
            return vendor, None
        # Alias match
        vendor = self.vendor_aliases.get(lower)
        if vendor:
            return vendor, None
        # Fuzzy match against all known vendor names
        best_ratio = 0.0
        best_name = None
        for vname in self.vendors:
            ratio = SequenceMatcher(None, lower, vname).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_name = vname
        if best_ratio >= FUZZY_MATCH_THRESHOLD and best_name:
            return self.vendors[best_name], best_name
        # Return suggestion even if below threshold (for error message)
        suggestion = best_name if best_ratio >= 0.6 else None
        return None, suggestion

    def find_product(self, vendor_id: UUID, name: str) -> VendorProduct | None:
        return self.products.get((vendor_id, name.strip().lower()))

    def find_business_unit(self, name: str) -> BusinessUnit | None:
        return self.business_units.get(name.strip().lower())

    def find_user_by_email(self, email: str) -> UserAccount | None:
        return self.users_by_email.get(email.strip().lower())

    def validate_commodity_focus(self, value: str) -> list[str]:
        """Validate comma-separated commodity list against taxonomy.

        Returns list of invalid commodity names.
        """
        if not value:
            return []
        invalid = []
        for item in value.split(","):
            item = item.strip()
            if item and item.lower() not in self.commodity_names:
                invalid.append(item)
        return invalid


async def _build_lookup_cache(session: AsyncSession) -> _LookupCache:
    """Pre-load all entities needed for validation (tenant-scoped via RLS)."""
    # Vendors (shared, not tenant-scoped)
    result = await session.execute(
        select(Vendor).where(Vendor.deleted_at.is_(None), Vendor.is_active.is_(True))
    )
    vendors_list = list(result.scalars().all())
    vendors = {v.vendor_name.lower(): v for v in vendors_list}
    vendor_aliases: dict[str, Vendor] = {}
    for v in vendors_list:
        if v.vendor_aliases:
            for alias in v.vendor_aliases:
                vendor_aliases[alias.lower()] = v

    # Products (shared, not tenant-scoped)
    result = await session.execute(
        select(VendorProduct).where(
            VendorProduct.deleted_at.is_(None),
            VendorProduct.is_active.is_(True),
        )
    )
    products_list = list(result.scalars().all())
    products = {
        (p.vendor_id, p.product_name.lower()): p for p in products_list
    }

    # Business Units (tenant-scoped via RLS)
    result = await session.execute(
        select(BusinessUnit).where(BusinessUnit.deleted_at.is_(None))
    )
    bus_list = list(result.scalars().all())
    business_units = {bu.unit_name.lower(): bu for bu in bus_list}

    # Users (tenant-scoped via RLS)
    result = await session.execute(
        select(UserAccount).where(
            UserAccount.deleted_at.is_(None),
            UserAccount.is_active.is_(True),
        )
    )
    users_list = list(result.scalars().all())
    users_by_email = {u.email.lower(): u for u in users_list}

    # Commodities (for commodity_focus validation)
    result = await session.execute(select(Commodity))
    commodities_list = list(result.scalars().all())
    commodity_names = frozenset(c.commodity_name.lower() for c in commodities_list)

    return _LookupCache(
        vendors=vendors,
        vendor_aliases=vendor_aliases,
        products=products,
        business_units=business_units,
        users_by_email=users_by_email,
        commodity_names=commodity_names,
    )


# ─── Error helper ─────────────────────────────────────────────────────────────


def _add_error(
    errors: list[dict],
    row_number: int,
    field_name: str,
    error_type: str,
    expected_format: str,
    actual_value: str,
    message: str,
) -> None:
    errors.append({
        "row_number": row_number,
        "field_name": field_name,
        "error_type": error_type,
        "expected_format": expected_format,
        "actual_value": str(actual_value)[:200],
        "error_message": message,
    })


# ─── Subscription Row Validator ───────────────────────────────────────────────


def _validate_subscription_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
) -> dict | None:
    """Validate a single subscription row.

    Returns validated row dict with resolved UUIDs if valid, None if invalid.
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

    # Return validated row only if no errors were added
    if len(errors) > row_errors_before:
        return None
    return validated


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_subscription_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[dict], list[dict]]:
    """Validate all subscription rows.

    Returns:
        (validated_rows, errors) where validated_rows contain resolved UUIDs.
    """
    cache = await _build_lookup_cache(session)

    validated_rows: list[dict] = []
    errors: list[dict] = []

    for idx, row in enumerate(rows):
        row_number = idx + 1  # 1-indexed for user display
        result = _validate_subscription_row(row, row_number, cache, errors)
        if result is not None:
            validated_rows.append(result)

    return validated_rows, errors


# ─── Usage Data Row Validator ────────────────────────────────────────────────

_VALID_USAGE_TYPES = frozenset(e.value for e in UsageType)
_VALID_DATA_SOURCES = frozenset(e.value for e in DataSource)
_VALID_CONFIDENCE_LEVELS = frozenset(e.value for e in ConfidenceLevel)


def _validate_usage_data_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
) -> dict | None:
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

    if len(errors) > row_errors_before:
        return None
    return validated


async def validate_usage_data_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[dict], list[dict]]:
    """Validate all usage data rows."""
    cache = await _build_lookup_cache(session)
    validated_rows: list[dict] = []
    errors: list[dict] = []
    for idx, row in enumerate(rows):
        result = _validate_usage_data_row(row, idx + 1, cache, errors)
        if result is not None:
            validated_rows.append(result)
    return validated_rows, errors


# ─── Vendor Notes Row Validator ──────────────────────────────────────────────

_VALID_NOTE_TYPES = frozenset(e.value for e in VendorNoteType)


def _validate_vendor_notes_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
) -> dict | None:
    """Validate a single vendor notes row."""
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

    # note_type (required, enum)
    note_type = row.get("note_type", "").strip().upper()
    if not note_type:
        _add_error(errors, row_number, "note_type", "REQUIRED",
                   f"One of: {', '.join(sorted(_VALID_NOTE_TYPES))}", "",
                   "note_type is required")
    elif note_type not in _VALID_NOTE_TYPES:
        _add_error(errors, row_number, "note_type", "VALIDATION",
                   f"One of: {', '.join(sorted(_VALID_NOTE_TYPES))}", note_type,
                   f"Invalid note_type: '{note_type}'")
    else:
        validated["note_type"] = note_type

    # note_content (required)
    content = row.get("note_content", "").strip()
    if not content:
        _add_error(errors, row_number, "note_content", "REQUIRED",
                   "Non-empty text", "", "note_content is required")
    else:
        validated["note_content"] = content

    if len(errors) > row_errors_before:
        return None
    return validated


async def validate_vendor_notes_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[dict], list[dict]]:
    """Validate all vendor notes rows."""
    cache = await _build_lookup_cache(session)
    validated_rows: list[dict] = []
    errors: list[dict] = []
    for idx, row in enumerate(rows):
        result = _validate_vendor_notes_row(row, idx + 1, cache, errors)
        if result is not None:
            validated_rows.append(result)
    return validated_rows, errors


# ─── Cost Update Row Validator ───────────────────────────────────────────────

_VALID_CHANGE_REASONS = frozenset(e.value for e in CostChangeReason)


def _validate_cost_update_row(
    row: dict[str, str],
    row_number: int,
    cache: _LookupCache,
    errors: list[dict],
) -> dict | None:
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
    return validated


async def validate_cost_update_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[dict], list[dict]]:
    """Validate all cost update rows."""
    cache = await _build_lookup_cache(session)
    validated_rows: list[dict] = []
    errors: list[dict] = []
    for idx, row in enumerate(rows):
        result = _validate_cost_update_row(row, idx + 1, cache, errors)
        if result is not None:
            validated_rows.append(result)
    return validated_rows, errors
