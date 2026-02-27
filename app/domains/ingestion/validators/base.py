"""Shared validation helpers, lookup cache, and parsing utilities."""

from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tenants.models import BusinessUnit, UserAccount
from app.domains.vendors.models import Vendor, VendorProduct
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
    products_list: list[VendorProduct] = cast(list[VendorProduct], list(result.scalars().all()))
    products = {
        (p.vendor_id, p.product_name.lower()): p for p in products_list
    }

    # Business Units (tenant-scoped via RLS)
    result = await session.execute(
        select(BusinessUnit).where(BusinessUnit.deleted_at.is_(None))
    )
    bus_list: list[BusinessUnit] = cast(list[BusinessUnit], list(result.scalars().all()))
    business_units = {bu.unit_name.lower(): bu for bu in bus_list}

    # Users (tenant-scoped via RLS)
    result = await session.execute(
        select(UserAccount).where(
            UserAccount.deleted_at.is_(None),
            UserAccount.is_active.is_(True),
        )
    )
    users_list: list[UserAccount] = cast(list[UserAccount], list(result.scalars().all()))
    users_by_email = {u.email.lower(): u for u in users_list}

    # Commodities (for commodity_focus validation)
    result = await session.execute(select(Commodity))
    commodities_list: list[Commodity] = cast(list[Commodity], list(result.scalars().all()))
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
