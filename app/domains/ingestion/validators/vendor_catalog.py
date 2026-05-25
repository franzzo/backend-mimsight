"""Validation logic for VENDOR_CATALOG template rows.

Validates vendor upsert rows for the shared vendor catalog. Vendor lookup
pre-loads all non-deleted vendors (including inactive) so that analysts can
reactivate vendors via CSV without triggering a duplicate-name constraint.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.vendor_catalog import ValidatedVendorCatalogRow
from app.domains.ingestion.validators.base import _add_error, _parse_bool, _parse_decimal, _parse_int
from app.domains.vendors.models import Vendor
from app.domains.taxonomy import repository as taxonomy_repo
async def _build_vendor_name_cache(
    session: AsyncSession,
) -> tuple[dict[str, UUID], frozenset[str]]:
    """Pre-load all vendors keyed by lowercase name, split into two sets.

    Returns:
        active_cache: lowercase name → vendor_id for all non-deleted vendors
            (including inactive). Used for upsert key resolution. Inactive
            vendors are included so analysts can reactivate them via CSV.
        soft_deleted_names: lowercase names of soft-deleted vendors. Used to
            surface a user-friendly error instead of letting the INSERT reach
            the DB and fail with a bare unique constraint violation.

    Why both sets are needed:
        vendors.vendor_name has a plain (non-partial) unique index. A
        soft-deleted vendor's name still occupies that index slot. Without
        this check the validator approves the row as a new INSERT, which then
        fails at flush() with a PostgreSQL UniqueViolationError — an opaque
        DB error exposed to the frontend instead of a validation message.
    """
    result = await session.execute(
        select(Vendor.vendor_name, Vendor.vendor_id, Vendor.deleted_at)
    )
    active: dict[str, UUID] = {}
    soft_deleted: set[str] = set()
    for name, vid, deleted_at in result.all():
        if deleted_at is None:
            active[name.lower()] = vid
        else:
            soft_deleted.add(name.lower())
    return active, frozenset(soft_deleted)


def _validate_vendor_catalog_row(
    row: dict[str, str],
    row_number: int,
    vendor_name_cache: dict[str, UUID],
    soft_deleted_vendor_names: frozenset[str],
    errors: list[dict],
    valid_vendor_categories: frozenset[str],
    valid_market_segments: frozenset[str],
    valid_pricing_models: frozenset[str],
    valid_market_sectors: frozenset[str],
    valid_regions: frozenset[str],
    valid_license_structures: frozenset[str],
) -> ValidatedVendorCatalogRow | None:
    """Validate a single VENDOR_CATALOG row.

    Returns ValidatedVendorCatalogRow with resolved existing_vendor_id if valid,
    None if any validation errors were found for this row.
    """
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}

    # ── Required: vendor_name ────────────────────────────────────────────────
    vendor_name = row.get("vendor_name", "").strip()
    if not vendor_name:
        _add_error(
            errors, row_number, "vendor_name", "REQUIRED",
            "Non-empty text", "", "vendor_name is required",
        )
    elif vendor_name.lower() in soft_deleted_vendor_names:
        # Soft-deleted vendors still occupy the vendors.vendor_name unique index
        # slot. Allowing this row through as a new INSERT would produce an opaque
        # PostgreSQL UniqueViolationError at flush() instead of a clear message.
        _add_error(
            errors, row_number, "vendor_name", "VALIDATION",
            "Active vendor name not previously removed", vendor_name,
            (
                f"Vendor '{vendor_name}' was previously removed from the catalog. "
                "To restore it, use the platform admin interface to reactivate the "
                "existing vendor record rather than re-adding it via CSV."
            ),
        )
    else:
        validated["vendor_name"] = vendor_name
        existing_id = vendor_name_cache.get(vendor_name.lower())
        validated["existing_vendor_id"] = existing_id  # None if new vendor

    # ── Required: vendor_type ────────────────────────────────────────────────
    vendor_type = row.get("vendor_type", "").strip().upper()
    if not vendor_type:
        _add_error(
            errors, row_number, "vendor_type", "REQUIRED",
            f"One of: {', '.join(sorted(valid_vendor_categories))}", "",
            "vendor_type is required",
        )
    elif vendor_type not in valid_vendor_categories:
        _add_error(
            errors, row_number, "vendor_type", "VALIDATION",
            f"One of: {', '.join(sorted(valid_vendor_categories))}", vendor_type,
            f"Invalid vendor_type: '{vendor_type}'",
        )
    else:
        validated["vendor_type"] = vendor_type

    # ── Required: primary_segment ────────────────────────────────────────────
    primary_segment = row.get("primary_segment", "").strip().upper()
    if not primary_segment:
        _add_error(
            errors, row_number, "primary_segment", "REQUIRED",
            f"One of: {', '.join(sorted(valid_market_segments))}", "",
            "primary_segment is required",
        )
    elif primary_segment not in valid_market_segments:
        _add_error(
            errors, row_number, "primary_segment", "VALIDATION",
            f"One of: {', '.join(sorted(valid_market_segments))}", primary_segment,
            f"Invalid primary_segment: '{primary_segment}'",
        )
    else:
        validated["primary_segment"] = primary_segment

    # ── Optional: secondary_segments (comma-separated segment codes) ──────────
    secondary_raw = row.get("secondary_segments", "").strip()
    if secondary_raw:
        segments = [s.strip().upper() for s in secondary_raw.split(",") if s.strip()]
        invalid = [s for s in segments if s not in valid_market_segments]
        if invalid:
            _add_error(
                errors, row_number, "secondary_segments", "VALIDATION",
                f"Comma-separated values from: {', '.join(sorted(valid_market_segments))}",
                secondary_raw,
                f"Invalid secondary_segment value(s): {', '.join(invalid)}",
            )
        else:
            validated["secondary_segments"] = segments
    else:
        validated["secondary_segments"] = None

    # ── Optional: market_sector (Taxonomy Layer C) ───────────────────────────
    market_sector_raw = row.get("market_sector", "").strip().upper()
    if market_sector_raw:
        if market_sector_raw not in valid_market_sectors:
            _add_error(
                errors, row_number, "market_sector", "VALIDATION",
                f"One of: {', '.join(sorted(valid_market_sectors))}", market_sector_raw,
                f"Invalid market_sector: '{market_sector_raw}'",
            )
        else:
            validated["market_sector"] = market_sector_raw
    else:
        validated["market_sector"] = None

    # ── Optional: primary_region (Taxonomy Layer D) ──────────────────────────
    primary_region_raw = row.get("primary_region", "").strip().upper()
    if primary_region_raw:
        if primary_region_raw not in valid_regions:
            _add_error(
                errors, row_number, "primary_region", "VALIDATION",
                f"One of: {', '.join(sorted(valid_regions))}", primary_region_raw,
                f"Invalid primary_region: '{primary_region_raw}'",
            )
        else:
            validated["primary_region"] = primary_region_raw
    else:
        validated["primary_region"] = None

    # ── Optional: vendor_aliases (comma-separated free-text names) ───────────
    aliases_raw = row.get("vendor_aliases", "").strip()
    if aliases_raw:
        validated["vendor_aliases"] = [a.strip() for a in aliases_raw.split(",") if a.strip()]
    else:
        validated["vendor_aliases"] = None

    # ── Optional: is_active ──────────────────────────────────────────────────
    is_active_raw = row.get("is_active", "").strip()
    if is_active_raw:
        parsed = _parse_bool(is_active_raw)
        if parsed is None:
            _add_error(
                errors, row_number, "is_active", "FORMAT",
                'TRUE/FALSE, "yes"/"no", or "1"/"0"', is_active_raw,
                f"Invalid boolean value for is_active: '{is_active_raw}'",
            )
        else:
            validated["is_active"] = parsed
    else:
        validated["is_active"] = None  # omitted — use DB default on INSERT, skip on UPDATE

    # ── Optional: headquarters_country ──────────────────────────────────────
    country_val = row.get("headquarters_country", "").strip().upper() or None
    if country_val is not None and len(country_val) != 2:
        _add_error(
            errors, row_number, "headquarters_country", "FORMAT",
            'ISO 2-letter country code e.g. "GB", "US", "SG"', country_val,
            f"headquarters_country must be exactly 2 characters (ISO 3166-1 alpha-2), got: '{country_val}'",
        )
    else:
        validated["headquarters_country"] = country_val

    # ── Optional: website_url ────────────────────────────────────────────────
    validated["website_url"] = row.get("website_url", "").strip() or None

    # ── Optional: logo_url ───────────────────────────────────────────────────
    validated["logo_url"] = row.get("logo_url", "").strip() or None

    # ── Optional: year_founded ───────────────────────────────────────────────
    year_raw = row.get("year_founded", "").strip()
    if year_raw:
        year_val = _parse_int(year_raw)
        if year_val is None:
            _add_error(
                errors, row_number, "year_founded", "FORMAT",
                "Four-digit integer e.g. 1981", year_raw,
                f"year_founded must be an integer, got: '{year_raw}'",
            )
        else:
            validated["year_founded"] = year_val
    else:
        validated["year_founded"] = None

    # ── Optional: parent_company ─────────────────────────────────────────────
    validated["parent_company"] = row.get("parent_company", "").strip() or None

    # ── Optional: free-text Market Intelligence fields ───────────────────────
    validated["vendor_description"] = row.get("vendor_description", "").strip() or None
    validated["market_positioning"] = row.get("market_positioning", "").strip() or None
    validated["key_strengths"] = row.get("key_strengths", "").strip() or None
    validated["key_limitations"] = row.get("key_limitations", "").strip() or None

    # ── Optional: numeric Procurement Intelligence fields ────────────────────
    for field in (
        "typical_discount_range_low",
        "typical_discount_range_high",
        "typical_annual_uplift_low",
        "typical_annual_uplift_high",
    ):
        raw = row.get(field, "").strip()
        if raw:
            val = _parse_decimal(raw)
            if val is None:
                _add_error(
                    errors, row_number, field, "FORMAT",
                    "Decimal number e.g. 5.00", raw,
                    f"{field} must be a decimal number, got: '{raw}'",
                )
            else:
                validated[field] = val
        else:
            validated[field] = None

    # ── Optional: vendor-level pricing dimensions (Gap 4) ────────────────────
    for pricing_field in (
        "pricing_by_market_data",
        "pricing_by_terminal",
        "pricing_by_region",
        "pricing_by_enterprise",
    ):
        raw = row.get(pricing_field, "").strip().upper()
        if raw:
            if raw not in valid_pricing_models:
                _add_error(
                    errors, row_number, pricing_field, "VALIDATION",
                    f"One of: {', '.join(sorted(valid_pricing_models))}", raw,
                    f"Invalid {pricing_field}: '{raw}'",
                )
            else:
                validated[pricing_field] = raw
        else:
            validated[pricing_field] = None

    # ── Optional: vendor-level license structure (p121) ──────────────────────
    license_structure_raw = row.get("license_structure", "").strip().upper()
    if license_structure_raw:
        if license_structure_raw not in valid_license_structures:
            _add_error(
                errors, row_number, "license_structure", "VALIDATION",
                f"One of: {', '.join(sorted(valid_license_structures))}", license_structure_raw,
                f"Invalid license_structure: '{license_structure_raw}'",
            )
        else:
            validated["license_structure"] = license_structure_raw
    else:
        validated["license_structure"] = None

    # ── Optional: free-text Procurement fields ────────────────────────────────
    validated["procurement_negotiation_leverage_notes"] = row.get("procurement_negotiation_leverage_notes", "").strip() or None
    validated["typical_annual_uplift_notes"] = row.get("typical_annual_uplift_notes", "").strip() or None

    # ── Optional: parent_vendor_name → resolved parent_vendor_id ─────────────
    parent_vendor_name_raw = row.get("parent_vendor_name", "").strip()
    if parent_vendor_name_raw:
        parent_vendor_id = vendor_name_cache.get(parent_vendor_name_raw.lower())
        if parent_vendor_id is None:
            _add_error(
                errors, row_number, "parent_vendor_name", "VALIDATION",
                "Exact name of an existing active vendor", parent_vendor_name_raw,
                f"Parent vendor '{parent_vendor_name_raw}' not found in the catalog. "
                "The parent must already exist as an active vendor.",
            )
        elif parent_vendor_name_raw.lower() == vendor_name.lower():
            _add_error(
                errors, row_number, "parent_vendor_name", "VALIDATION",
                "A different vendor's name (not this vendor's own name)", parent_vendor_name_raw,
                "A vendor cannot be its own parent.",
            )
        else:
            validated["parent_vendor_id"] = parent_vendor_id
    else:
        validated["parent_vendor_id"] = None

    if len(errors) > row_errors_before:
        return None

    return ValidatedVendorCatalogRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_vendor_catalog_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedVendorCatalogRow], list[dict]]:
    """Validate all VENDOR_CATALOG rows.

    Pre-loads all non-deleted vendors once and queries taxonomy tables once
    to avoid N+1 queries when the same values appear across many rows.

    Returns:
        (validated_rows, errors) where validated_rows have resolved existing_vendor_id.
    """
    vendor_name_cache, soft_deleted_vendor_names = await _build_vendor_name_cache(session)

    # Pre-load taxonomy codes from DB (replaces module-level enum frozensets)
    valid_vendor_categories = frozenset(
        row.code for row in await taxonomy_repo.list_vendor_categories(session)
    )
    valid_market_segments = frozenset(
        row.code for row in await taxonomy_repo.list_segments(session)
    )
    valid_pricing_models = frozenset(
        row.code for row in await taxonomy_repo.list_pricing_models(session)
    )
    valid_market_sectors = frozenset(
        row.code for row in await taxonomy_repo.list_market_sectors(session)
    )
    valid_regions = frozenset(
        row.code for row in await taxonomy_repo.list_regions(session)
    )
    valid_license_structures = frozenset(
        row.code for row in await taxonomy_repo.list_license_structures(session)
    )

    validated_rows: list[ValidatedVendorCatalogRow] = []
    errors: list[dict] = []

    for idx, row in enumerate(rows):
        row_number = idx + 1
        result = _validate_vendor_catalog_row(
            row, row_number, vendor_name_cache, soft_deleted_vendor_names, errors,
            valid_vendor_categories, valid_market_segments, valid_pricing_models,
            valid_market_sectors, valid_regions, valid_license_structures,
        )
        if result is not None:
            validated_rows.append(result)

    return validated_rows, errors
