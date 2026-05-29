"""Reference checks: verify taxonomy codes and reference data IDs are not in use.

Used by:
- Taxonomy service (Gap 1): block deactivation of codes referenced by catalogue data
- Reference router (Gap 1): block deletion of items referenced by coverage data
"""

from uuid import UUID

from sqlalchemy import func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.portfolio_insights.models import (
    ProductEmbeddednessRating,
    TenantSubscriptionEmbeddedness,
)
from app.domains.benchmarks.models import BenchmarkAggregate, BenchmarkContribution  # cross-domain reference checks
from app.domains.budget.models import SpendForecast  # cross-domain reference checks
from app.domains.contracts.models import Subscription, SubscriptionDependency  # cross-domain reference checks
from app.domains.vendors.models import (
    ProductCapability,
    ProductDeliveryMethod,
    ProductMarketCoverage,
    Vendor,
    VendorProduct,
    VendorSecondarySegment,
)
from app.domains.taxonomy.models import TaxonomyGeographicMarket  # cross-domain reference check
from app.shared.reference_data import (
    Commodity,
    CommodityCategory,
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
        (Subscription, Subscription.pricing_model, "pricing_model"),  # p122
        (SpendForecast, SpendForecast.pricing_model, "pricing_model"),  # p123
        (BenchmarkContribution, BenchmarkContribution.pricing_model, "pricing_model"),  # p135
        (BenchmarkAggregate, BenchmarkAggregate.pricing_model, "pricing_model"),  # p136
    ],
    "criticalities": [
        (VendorProduct, VendorProduct.product_criticality, "product_criticality"),
        (SubscriptionDependency, SubscriptionDependency.criticality, "criticality"),
        (Subscription, Subscription.criticality_override, "criticality_override"),
    ],
    "dependency_types": [
        (SubscriptionDependency, SubscriptionDependency.dependency_type, "dependency_type"),
    ],
    "usage_contexts": [
        (TenantSubscriptionEmbeddedness, TenantSubscriptionEmbeddedness.usage_context, "usage_context"),
    ],
    "delivery_methods": [
        (ProductDeliveryMethod, ProductDeliveryMethod.delivery_method_code, "delivery_method_code"),
    ],
    "capabilities": [
        (ProductCapability, ProductCapability.capability_code, "capability_code"),
    ],
    "embeddedness_indicators": [
        (ProductEmbeddednessRating, ProductEmbeddednessRating.indicator_code, "indicator_code"),
    ],
    "update_frequencies": [
        (VendorProduct, VendorProduct.update_frequency, "update_frequency"),
    ],
    "market_sectors": [
        (Vendor, Vendor.market_sector, "market_sector"),
    ],
    "regions": [
        (Vendor, Vendor.primary_region, "primary_region"),
        (TaxonomyGeographicMarket, TaxonomyGeographicMarket.region_code, "region_code"),
    ],
    "geographic_markets": [
        (ProductMarketCoverage, ProductMarketCoverage.geographic_market_code, "geographic_market_code"),
    ],
    # taxonomy_rating_levels (new in p64) — §18.8 L3 deactivation guard
    "rating_levels": [
        (ProductEmbeddednessRating, ProductEmbeddednessRating.rating_code, "rating_code"),
    ],
    # p103: license_structures — vendor_products.license_structure
    # p121: vendors.license_structure added
    # p122: subscriptions.license_structure added
    # p123: spend_forecasts.license_structure added (snapshot)
    "license_structures": [
        (VendorProduct, VendorProduct.license_structure, "license_structure"),
        (Vendor, Vendor.license_structure, "license_structure"),
        (Subscription, Subscription.license_structure, "license_structure"),
        (SpendForecast, SpendForecast.license_structure, "license_structure"),  # p123
        (BenchmarkContribution, BenchmarkContribution.license_structure, "license_structure"),  # p135
        (BenchmarkAggregate, BenchmarkAggregate.license_structure, "license_structure"),  # p136
    ],
    # p104: regulatory_relevance — subscriptions.regulatory_relevance (tenant-scoped)
    "regulatory_relevance": [
        (Subscription, Subscription.regulatory_relevance, "regulatory_relevance"),
    ],
    # p105: benchmark_accreditations — vendor_products.benchmark_accreditation
    "benchmark_accreditations": [
        (VendorProduct, VendorProduct.benchmark_accreditation, "benchmark_accreditation"),
    ],
}

# ARRAY columns: (Model, array_column_attribute, column_name)
# Note: secondary_segments was formerly an ARRAY column here.
# It is now a junction table (VendorSecondarySegment) with FK enforcement,
# and is checked via _TAXONOMY_SCALAR_REFS["segments"] above.
_TAXONOMY_ARRAY_REFS: dict[str, list[tuple]] = {
    "segments": [],
    "delivery_methods": [],  # delivery_method[] replaced by product_delivery_methods junction table
    "embeddedness_indicators": [],  # column dropped in p71; no live DB refs remain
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
    )

    refs: list[dict] = []

    checks: dict[str, list[tuple]] = {
        "commodity": [
            (ProductCommodityCoverage, ProductCommodityCoverage.commodity_id, "commodity_id"),
        ],
        "data_type": [
            (ProductDatatypeCoverage, ProductDatatypeCoverage.data_type_id, "data_type_id"),
        ],
        "commodity_category": [
            (Commodity, Commodity.category_id, "category_id"),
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
