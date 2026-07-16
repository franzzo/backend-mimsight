"""Reference checks: verify taxonomy codes and reference data IDs are not in use.

Used by:
- Taxonomy service (Gap 1): block deactivation of codes referenced by catalogue data
- Reference router (Gap 1): block deletion of items referenced by coverage data
"""

from uuid import UUID

from sqlalchemy import func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

_MAX_NAMES = 5  # maximum display names to include in structured error references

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
from app.shared.reference_data import (
    Commodity,
    CommodityCategory,
)

# ─── Taxonomy code → catalogue data references ──────────────────────────────

# Scalar columns: (Model, column_attribute, column_name, name_col | None)
# name_col: an attribute on the same model returning a human-readable display
#   name to include in structured error responses. Set to None when no single
#   name column is available (junction tables, multi-hop joins, etc.).
_TAXONOMY_SCALAR_REFS: dict[str, list[tuple]] = {
    "vendor_categories": [
        (Vendor, Vendor.vendor_type, "vendor_type", Vendor.vendor_name),
    ],
    "segments": [
        (Vendor, Vendor.primary_segment, "primary_segment", Vendor.vendor_name),
        (VendorSecondarySegment, VendorSecondarySegment.segment_code, "segment_code", None),
    ],
    "subsegments": [
        (VendorProduct, VendorProduct.product_subsegment, "product_subsegment", VendorProduct.product_name),
    ],
    "product_categories": [
        (VendorProduct, VendorProduct.product_category, "product_category", VendorProduct.product_name),
    ],
    "pricing_models": [
        (VendorProduct, VendorProduct.pricing_model, "pricing_model", VendorProduct.product_name),
        (Subscription, Subscription.pricing_model, "pricing_model", None),  # p122
        (SpendForecast, SpendForecast.pricing_model, "pricing_model", None),  # p123
        (BenchmarkContribution, BenchmarkContribution.pricing_model, "pricing_model", None),  # p135
        (BenchmarkAggregate, BenchmarkAggregate.pricing_model, "pricing_model", None),  # p136
    ],
    "criticalities": [
        (VendorProduct, VendorProduct.product_criticality, "product_criticality", VendorProduct.product_name),
        (SubscriptionDependency, SubscriptionDependency.criticality, "criticality", None),
        (Subscription, Subscription.criticality_override, "criticality_override", None),
    ],
    "dependency_types": [
        (SubscriptionDependency, SubscriptionDependency.dependency_type, "dependency_type", None),
    ],
    "usage_contexts": [
        (TenantSubscriptionEmbeddedness, TenantSubscriptionEmbeddedness.usage_context, "usage_context", None),
    ],
    "delivery_methods": [
        (ProductDeliveryMethod, ProductDeliveryMethod.delivery_method_code, "delivery_method_code", None),
    ],
    "capabilities": [
        (ProductCapability, ProductCapability.capability_code, "capability_code", None),
    ],
    "embeddedness_indicators": [
        (ProductEmbeddednessRating, ProductEmbeddednessRating.indicator_code, "indicator_code", None),
    ],
    "update_frequencies": [
        (VendorProduct, VendorProduct.update_frequency, "update_frequency", VendorProduct.product_name),
    ],
    "market_sectors": [
        (Vendor, Vendor.market_sector, "market_sector", Vendor.vendor_name),
    ],
    "regions": [
        (Vendor, Vendor.primary_region, "primary_region", Vendor.vendor_name),
    ],
    "market_hubs": [
        (ProductMarketCoverage, ProductMarketCoverage.market_hub_code, "market_hub_code", None),
    ],
    # taxonomy_rating_levels (new in p64) — §18.8 L3 deactivation guard
    "rating_levels": [
        (ProductEmbeddednessRating, ProductEmbeddednessRating.rating_code, "rating_code", None),
    ],
    # p103: license_structures — vendor_products.license_structure
    # p122: subscriptions.license_structure added
    # p123: spend_forecasts.license_structure added (snapshot)
    # p152: vendors.license_structure removed (wrong level — Contract+Product, not Vendor)
    "license_structures": [
        (VendorProduct, VendorProduct.license_structure, "license_structure", VendorProduct.product_name),
        (Subscription, Subscription.license_structure, "license_structure", None),
        (SpendForecast, SpendForecast.license_structure, "license_structure", None),  # p123
        (BenchmarkContribution, BenchmarkContribution.license_structure, "license_structure", None),  # p135
        (BenchmarkAggregate, BenchmarkAggregate.license_structure, "license_structure", None),  # p136
    ],
    # p104: regulatory_relevance — subscriptions.regulatory_relevance (tenant-scoped)
    "regulatory_relevance": [
        (Subscription, Subscription.regulatory_relevance, "regulatory_relevance", None),
    ],
    # p105: benchmark_accreditations — vendor_products.benchmark_accreditation
    "benchmark_accreditations": [
        (VendorProduct, VendorProduct.benchmark_accreditation, "benchmark_accreditation", VendorProduct.product_name),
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

    Returns list of {"table": str, "column": str, "count": int, "names": list[str]}.
    Empty list means safe to deactivate.
    """
    refs: list[dict] = []

    for spec in _TAXONOMY_SCALAR_REFS.get(dimension, []):
        model, col, col_name, name_col = spec[0], spec[1], spec[2], spec[3]
        q = select(func.count()).select_from(model).where(col == code)
        if hasattr(model, "deleted_at"):
            q = q.where(model.deleted_at.is_(None))
        count = (await session.execute(q)).scalar_one()
        if count > 0:
            names: list[str] = []
            if name_col is not None:
                names_q = select(name_col).select_from(model).where(col == code)
                if hasattr(model, "deleted_at"):
                    names_q = names_q.where(model.deleted_at.is_(None))
                names_q = names_q.limit(_MAX_NAMES)
                names = list((await session.execute(names_q)).scalars().all())
            refs.append({"table": model.__tablename__, "column": col_name, "count": count, "names": names})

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

    Returns list of {"table": str, "column": str, "count": int, "names": list[str]}.
    Empty list means safe to delete/deactivate. "names" carries up to _MAX_NAMES
    human-readable identifiers of the referencing rows, for a legible error message
    (e.g. product names) instead of a bare table/column/count triple.
    """
    from app.domains.vendors.models import (
        ProductCommodityCoverage,
        ProductDatatypeCoverage,
        VendorProduct,
    )

    refs: list[dict] = []

    if entity_type == "commodity":
        count_q = (
            select(func.count())
            .select_from(ProductCommodityCoverage)
            .where(
                ProductCommodityCoverage.commodity_id == entity_id,
                ProductCommodityCoverage.deleted_at.is_(None),
            )
        )
        count = (await session.execute(count_q)).scalar_one()
        if count > 0:
            names_q = (
                select(VendorProduct.product_name)
                .select_from(ProductCommodityCoverage)
                .join(VendorProduct, VendorProduct.product_id == ProductCommodityCoverage.product_id)
                .where(
                    ProductCommodityCoverage.commodity_id == entity_id,
                    ProductCommodityCoverage.deleted_at.is_(None),
                )
                .limit(_MAX_NAMES)
            )
            names = list((await session.execute(names_q)).scalars().all())
            refs.append({
                "table": "product_commodity_coverages", "column": "commodity_id",
                "count": count, "names": names,
            })

    elif entity_type == "commodity_category":
        count_q = select(func.count()).select_from(Commodity).where(Commodity.category_id == entity_id)
        count = (await session.execute(count_q)).scalar_one()
        if count > 0:
            names_q = (
                select(Commodity.commodity_name)
                .where(Commodity.category_id == entity_id)
                .limit(_MAX_NAMES)
            )
            names = list((await session.execute(names_q)).scalars().all())
            refs.append({
                "table": "commodities", "column": "category_id",
                "count": count, "names": names,
            })

    elif entity_type == "data_type":
        count_q = select(func.count()).select_from(ProductDatatypeCoverage).where(
            ProductDatatypeCoverage.data_type_id == entity_id,
            ProductDatatypeCoverage.deleted_at.is_(None),
        )
        count = (await session.execute(count_q)).scalar_one()
        if count > 0:
            refs.append({
                "table": "product_datatype_coverages", "column": "data_type_id",
                "count": count, "names": [],
            })

    return refs
