"""Validation logic for PRODUCT_CATALOG template rows.

Validates product upsert rows for the shared vendor_products table.
Vendor lookups use _LookupCache (batch pre-load, avoids N+1 for vendors
with many products). Product existence lookups are also batch pre-loaded.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.product_catalog import ValidatedProductCatalogRow
from app.domains.ingestion.validators.base import _add_error, _build_lookup_cache, _parse_bool
from app.domains.vendors.models import VendorProduct
from app.domains.taxonomy import repository as taxonomy_repo


async def _build_product_name_cache(
    session: AsyncSession,
) -> dict[tuple[UUID, str], UUID]:
    """Pre-load all non-deleted products keyed by (vendor_id, product_name_lower).

    Fetches ALL non-deleted products (including inactive) so that upsert
    correctly identifies existing rows regardless of their is_active state.
    """
    result = await session.execute(
        select(VendorProduct.vendor_id, VendorProduct.product_name, VendorProduct.product_id).where(
            VendorProduct.deleted_at.is_(None)
        )
    )
    return {(vendor_id, name.lower()): product_id for vendor_id, name, product_id in result.all()}


def _validate_product_catalog_row(
    row: dict[str, str],
    row_number: int,
    cache,  # _LookupCache
    product_cache: dict[tuple[UUID, str], UUID],
    errors: list[dict],
    valid_product_categories: frozenset[str],
    valid_delivery_methods: frozenset[str],
    valid_pricing_models: frozenset[str],
    valid_product_criticalities: frozenset[str],
    valid_embeddedness_indicators: frozenset[str],
    valid_vendor_subsegments: frozenset[str],
    valid_update_frequencies: frozenset[str],
) -> ValidatedProductCatalogRow | None:
    """Validate a single PRODUCT_CATALOG row.

    Returns ValidatedProductCatalogRow with resolved vendor_id and existing_product_id,
    or None if any validation errors were found for this row.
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
                    "Ensure the vendor exists before uploading products, "
                    "or upload via VENDOR_CATALOG first."
                ),
            )
        else:
            vendor_id = vendor.vendor_id
            validated["vendor_id"] = vendor_id

    # ── Required: product_name ───────────────────────────────────────────────
    product_name = row.get("product_name", "").strip()
    if not product_name:
        _add_error(
            errors, row_number, "product_name", "REQUIRED",
            "Non-empty text", "", "product_name is required",
        )
    else:
        validated["product_name"] = product_name

    # ── Required: product_category ───────────────────────────────────────────
    product_category = row.get("product_category", "").strip().upper()
    if not product_category:
        _add_error(
            errors, row_number, "product_category", "REQUIRED",
            f"One of: {', '.join(sorted(valid_product_categories))}", "",
            "product_category is required",
        )
    elif product_category not in valid_product_categories:
        _add_error(
            errors, row_number, "product_category", "VALIDATION",
            f"One of: {', '.join(sorted(valid_product_categories))}", product_category,
            f"Invalid product_category: '{product_category}'",
        )
    else:
        validated["product_category"] = product_category

    # ── Resolve existing_product_id (requires both vendor_id and product_name) ─
    existing_product_id: UUID | None = None
    if vendor_id is not None and product_name:
        existing_product_id = product_cache.get((vendor_id, product_name.lower()))
    validated["existing_product_id"] = existing_product_id

    # ── Optional: delivery_method (required for new products — enforced below) ─
    delivery_raw = row.get("delivery_method", "").strip()
    if delivery_raw:
        methods = [m.strip().upper() for m in delivery_raw.split(",") if m.strip()]
        invalid = [m for m in methods if m not in valid_delivery_methods]
        if invalid:
            _add_error(
                errors, row_number, "delivery_method", "VALIDATION",
                f"Comma-separated values from: {', '.join(sorted(valid_delivery_methods))}",
                delivery_raw,
                f"Invalid delivery_method value(s): {', '.join(invalid)}",
            )
        else:
            validated["delivery_method"] = methods
    else:
        validated["delivery_method"] = None

    # ── CRITICAL: delivery_method NOT NULL enforcement for new products ────────
    # Must run after existing_product_id is resolved.
    if validated.get("existing_product_id") is None and not validated.get("delivery_method"):
        # Only emit this error if vendor_name + product_name both resolved (to avoid
        # cascading errors when vendor lookup already failed).
        if vendor_id is not None and product_name:
            _add_error(
                errors, row_number, "delivery_method", "REQUIRED",
                f"One or more of: {', '.join(sorted(valid_delivery_methods))}",
                "",
                (
                    "delivery_method is required when inserting a new product "
                    "(the database column is NOT NULL). Provide at least one value "
                    f"from: {', '.join(sorted(valid_delivery_methods))}"
                ),
            )

    # ── Optional: product_code ───────────────────────────────────────────────
    validated["product_code"] = row.get("product_code", "").strip() or None

    # ── Optional: product_description ────────────────────────────────────────
    validated["product_description"] = row.get("product_description", "").strip() or None

    # ── Optional: update_frequency ───────────────────────────────────────────
    uf_raw = row.get("update_frequency", "").strip().upper()
    if uf_raw:
        if uf_raw not in valid_update_frequencies:
            _add_error(
                errors, row_number, "update_frequency", "VALIDATION",
                f"One of: {', '.join(sorted(valid_update_frequencies))}", uf_raw,
                f"Invalid update_frequency: '{uf_raw}'",
            )
        else:
            validated["update_frequency"] = uf_raw
    else:
        validated["update_frequency"] = None

    # ── Optional: target_user_group ──────────────────────────────────────────
    validated["target_user_group"] = row.get("target_user_group", "").strip() or None

    # ── Optional: pricing_model ───────────────────────────────────────────────
    pm_raw = row.get("pricing_model", "").strip().upper()
    if pm_raw:
        if pm_raw not in valid_pricing_models:
            _add_error(
                errors, row_number, "pricing_model", "VALIDATION",
                f"One of: {', '.join(sorted(valid_pricing_models))}", pm_raw,
                f"Invalid pricing_model: '{pm_raw}'",
            )
        else:
            validated["pricing_model"] = pm_raw
    else:
        validated["pricing_model"] = None

    # ── Optional: indicative_price_range ─────────────────────────────────────
    validated["indicative_price_range"] = row.get("indicative_price_range", "").strip() or None

    # ── Optional: product_url ─────────────────────────────────────────────────
    validated["product_url"] = row.get("product_url", "").strip() or None

    # ── Optional: product_criticality ────────────────────────────────────────
    pc_raw = row.get("product_criticality", "").strip().upper()
    if pc_raw:
        if pc_raw not in valid_product_criticalities:
            _add_error(
                errors, row_number, "product_criticality", "VALIDATION",
                f"One of: {', '.join(sorted(valid_product_criticalities))}", pc_raw,
                f"Invalid product_criticality: '{pc_raw}'",
            )
        else:
            validated["product_criticality"] = pc_raw
    else:
        validated["product_criticality"] = None

    # ── Optional: embeddedness_indicators (comma-separated) ──────────────────
    emb_raw = row.get("embeddedness_indicators", "").strip()
    if emb_raw:
        indicators = [e.strip().upper() for e in emb_raw.split(",") if e.strip()]
        invalid = [e for e in indicators if e not in valid_embeddedness_indicators]
        if invalid:
            _add_error(
                errors, row_number, "embeddedness_indicators", "VALIDATION",
                f"Comma-separated values from: {', '.join(sorted(valid_embeddedness_indicators))}",
                emb_raw,
                f"Invalid embeddedness_indicator value(s): {', '.join(invalid)}",
            )
        else:
            validated["embeddedness_indicators"] = indicators
    else:
        validated["embeddedness_indicators"] = None

    # ── Optional: product_subsegment (Taxonomy Layer B — Gap 1) ──────────────
    ps_raw = row.get("product_subsegment", "").strip().upper()
    if ps_raw:
        if ps_raw not in valid_vendor_subsegments:
            _add_error(
                errors, row_number, "product_subsegment", "VALIDATION",
                f"One of: {', '.join(sorted(valid_vendor_subsegments))}", ps_raw,
                f"Invalid product_subsegment: '{ps_raw}'",
            )
        else:
            validated["product_subsegment"] = ps_raw
    else:
        validated["product_subsegment"] = None

    # ── Optional: is_active ───────────────────────────────────────────────────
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

    if len(errors) > row_errors_before:
        return None

    return ValidatedProductCatalogRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_product_catalog_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedProductCatalogRow], list[dict]]:
    """Validate all PRODUCT_CATALOG rows.

    Pre-loads the vendor lookup cache (_LookupCache) to batch vendor name
    resolution and avoid N+1 queries when many products belong to the same vendor.
    Also pre-loads all non-deleted products for upsert key resolution and
    queries taxonomy tables once for all row validations.

    Returns:
        (validated_rows, errors) where validated_rows have resolved vendor_id
        and existing_product_id.
    """
    cache = await _build_lookup_cache(session)
    product_cache = await _build_product_name_cache(session)

    # Pre-load taxonomy codes from DB (replaces module-level enum frozensets)
    valid_product_categories = frozenset(
        row.code for row in await taxonomy_repo.list_product_categories(session)
    )
    valid_delivery_methods = frozenset(
        row.code for row in await taxonomy_repo.list_delivery_methods(session)
    )
    valid_pricing_models = frozenset(
        row.code for row in await taxonomy_repo.list_pricing_models(session)
    )
    valid_product_criticalities = frozenset(
        row.code for row in await taxonomy_repo.list_criticalities(session)
    )
    valid_embeddedness_indicators = frozenset(
        row.code for row in await taxonomy_repo.list_embeddedness_indicators(session)
    )
    valid_vendor_subsegments = frozenset(
        row.code for row in await taxonomy_repo.list_subsegments(session)
    )
    valid_update_frequencies = frozenset(
        row.code for row in await taxonomy_repo.list_update_frequencies(session)
    )

    validated_rows: list[ValidatedProductCatalogRow] = []
    errors: list[dict] = []

    for idx, row in enumerate(rows):
        row_number = idx + 1
        result = _validate_product_catalog_row(
            row, row_number, cache, product_cache, errors,
            valid_product_categories, valid_delivery_methods, valid_pricing_models,
            valid_product_criticalities, valid_embeddedness_indicators, valid_vendor_subsegments,
            valid_update_frequencies,
        )
        if result is not None:
            validated_rows.append(result)

    return validated_rows, errors
