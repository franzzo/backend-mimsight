"""Validation logic for PRODUCT_DELIVERY_METHODS template rows.

Validates delivery method upsert rows for the shared product_delivery_methods
junction table. Pre-loads vendor/product/existing-mapping caches once per
batch to avoid N+1 queries.
"""

from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.product_delivery_methods import ValidatedProductDeliveryMethodRow
from app.domains.ingestion.validators.base import _add_error, _build_lookup_cache, _parse_bool
from app.domains.vendors.models import ProductDeliveryMethod
from app.domains.taxonomy import repository as taxonomy_repo


async def _build_existing_delivery_method_cache(
    session: AsyncSession,
) -> dict[tuple[UUID, str], UUID]:
    """Pre-load non-deleted delivery method mappings keyed by (product_id, lower(code))."""
    result = await session.execute(
        select(
            ProductDeliveryMethod.product_id,
            ProductDeliveryMethod.delivery_method_code,
            ProductDeliveryMethod.id,
        ).where(ProductDeliveryMethod.deleted_at.is_(None))
    )
    return {(pid, code.lower()): rid for pid, code, rid in result.all()}


def _validate_product_delivery_method_row(
    row: dict[str, str],
    row_number: int,
    cache,  # _LookupCache
    existing_cache: dict[tuple[UUID, str], UUID],
    errors: list[dict],
    valid_delivery_methods: frozenset[str],
) -> ValidatedProductDeliveryMethodRow | None:
    """Validate a single PRODUCT_DELIVERY_METHODS row.

    Returns ValidatedProductDeliveryMethodRow with resolved IDs, or None if
    any validation errors were found for this row.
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
                    "Ensure the vendor exists before uploading delivery methods."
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
                        "Ensure the product exists before uploading delivery methods, "
                        "or upload via PRODUCT_CATALOG first."
                    ),
                )
            else:
                product_id = product.product_id
                validated["product_id"] = product_id

    # ── Required: delivery_method_code ───────────────────────────────────────
    dm_code = row.get("delivery_method_code", "").strip().upper()
    if not dm_code:
        _add_error(
            errors, row_number, "delivery_method_code", "REQUIRED",
            f"One of: {', '.join(sorted(valid_delivery_methods))}", "",
            "delivery_method_code is required",
        )
    elif dm_code not in valid_delivery_methods:
        _add_error(
            errors, row_number, "delivery_method_code", "VALIDATION",
            f"One of: {', '.join(sorted(valid_delivery_methods))}", dm_code,
            f"Invalid delivery_method_code: '{dm_code}'",
        )
    else:
        validated["delivery_method_code"] = dm_code

    # ── Optional: is_included (default TRUE) ─────────────────────────────────
    is_included_raw = row.get("is_included", "").strip()
    if is_included_raw:
        parsed = _parse_bool(is_included_raw)
        if parsed is None:
            _add_error(
                errors, row_number, "is_included", "FORMAT",
                'TRUE/FALSE, "yes"/"no", or "1"/"0"', is_included_raw,
                f"Invalid boolean value for is_included: '{is_included_raw}'",
            )
        else:
            validated["is_included"] = parsed
    else:
        validated["is_included"] = True  # default

    # ── Optional: add_on_cost ─────────────────────────────────────────────────
    add_on_cost_raw = row.get("add_on_cost", "").strip()
    if add_on_cost_raw:
        try:
            validated["add_on_cost"] = Decimal(add_on_cost_raw)
        except InvalidOperation:
            _add_error(
                errors, row_number, "add_on_cost", "FORMAT",
                "Decimal number (e.g. 5000.00)", add_on_cost_raw,
                f"Invalid decimal value for add_on_cost: '{add_on_cost_raw}'",
            )
    else:
        validated["add_on_cost"] = None

    # ── Resolve existing_id for upsert ────────────────────────────────────────
    existing_id: UUID | None = None
    if product_id is not None and dm_code in valid_delivery_methods:
        existing_id = existing_cache.get((product_id, dm_code.lower()))
    validated["existing_id"] = existing_id

    if len(errors) > row_errors_before:
        return None

    return ValidatedProductDeliveryMethodRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_product_delivery_method_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedProductDeliveryMethodRow], list[dict]]:
    """Validate all PRODUCT_DELIVERY_METHODS rows.

    Pre-loads vendor/product lookup cache and existing delivery method cache
    to batch all DB lookups before per-row validation.

    Returns:
        (validated_rows, errors) where validated_rows have resolved IDs.
    """
    cache = await _build_lookup_cache(session)
    existing_cache = await _build_existing_delivery_method_cache(session)

    valid_delivery_methods = frozenset(
        r.code for r in await taxonomy_repo.list_delivery_methods(session)
    )

    validated_rows: list[ValidatedProductDeliveryMethodRow] = []
    errors: list[dict] = []
    seen_in_batch: set[tuple] = set()

    for idx, row in enumerate(rows):
        row_number = idx + 1
        result = _validate_product_delivery_method_row(
            row, row_number, cache, existing_cache, errors, valid_delivery_methods,
        )
        if result is not None:
            batch_key = (result.product_id, result.delivery_method_code)
            if batch_key in seen_in_batch:
                _add_error(
                    errors, row_number, "delivery_method_code", "DUPLICATE_IN_BATCH",
                    "Each product-delivery method combination must appear at most once per upload",
                    result.delivery_method_code,
                    (
                        f"Duplicate row: '{result.delivery_method_code}' already appears earlier "
                        f"in this upload for '{result.product_name}'. "
                        "Remove the duplicate row and re-upload."
                    ),
                )
            else:
                seen_in_batch.add(batch_key)
                validated_rows.append(result)

    return validated_rows, errors
