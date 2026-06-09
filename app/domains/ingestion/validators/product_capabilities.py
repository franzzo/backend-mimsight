"""Validation logic for PRODUCT_CAPABILITIES template rows.

Validates product capability rows for the shared `product_capabilities` table.
Pre-loads vendor/product/existing-capability lookups once per batch.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.product_capabilities import ValidatedProductCapabilityRow
from app.domains.ingestion.validators.base import (
    _add_error,
    _build_lookup_cache,
    _parse_bool,
    _parse_decimal,
)
from app.domains.taxonomy import repository as taxonomy_repo
from app.domains.vendors.models import ProductCapability


# ─── Pre-load helpers ─────────────────────────────────────────────────────────


async def _build_existing_capability_cache(
    session: AsyncSession,
) -> dict[tuple[UUID, str], UUID]:
    """Pre-load non-deleted capabilities keyed by (product_id, capability_code)."""
    result = await session.execute(
        select(
            ProductCapability.product_id,
            ProductCapability.capability_code,
            ProductCapability.capability_id,
        ).where(ProductCapability.deleted_at.is_(None))
    )
    return {(pid, ct): cid for pid, ct, cid in result.all()}


# ─── Per-row validator ────────────────────────────────────────────────────────


def _validate_product_capability_row(
    row: dict[str, str],
    row_number: int,
    cache,  # _LookupCache
    existing_capability_cache: dict[tuple[UUID, str], UUID],
    errors: list[dict],
    valid_capabilities: frozenset[str],
) -> ValidatedProductCapabilityRow | None:
    """Validate a single PRODUCT_CAPABILITIES row.

    Returns ValidatedProductCapabilityRow with resolved product_id and
    existing_capability_id, or None if any errors were found.
    """
    row_errors_before = len(errors)
    validated: dict = {"row_number": row_number}

    # ── Required: vendor_name → resolve vendor_id ────────────────────────────
    vendor_name = row.get("vendor_name", "").strip()
    vendor_id: UUID | None = None
    if not vendor_name:
        _add_error(
            errors, row_number, "vendor_name", "REQUIRED",
            "Non-empty text matching an existing vendor", "",
            "vendor_name is required",
        )
    else:
        validated["vendor_name"] = vendor_name
        vendor, suggestion = cache.find_vendor(vendor_name)
        if not vendor:
            hint = f" Did you mean '{suggestion}'?" if suggestion else ""
            _add_error(
                errors, row_number, "vendor_name", "REFERENTIAL_INTEGRITY",
                "Existing vendor name in the vendor catalog", vendor_name,
                (
                    f"Vendor '{vendor_name}' not found in vendor catalog.{hint} "
                    "Ensure the vendor exists before uploading capabilities."
                ),
            )
        else:
            vendor_id = vendor.vendor_id
            validated["vendor_id"] = vendor_id

    # ── Required: product_name → resolve product_id ──────────────────────────
    product_name = row.get("product_name", "").strip()
    product_id: UUID | None = None
    if not product_name:
        _add_error(
            errors, row_number, "product_name", "REQUIRED",
            "Non-empty text matching an existing product for this vendor", "",
            "product_name is required",
        )
    else:
        validated["product_name"] = product_name
        if vendor_id is not None:
            product = cache.find_product(vendor_id, product_name)
            if not product:
                _add_error(
                    errors, row_number, "product_name", "REFERENTIAL_INTEGRITY",
                    "Existing product name for this vendor in the product catalog", product_name,
                    (
                        f"Product '{product_name}' not found for vendor '{vendor_name}'. "
                        "Ensure the product exists before uploading capabilities, "
                        "or upload via PRODUCT_CATALOG first."
                    ),
                )
            else:
                product_id = product.product_id
                validated["product_id"] = product_id

    # ── Required: capability_code ─────────────────────────────────────────────
    ct_raw = row.get("capability_code", "").strip().upper()
    if not ct_raw:
        _add_error(
            errors, row_number, "capability_code", "REQUIRED",
            f"One of: {', '.join(sorted(valid_capabilities))}", "",
            "capability_code is required",
        )
    elif ct_raw not in valid_capabilities:
        _add_error(
            errors, row_number, "capability_code", "VALIDATION",
            f"One of: {', '.join(sorted(valid_capabilities))}", ct_raw,
            f"Invalid capability_code: '{ct_raw}'",
        )
    else:
        validated["capability_code"] = ct_raw

    # ── Required: is_included ─────────────────────────────────────────────────
    is_included_raw = row.get("is_included", "").strip()
    if not is_included_raw:
        _add_error(
            errors, row_number, "is_included", "REQUIRED",
            'TRUE or FALSE', "",
            "is_included is required",
        )
    else:
        parsed = _parse_bool(is_included_raw)
        if parsed is None:
            _add_error(
                errors, row_number, "is_included", "FORMAT",
                'TRUE/FALSE, "yes"/"no", or "1"/"0"', is_included_raw,
                f"Invalid boolean value for is_included: '{is_included_raw}'",
            )
        else:
            validated["is_included"] = parsed

    # ── Optional: capability_detail ───────────────────────────────────────────
    validated["capability_detail"] = row.get("capability_detail", "").strip() or None

    # ── Optional: add_on_cost ─────────────────────────────────────────────────
    cost_raw = row.get("add_on_cost", "").strip()
    if cost_raw:
        parsed_cost = _parse_decimal(cost_raw)
        if parsed_cost is None:
            _add_error(
                errors, row_number, "add_on_cost", "FORMAT",
                "Positive decimal number (e.g. 5000.00)", cost_raw,
                f"Invalid decimal value for add_on_cost: '{cost_raw}'",
            )
        elif parsed_cost < 0:
            _add_error(
                errors, row_number, "add_on_cost", "VALIDATION",
                "Non-negative decimal number", cost_raw,
                "add_on_cost must be non-negative",
            )
        else:
            validated["add_on_cost"] = parsed_cost
    else:
        validated["add_on_cost"] = None

    # ── Resolve existing_capability_id for upsert ─────────────────────────────
    existing_capability_id: UUID | None = None
    if product_id is not None and ct_raw in valid_capabilities:
        existing_capability_id = existing_capability_cache.get((product_id, ct_raw))
    validated["existing_capability_id"] = existing_capability_id

    if len(errors) > row_errors_before:
        return None

    return ValidatedProductCapabilityRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_product_capability_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedProductCapabilityRow], list[dict]]:
    """Validate all PRODUCT_CAPABILITIES rows.

    Pre-loads the vendor/product lookup cache and existing capability cache
    to batch all DB lookups before per-row validation.

    Returns:
        (validated_rows, errors) where validated_rows have resolved product_id
        and existing_capability_id.
    """
    cache = await _build_lookup_cache(session)
    existing_capability_cache = await _build_existing_capability_cache(session)
    valid_capabilities = frozenset(r.code for r in await taxonomy_repo.list_capabilities(session))

    validated_rows: list[ValidatedProductCapabilityRow] = []
    errors: list[dict] = []
    seen_in_batch: set[tuple] = set()

    for idx, row in enumerate(rows):
        row_number = idx + 1
        result = _validate_product_capability_row(
            row, row_number, cache, existing_capability_cache, errors, valid_capabilities,
        )
        if result is not None:
            batch_key = (result.product_id, result.capability_code)
            if batch_key in seen_in_batch:
                _add_error(
                    errors, row_number, "capability_code", "DUPLICATE_IN_BATCH",
                    "Each product-capability combination must appear at most once per upload",
                    result.capability_code,
                    (
                        f"Duplicate row: '{result.capability_code}' already appears earlier "
                        f"in this upload for '{result.product_name}'. "
                        "Remove the duplicate row and re-upload."
                    ),
                )
            else:
                seen_in_batch.add(batch_key)
                validated_rows.append(result)

    return validated_rows, errors
