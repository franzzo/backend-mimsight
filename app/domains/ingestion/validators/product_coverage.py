"""Validation logic for PRODUCT_COVERAGE template rows.

Validates coverage mapping rows for three shared catalog tables:
  - product_commodity_coverages  (coverage_type == COMMODITY)
  - product_market_coverages     (coverage_type == MARKET)
  - product_datatype_coverages   (coverage_type == DATATYPE)

Pre-loads vendor/product/commodity/market/data_type lookups once per batch
to avoid N+1 queries.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.row_models.product_coverage import ValidatedProductCoverageRow
from app.domains.ingestion.validators.base import _add_error, _build_lookup_cache
from app.domains.vendors.models import ProductCommodityCoverage, ProductDatatypeCoverage, ProductMarketCoverage
from app.domains.taxonomy.models import TaxonomyGeographicMarket
from app.shared.enums import CommodityCoverageDepth, DatatypeCoverageDepth, MarketCoverageDepth
from app.shared.reference_data import Commodity, DataType

_VALID_COVERAGE_TYPES = frozenset({"COMMODITY", "MARKET", "DATATYPE"})

_VALID_COMMODITY_DEPTHS = frozenset(e.value for e in CommodityCoverageDepth)
_VALID_MARKET_DEPTHS = frozenset(e.value for e in MarketCoverageDepth)
_VALID_DATATYPE_DEPTHS = frozenset(e.value for e in DatatypeCoverageDepth)


# ─── Pre-load helpers ─────────────────────────────────────────────────────────


async def _build_commodity_cache(
    session: AsyncSession,
) -> dict[str, UUID]:
    """Pre-load all commodities keyed by lower-cased commodity_name."""
    result = await session.execute(select(Commodity.commodity_name, Commodity.commodity_id))
    return {name.lower(): cid for name, cid in result.all()}


async def _build_market_cache(
    session: AsyncSession,
) -> dict[str, str]:
    """Pre-load all geographic markets keyed by lower-cased label, returning code."""
    result = await session.execute(select(TaxonomyGeographicMarket.label, TaxonomyGeographicMarket.code))
    return {name.lower(): code for name, code in result.all()}


async def _build_datatype_cache(
    session: AsyncSession,
) -> dict[str, UUID]:
    """Pre-load all data types keyed by lower-cased label."""
    result = await session.execute(select(DataType.label, DataType.data_type_id))
    return {name.lower(): did for name, did in result.all()}


async def _build_existing_commodity_coverage_cache(
    session: AsyncSession,
) -> dict[tuple[UUID, UUID], UUID]:
    """Pre-load non-deleted commodity coverages keyed by (product_id, commodity_id)."""
    result = await session.execute(
        select(
            ProductCommodityCoverage.product_id,
            ProductCommodityCoverage.commodity_id,
            ProductCommodityCoverage.id,
        ).where(ProductCommodityCoverage.deleted_at.is_(None))
    )
    return {(pid, cid): rid for pid, cid, rid in result.all()}


async def _build_existing_market_coverage_cache(
    session: AsyncSession,
) -> dict[tuple[UUID, str], UUID]:
    """Pre-load non-deleted market coverages keyed by (product_id, geographic_market_code)."""
    result = await session.execute(
        select(
            ProductMarketCoverage.product_id,
            ProductMarketCoverage.geographic_market_code,
            ProductMarketCoverage.id,
        ).where(ProductMarketCoverage.deleted_at.is_(None))
    )
    return {(pid, code): rid for pid, code, rid in result.all()}


async def _build_existing_datatype_coverage_cache(
    session: AsyncSession,
) -> dict[tuple[UUID, UUID], UUID]:
    """Pre-load non-deleted datatype coverages keyed by (product_id, data_type_id)."""
    result = await session.execute(
        select(
            ProductDatatypeCoverage.product_id,
            ProductDatatypeCoverage.data_type_id,
            ProductDatatypeCoverage.id,
        ).where(ProductDatatypeCoverage.deleted_at.is_(None))
    )
    return {(pid, did): rid for pid, did, rid in result.all()}


# ─── Per-row validator ────────────────────────────────────────────────────────


def _validate_product_coverage_row(
    row: dict[str, str],
    row_number: int,
    cache,  # _LookupCache
    commodity_cache: dict[str, UUID],
    market_cache: dict[str, str],
    datatype_cache: dict[str, UUID],
    existing_commodity_cache: dict[tuple[UUID, UUID], UUID],
    existing_market_cache: dict[tuple[UUID, str], UUID],
    existing_datatype_cache: dict[tuple[UUID, UUID], UUID],
    errors: list[dict],
) -> ValidatedProductCoverageRow | None:
    """Validate a single PRODUCT_COVERAGE row.

    Returns ValidatedProductCoverageRow with resolved IDs, or None if any
    validation errors were found for this row.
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
                    "Ensure the vendor exists before uploading coverage, "
                    "or upload via VENDOR_CATALOG first."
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
                        "Ensure the product exists before uploading coverage, "
                        "or upload via PRODUCT_CATALOG first."
                    ),
                )
            else:
                product_id = product.product_id
                validated["product_id"] = product_id

    # ── Required: coverage_type ───────────────────────────────────────────────
    coverage_type = row.get("coverage_type", "").strip().upper()
    if not coverage_type:
        _add_error(
            errors, row_number, "coverage_type", "REQUIRED",
            "COMMODITY, MARKET, or DATATYPE", "",
            "coverage_type is required",
        )
    elif coverage_type not in _VALID_COVERAGE_TYPES:
        _add_error(
            errors, row_number, "coverage_type", "VALIDATION",
            "COMMODITY, MARKET, or DATATYPE", coverage_type,
            f"Invalid coverage_type: '{coverage_type}'",
        )
    else:
        validated["coverage_type"] = coverage_type

    # ── Required: item_name → resolve item_id / item_code based on coverage_type ──
    item_name = row.get("item_name", "").strip()
    item_id: UUID | None = None
    item_code: str | None = None
    if not item_name:
        _add_error(
            errors, row_number, "item_name", "REQUIRED",
            "Name of the commodity, geographic market, or data type", "",
            "item_name is required",
        )
    elif coverage_type in _VALID_COVERAGE_TYPES:
        validated["item_name"] = item_name
        if coverage_type == "COMMODITY":
            item_id = commodity_cache.get(item_name.lower())
            if item_id is None:
                _add_error(
                    errors, row_number, "item_name", "REFERENTIAL_INTEGRITY",
                    "Existing commodity_name in the commodities reference table", item_name,
                    f"Commodity '{item_name}' not found in the reference data.",
                )
            else:
                validated["item_id"] = item_id
        elif coverage_type == "MARKET":
            item_code = market_cache.get(item_name.lower())
            if item_code is None:
                _add_error(
                    errors, row_number, "item_name", "REFERENTIAL_INTEGRITY",
                    "Existing label in the taxonomy_geographic_markets table", item_name,
                    f"Geographic market '{item_name}' not found in the reference data.",
                )
            else:
                validated["item_code"] = item_code
        else:  # DATATYPE
            item_id = datatype_cache.get(item_name.lower())
            if item_id is None:
                _add_error(
                    errors, row_number, "item_name", "REFERENTIAL_INTEGRITY",
                    "Existing label in the taxonomy_data_types reference table", item_name,
                    f"Data type '{item_name}' not found in the reference data.",
                )
            else:
                validated["item_id"] = item_id

    # ── Required: coverage_depth — validated per coverage_type ────────────────
    depth_raw = row.get("coverage_depth", "").strip().upper()
    if not depth_raw:
        _add_error(
            errors, row_number, "coverage_depth", "REQUIRED",
            "Coverage depth value appropriate for coverage_type", "",
            "coverage_depth is required",
        )
    elif coverage_type in _VALID_COVERAGE_TYPES:
        if coverage_type == "COMMODITY":
            valid_depths = _VALID_COMMODITY_DEPTHS
        elif coverage_type == "MARKET":
            valid_depths = _VALID_MARKET_DEPTHS
        else:  # DATATYPE
            valid_depths = _VALID_DATATYPE_DEPTHS

        if depth_raw not in valid_depths:
            _add_error(
                errors, row_number, "coverage_depth", "VALIDATION",
                f"One of: {', '.join(sorted(valid_depths))}", depth_raw,
                f"Invalid coverage_depth '{depth_raw}' for coverage_type '{coverage_type}'",
            )
        else:
            validated["coverage_depth"] = depth_raw

    # ── Optional: notes ───────────────────────────────────────────────────────
    validated["notes"] = row.get("notes", "").strip() or None

    # ── Resolve existing_coverage_id for upsert ───────────────────────────────
    existing_coverage_id: UUID | None = None
    if product_id is not None and coverage_type in _VALID_COVERAGE_TYPES:
        if coverage_type == "COMMODITY" and item_id is not None:
            existing_coverage_id = existing_commodity_cache.get((product_id, item_id))
        elif coverage_type == "MARKET" and item_code is not None:
            existing_coverage_id = existing_market_cache.get((product_id, item_code))
        elif coverage_type == "DATATYPE" and item_id is not None:
            existing_coverage_id = existing_datatype_cache.get((product_id, item_id))
    validated["existing_coverage_id"] = existing_coverage_id

    if len(errors) > row_errors_before:
        return None

    return ValidatedProductCoverageRow(**validated)


