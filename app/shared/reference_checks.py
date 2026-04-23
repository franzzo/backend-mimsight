"""Reference checks: verify taxonomy codes and reference data IDs are not in use.

Used by:
- Taxonomy service (Gap 1): block deactivation of codes referenced by catalogue data
- Reference router (Gap 1): block deletion of items referenced by coverage data
"""

from uuid import UUID

from sqlalchemy import func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.portfolio_insights.models import (
    ProductEmbeddednessProfile,
    TenantSubscriptionEmbeddedness,
)
from app.domains.vendors.models import (
    ProductCapability,
    ProductDeliveryMethod,
    Vendor,
    VendorProduct,
    VendorSecondarySegment,
    VendorSwitchingDifficultyCondition,
)
from app.shared.reference_data import (
    Commodity,
    CommodityCategory,
    Geography,
    GeographyRegion,
)

# ─── Taxonomy code → catalogue data references ──────────────────────────────

# Scalar columns: (Model, column_attribute, column_name)
_TAXONOMY_SCALAR_REFS: dict[str, list[tuple]] = {
    "vendor_categories": [
        (Vendor, Vendor.vendor_type, "vendor_type"),
    ],
    "segments": [
        (Vendor, Vendor.primary_segment, "primary_segment"),
        (VendorSecondarySegment, VendorSecondarySegment.segment_code, "segment_code"),
    ],
    "subsegments": [
        (VendorProduct, VendorProduct.product_subsegment, "product_subsegment"),
    ],
    "product_categories": [
        (VendorProduct, VendorProduct.product_category, "product_category"),
    ],
    "pricing_models": [
        (Vendor, Vendor.pricing_by_market_data, "pricing_by_market_data"),
        (Vendor, Vendor.pricing_by_terminal, "pricing_by_terminal"),
        (Vendor, Vendor.pricing_by_region, "pricing_by_region"),
        (Vendor, Vendor.pricing_by_enterprise, "pricing_by_enterprise"),
        (VendorProduct, VendorProduct.pricing_model, "pricing_model"),
    ],
    "criticalities": [
        (VendorProduct, VendorProduct.product_criticality, "product_criticality"),
    ],
    "usage_contexts": [
        (VendorSwitchingDifficultyCondition, VendorSwitchingDifficultyCondition.usage_context, "usage_context"),
        # portfolio_insights — §18.8 L3 deactivation guard
        (ProductEmbeddednessProfile, ProductEmbeddednessProfile.usage_context, "usage_context"),
        (TenantSubscriptionEmbeddedness, TenantSubscriptionEmbeddedness.usage_context, "usage_context"),
    ],
    "delivery_methods": [
        (ProductDeliveryMethod, ProductDeliveryMethod.delivery_method_code, "delivery_method_code"),
    ],
    "capabilities": [
        (ProductCapability, ProductCapability.capability_code, "capability_code"),
    ],
    "embeddedness_indicators": [],
    "update_frequencies": [
        (VendorProduct, VendorProduct.update_frequency, "update_frequency"),
    ],
    "market_sectors": [
        (Vendor, Vendor.market_sector, "market_sector"),
    ],
    "regions": [
        (Vendor, Vendor.primary_region, "primary_region"),
        (GeographyRegion, GeographyRegion.taxonomy_region_code, "taxonomy_region_code"),
    ],
    # taxonomy_rating_levels (new in p64) — §18.8 L3 deactivation guard
    "rating_levels": [
        (ProductEmbeddednessProfile, ProductEmbeddednessProfile.api_integrated, "api_integrated"),
        (ProductEmbeddednessProfile, ProductEmbeddednessProfile.used_in_model, "used_in_model"),
        (ProductEmbeddednessProfile, ProductEmbeddednessProfile.benchmark_dependency, "benchmark_dependency"),
        (ProductEmbeddednessProfile, ProductEmbeddednessProfile.reporting_dependency, "reporting_dependency"),
        (TenantSubscriptionEmbeddedness, TenantSubscriptionEmbeddedness.api_integrated_override, "api_integrated_override"),
        (TenantSubscriptionEmbeddedness, TenantSubscriptionEmbeddedness.used_in_model_override, "used_in_model_override"),
        (TenantSubscriptionEmbeddedness, TenantSubscriptionEmbeddedness.benchmark_dependency_override, "benchmark_dependency_override"),
        (TenantSubscriptionEmbeddedness, TenantSubscriptionEmbeddedness.reporting_dependency_override, "reporting_dependency_override"),
    ],
}

