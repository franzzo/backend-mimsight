"""Pre-flight taxonomy/reference data validation for ingestion.

Runs BEFORE row-by-row validation. Scans all distinct taxonomy/reference
values in the uploaded CSV, bulk-checks them against the DB, and fails fast
with a complete summary of ALL missing values.

This prevents the user from uploading a 500-row CSV only to discover on
row 1 that a taxonomy code is missing, fixing it, re-uploading, and then
discovering another missing code on row 2.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.shared.enums import TemplateType
from app.domains.taxonomy import repository as taxonomy_repo
from app.shared.reference_data import Commodity, DataType
from app.domains.taxonomy.models import TaxonomyGeographicMarket


async def run_preflight_check(
    session: AsyncSession,
    template_type: TemplateType,
    rows: list[dict[str, str]],
) -> list[str]:
    """Run pre-flight taxonomy/reference data validation.

    Returns a list of human-readable error strings. Empty list = all clear.
    """
    if template_type == TemplateType.VENDOR_CATALOG:
        return await _preflight_vendor_catalog(session, rows)
    if template_type == TemplateType.PRODUCT_CATALOG:
        return await _preflight_product_catalog(session, rows)
    if template_type == TemplateType.PRODUCT_COVERAGE:
        return await _preflight_product_coverage(session, rows)
    if template_type == TemplateType.PRODUCT_DELIVERY_METHODS:
        return await _preflight_product_delivery_methods(session, rows)
    return []


def _collect_values(rows: list[dict], column: str) -> set[str]:
    """Collect distinct non-empty stripped values from a CSV column."""
    values = set()
    for row in rows:
        v = row.get(column, "").strip()
        if v:
            values.add(v)
    return values


def _collect_array_values(rows: list[dict], column: str) -> set[str]:
    """Collect distinct non-empty values from a CSV column that contains comma-separated lists."""
    values = set()
    for row in rows:
        raw = row.get(column, "").strip()
        if raw:
            for item in raw.split(","):
                item = item.strip()
                if item:
                    values.add(item)
    return values


async def _preflight_vendor_catalog(
    session: AsyncSession, rows: list[dict]
) -> list[str]:
    errors: list[str] = []

    vendor_categories = _collect_values(rows, "vendor_type")
    segments = _collect_values(rows, "primary_segment") | _collect_array_values(rows, "secondary_segments")
    market_sectors = _collect_values(rows, "market_sector")
    regions = _collect_values(rows, "primary_region")
    pricing_values = set()
    for col in ("pricing_by_market_data", "pricing_by_terminal", "pricing_by_region", "pricing_by_enterprise"):
        pricing_values |= _collect_values(rows, col)

    if vendor_categories:
        valid = {r.code for r in await taxonomy_repo.list_vendor_categories(session, include_inactive=False)}
        missing = vendor_categories - valid
        if missing:
            errors.append(f"Unknown vendor_type values: {', '.join(sorted(missing))}")

    if segments:
        valid = {r.code for r in await taxonomy_repo.list_segments(session, include_inactive=False)}
        missing = segments - valid
        if missing:
            errors.append(f"Unknown segment values: {', '.join(sorted(missing))}")

    if market_sectors:
        valid = {r.code for r in await taxonomy_repo.list_market_sectors(session, include_inactive=False)}
        missing = market_sectors - valid
        if missing:
            errors.append(f"Unknown market_sector values: {', '.join(sorted(missing))}")

    if regions:
        valid = {r.code for r in await taxonomy_repo.list_regions(session, include_inactive=False)}
        missing = regions - valid
        if missing:
            errors.append(f"Unknown primary_region values: {', '.join(sorted(missing))}")

    if pricing_values:
        valid = {r.code for r in await taxonomy_repo.list_pricing_models(session, include_inactive=False)}
        missing = pricing_values - valid
        if missing:
            errors.append(f"Unknown pricing_model values: {', '.join(sorted(missing))}")

    return errors


async def _preflight_product_catalog(
    session: AsyncSession, rows: list[dict]
) -> list[str]:
    errors: list[str] = []

    product_categories = _collect_values(rows, "product_category")
    pricing_models = _collect_values(rows, "pricing_model")
    criticalities = _collect_values(rows, "product_criticality")
    subsegments = _collect_values(rows, "product_subsegment")
    update_frequencies = _collect_values(rows, "update_frequency")
    license_structures = _collect_values(rows, "license_structure")
    benchmark_accreditations = _collect_values(rows, "benchmark_accreditation")

    checks = [
        (product_categories, taxonomy_repo.list_product_categories, "product_category"),
        (pricing_models, taxonomy_repo.list_pricing_models, "pricing_model"),
        (criticalities, taxonomy_repo.list_criticalities, "product_criticality"),
        (subsegments, taxonomy_repo.list_subsegments, "product_subsegment"),
        (update_frequencies, taxonomy_repo.list_update_frequencies, "update_frequency"),
        (license_structures, taxonomy_repo.list_license_structures, "license_structure"),
        (benchmark_accreditations, taxonomy_repo.list_benchmark_accreditations, "benchmark_accreditation"),
    ]

    for values, repo_fn, field_name in checks:
        if values:
            valid = {r.code for r in await repo_fn(session, include_inactive=False)}
            missing = values - valid
            if missing:
                errors.append(f"Unknown {field_name} values: {', '.join(sorted(missing))}")

    return errors


async def _preflight_product_coverage(
    session: AsyncSession, rows: list[dict]
) -> list[str]:
    """Check commodity, pricing market, and data type names exist in reference tables."""
    errors: list[str] = []

    commodity_names: set[str] = set()
    market_labels: set[str] = set()
    datatype_names: set[str] = set()

    for row in rows:
        coverage_type = row.get("coverage_type", "").strip().upper()
        item_name = row.get("item_name", "").strip()
        if not item_name:
            continue
        if coverage_type == "COMMODITY":
            commodity_names.add(item_name.lower())
        elif coverage_type == "MARKET":
            market_labels.add(item_name.lower())
        elif coverage_type == "DATATYPE":
            datatype_names.add(item_name.lower())

    if commodity_names:
        result = await session.execute(select(Commodity.commodity_name))
        valid = {name.lower() for (name,) in result.all()}
        missing = commodity_names - valid
        if missing:
            errors.append(f"Unknown commodity names: {', '.join(sorted(missing))}")

    if market_labels:
        result = await session.execute(select(TaxonomyGeographicMarket.label))
        valid = {name.lower() for (name,) in result.all()}
        missing = market_labels - valid
        if missing:
            errors.append(f"Unknown market labels: {', '.join(sorted(missing))}")

    if datatype_names:
        result = await session.execute(select(DataType.label))
        valid = {name.lower() for (name,) in result.all()}
        missing = datatype_names - valid
        if missing:
            errors.append(f"Unknown data type names: {', '.join(sorted(missing))}")

    return errors


async def _preflight_product_delivery_methods(
    session: AsyncSession, rows: list[dict]
) -> list[str]:
    errors: list[str] = []

    delivery_method_codes = _collect_values(rows, "delivery_method_code")
    if delivery_method_codes:
        valid = {r.code for r in await taxonomy_repo.list_delivery_methods(session, include_inactive=False)}
        missing = delivery_method_codes - valid
        if missing:
            errors.append(f"Unknown delivery_method_code values: {', '.join(sorted(missing))}")

    return errors