# ─── Public API ───────────────────────────────────────────────────────────────


async def validate_product_coverage_rows(
    session: AsyncSession,
    rows: list[dict[str, str]],
) -> tuple[list[ValidatedProductCoverageRow], list[dict]]:
    """Validate all PRODUCT_COVERAGE rows.

    Pre-loads vendor/product lookup cache and commodity/market/data_type
    reference caches to batch all DB lookups before per-row validation.

    Returns:
        (validated_rows, errors) where validated_rows have resolved IDs.
    """
    cache = await _build_lookup_cache(session)
    commodity_cache = await _build_commodity_cache(session)
    market_cache = await _build_market_cache(session)
    datatype_cache = await _build_datatype_cache(session)
    existing_commodity_cache = await _build_existing_commodity_coverage_cache(session)
    existing_market_cache = await _build_existing_market_coverage_cache(session)
    existing_datatype_cache = await _build_existing_datatype_coverage_cache(session)

    validated_rows: list[ValidatedProductCoverageRow] = []
    errors: list[dict] = []
    # Within-batch deduplication: tracks (product_id, item_id_or_code) pairs already seen
    # in this CSV. The existing_*_cache only reflects rows already in the DB;
    # it cannot detect a second occurrence of the same pair within the same upload.
    seen_in_batch: set[tuple] = set()

    for idx, row in enumerate(rows):
        row_number = idx + 1
        result = _validate_product_coverage_row(
            row, row_number, cache,
            commodity_cache, market_cache, datatype_cache,
            existing_commodity_cache, existing_market_cache, existing_datatype_cache,
            errors,
        )
        if result is not None:
            batch_key = (result.product_id, result.item_id if result.item_id is not None else result.item_code)
            if batch_key in seen_in_batch:
                _add_error(
                    errors, row_number, "item_name", "DUPLICATE_IN_BATCH",
                    "Each product-coverage combination must appear at most once per upload",
                    result.item_name,
                    (
                        f"Duplicate row: '{result.item_name}' ({result.coverage_type}) "
                        f"already appears earlier in this upload for '{result.product_name}'. "
                        "Remove the duplicate row and re-upload."
                    ),
                )
            else:
                seen_in_batch.add(batch_key)
                validated_rows.append(result)

    return validated_rows, errors