# ARRAY columns: (Model, array_column_attribute, column_name)
# Note: secondary_segments was formerly an ARRAY column here.
# It is now a junction table (VendorSecondarySegment) with FK enforcement,
# and is checked via _TAXONOMY_SCALAR_REFS["segments"] above.
_TAXONOMY_ARRAY_REFS: dict[str, list[tuple]] = {
    "segments": [],
    "delivery_methods": [],  # delivery_method[] replaced by product_delivery_methods junction table
    "embeddedness_indicators": [
        (VendorProduct, VendorProduct.embeddedness_indicators, "embeddedness_indicators"),
    ],
}


async def check_taxonomy_code_references(
    session: AsyncSession,
    dimension: str,
    code: str,
) -> list[dict]:
    """Check if a taxonomy code is referenced by active catalogue data.

    Returns list of {"table": str, "column": str, "count": int}.
    Empty list means safe to deactivate.
    """
    refs: list[dict] = []

    for model, col, col_name in _TAXONOMY_SCALAR_REFS.get(dimension, []):
        q = select(func.count()).select_from(model).where(col == code)
        if hasattr(model, "deleted_at"):
            q = q.where(model.deleted_at.is_(None))
        count = (await session.execute(q)).scalar_one()
        if count > 0:
            refs.append({"table": model.__tablename__, "column": col_name, "count": count})

    for model, arr_col, col_name in _TAXONOMY_ARRAY_REFS.get(dimension, []):
        q = select(func.count()).select_from(model).where(
            literal(code).any(arr_col),
            model.deleted_at.is_(None),
        )
        count = (await session.execute(q)).scalar_one()
        if count > 0:
            refs.append({"table": model.__tablename__, "column": col_name, "count": count})

    return refs


# ─── Reference data ID → coverage data references ───────────────────────────

async def check_reference_data_references(
    session: AsyncSession,
    entity_type: str,
    entity_id: UUID,
) -> list[dict]:
    """Check if a reference data item is referenced by coverage or child data.

    Returns list of {"table": str, "column": str, "count": int}.
    Empty list means safe to delete.
    """
    from app.domains.vendors.models import (
        ProductCommodityCoverage,
        ProductDatatypeCoverage,
        ProductGeographyCoverage,
    )

    refs: list[dict] = []

    checks: dict[str, list[tuple]] = {
        "commodity": [
            (ProductCommodityCoverage, ProductCommodityCoverage.commodity_id, "commodity_id"),
        ],
        "geography": [
            (ProductGeographyCoverage, ProductGeographyCoverage.geography_id, "geography_id"),
        ],
        "data_type": [
            (ProductDatatypeCoverage, ProductDatatypeCoverage.data_type_id, "data_type_id"),
        ],
        "commodity_category": [
            (Commodity, Commodity.category_id, "category_id"),
        ],
        "geography_region": [
            (Geography, Geography.region_id, "region_id"),
        ],
    }

    for model, col, col_name in checks.get(entity_type, []):
        q = select(func.count()).select_from(model).where(col == entity_id)
        if hasattr(model, "deleted_at"):
            q = q.where(model.deleted_at.is_(None))
        count = (await session.execute(q)).scalar_one()
        if count > 0:
            refs.append({"table": model.__tablename__, "column": col_name, "count": count})

    return refs
