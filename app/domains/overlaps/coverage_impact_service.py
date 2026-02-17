"""Coverage Impact Service for subscription cancellation analysis and alternative product suggestions.

Phase 4c: Coverage-Gap-Aware Rationalisation moat feature.
"""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import Subscription, SubscriptionDependency
from app.domains.vendors.models import (
    VendorProduct,
    ProductCapability,
    ProductCommodityCoverage,
    ProductGeographyCoverage,
    ProductDatatypeCoverage,
)
from app.domains.overlaps.models import OverlapDimension
from app.domains.overlaps.schemas import (
    CancellationImpactRead,
    CoverageImpactItem,
    AlternativeProductsRead,
    AlternativeProduct,
)
from app.shared.enums import (
    Criticality,
    DatatypeCoverageDepth,
    SubscriptionStatus,
)
from app.core.exceptions import EntityNotFound


# ─── Main Public Functions ────────────────────────────────────────────────────


async def compute_cancellation_impact(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> CancellationImpactRead:
    """Compute what-if impact of cancelling a subscription.

    Algorithm:
    1. Get the subscription's product coverage (commodities, geographies, datatypes)
    2. For each coverage item:
       a. Check if ANY other active subscription covers it
       b. If yes, compare depth (for datatypes)
       c. Check if item has mission-critical dependency
       d. Categorize as: COVERED, DEGRADED, or LOST
    3. Get all MISSION_CRITICAL dependencies for this subscription
    4. Calculate coverage loss percentage
    5. Return structured impact analysis

    Returns:
        CancellationImpactRead with:
        - coverage_items_lost: Items with no alternative coverage
        - coverage_items_degraded: Items covered at lower depth
        - coverage_items_maintained: Items fully covered elsewhere
        - mission_critical_dependencies: List of critical uses
        - total_items_affected: Count of lost + degraded items
        - coverage_loss_percentage: % of portfolio affected
    """
    # Step 1: Get subscription's product and coverage
    subscription = await _get_subscription_with_coverage(session, subscription_id, tenant_id)

    # Step 2: Get all other active subscriptions for tenant
    other_subscriptions = await _get_other_active_subscriptions(
        session, tenant_id, subscription_id
    )

    # Step 3: Analyze each coverage item
    coverage_items_lost = []
    coverage_items_degraded = []
    coverage_items_maintained = []

    # Analyze commodities
    for commodity in subscription.product.commodity_coverages:
        impact_item = await _analyze_commodity_impact(
            session, commodity, other_subscriptions, tenant_id, subscription_id
        )
        _categorize_impact_item(
            impact_item,
            coverage_items_lost,
            coverage_items_degraded,
            coverage_items_maintained,
        )

    # Analyze geographies
    for geography in subscription.product.geography_coverages:
        impact_item = await _analyze_geography_impact(
            session, geography, other_subscriptions, tenant_id, subscription_id
        )
        _categorize_impact_item(
            impact_item,
            coverage_items_lost,
            coverage_items_degraded,
            coverage_items_maintained,
        )

    # Analyze datatypes (with depth consideration)
    for datatype in subscription.product.datatype_coverages:
        impact_item = await _analyze_datatype_impact(
            session, datatype, other_subscriptions, tenant_id, subscription_id
        )
        _categorize_impact_item(
            impact_item,
            coverage_items_lost,
            coverage_items_degraded,
            coverage_items_maintained,
        )

    # Step 4: Get mission-critical dependencies
    dependencies = await _get_mission_critical_dependencies(
        session, subscription_id, tenant_id
    )

    # Step 5: Calculate metrics
    total_items = (
        len(coverage_items_lost)
        + len(coverage_items_degraded)
        + len(coverage_items_maintained)
    )
    total_affected = len(coverage_items_lost) + len(coverage_items_degraded)
    coverage_loss_pct = (
        Decimal(total_affected) / Decimal(total_items) * Decimal(100)
        if total_items > 0
        else Decimal(0)
    )

    return CancellationImpactRead(
        subscription_id=subscription_id,
        product_name=subscription.product.product_name,
        vendor_name=subscription.product.vendor.vendor_name,
        coverage_items_lost=coverage_items_lost,
        coverage_items_degraded=coverage_items_degraded,
        coverage_items_maintained=coverage_items_maintained,
        mission_critical_dependencies=dependencies,
        total_items_affected=total_affected,
        coverage_loss_percentage=coverage_loss_pct,
    )


async def find_alternative_products(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
    min_coverage_pct: Decimal = Decimal("85"),
) -> AlternativeProductsRead:
    """Find alternative products that could replace a subscription.

    Algorithm:
    1. Get current subscription's coverage profile
    2. Get all available products (not currently subscribed)
    3. For each candidate product:
       a. Calculate coverage match % (how much it covers)
       b. Calculate coverage gap % (what it doesn't cover)
       c. Get estimated annual cost (from similar subscriptions or indicative pricing)
       d. Compare capabilities (from ProductCapability records)
    4. Filter candidates with coverage_match >= min_coverage_pct
    5. Rank by: coverage_match DESC, cost ASC
    6. Return top 10 alternatives

    Returns:
        AlternativeProductsRead with ranked alternatives
    """
    # Step 1: Get current subscription coverage
    subscription = await _get_subscription_with_coverage(session, subscription_id, tenant_id)
    current_coverage = _extract_coverage_profile(subscription)

    # Step 2: Get all available products
    available_products = await _get_available_products(
        session, tenant_id, subscription.product_id
    )

    # Step 3 & 4: Analyze and filter candidates
    alternatives = []
    for product in available_products:
        product_coverage = _extract_product_coverage_profile(product)

        coverage_match_pct = _calculate_coverage_match(
            current_coverage, product_coverage
        )
        coverage_gap_pct = Decimal(100) - coverage_match_pct

        if coverage_match_pct >= min_coverage_pct:
            estimated_cost = await _estimate_product_cost(
                session, product.product_id, tenant_id
            )
            capabilities = await _compare_capabilities(
                session, subscription.product_id, product.product_id
            )

            alternatives.append(
                AlternativeProduct(
                    product_id=product.product_id,
                    product_name=product.product_name,
                    vendor_id=product.vendor_id,
                    vendor_name=product.vendor.vendor_name,
                    coverage_match_pct=coverage_match_pct,
                    coverage_gap_pct=coverage_gap_pct,
                    estimated_annual_cost=estimated_cost,
                    capabilities_comparison=capabilities,
                )
            )

    # Step 5: Rank alternatives
    alternatives.sort(
        key=lambda x: (-x.coverage_match_pct, x.estimated_annual_cost or Decimal("999999"))
    )

    return AlternativeProductsRead(
        subscription_id=subscription_id,
        current_product_name=subscription.product.product_name,
        alternatives=alternatives[:10],  # Top 10
        min_coverage_threshold=min_coverage_pct,
    )


# ─── Helper Functions ──────────────────────────────────────────────────────────


async def _get_subscription_with_coverage(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> Subscription:
    """Get subscription with product and all coverage relationships loaded."""
    stmt = (
        select(Subscription)
        .where(
            Subscription.subscription_id == subscription_id,
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
        )
    )
    result = await session.execute(stmt)
    subscription = result.scalar_one_or_none()

    if not subscription:
        raise EntityNotFound("Subscription", subscription_id)

    return subscription


async def _get_other_active_subscriptions(
    session: AsyncSession,
    tenant_id: UUID,
    exclude_subscription_id: UUID,
) -> list[Subscription]:
    """Get all other active subscriptions for the tenant."""
    stmt = select(Subscription).where(
        Subscription.tenant_id == tenant_id,
        Subscription.subscription_id != exclude_subscription_id,
        Subscription.subscription_status == SubscriptionStatus.ACTIVE,
        Subscription.deleted_at.is_(None),
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def _analyze_commodity_impact(
    session: AsyncSession,
    commodity_coverage,
    other_subscriptions: list[Subscription],
    tenant_id: UUID,
    subscription_id: UUID,
) -> CoverageImpactItem:
    """Analyze commodity coverage impact.

    Returns:
        CoverageImpactItem with status: "COVERED" | "LOST"
    """
    covered_elsewhere = False

    for sub in other_subscriptions:
        for comm in sub.product.commodity_coverages:
            if comm.commodity_id == commodity_coverage.commodity_id:
                covered_elsewhere = True
                break
        if covered_elsewhere:
            break

    # Determine status
    status = "COVERED" if covered_elsewhere else "LOST"

    # Check for mission-critical flag
    is_mission_critical = await _check_mission_critical_dependency(
        session, commodity_coverage.commodity_id, OverlapDimension.COMMODITY, tenant_id, subscription_id
    )

    return CoverageImpactItem(
        dimension=OverlapDimension.COMMODITY,
        item_id=commodity_coverage.commodity_id,
        item_name=commodity_coverage.commodity_name,
        current_depth=commodity_coverage.coverage_depth
        if commodity_coverage.coverage_depth
        else None,
        covered_elsewhere=covered_elsewhere,
        alternative_depth=None,
        status=status,
        is_mission_critical=is_mission_critical,
    )


async def _analyze_geography_impact(
    session: AsyncSession,
    geography_coverage,
    other_subscriptions: list[Subscription],
    tenant_id: UUID,
    subscription_id: UUID,
) -> CoverageImpactItem:
    """Analyze geography coverage impact.

    Returns:
        CoverageImpactItem with status: "COVERED" | "LOST"
    """
    covered_elsewhere = False

    for sub in other_subscriptions:
        for geo in sub.product.geography_coverages:
            if geo.geography_id == geography_coverage.geography_id:
                covered_elsewhere = True
                break
        if covered_elsewhere:
            break

    # Determine status
    status = "COVERED" if covered_elsewhere else "LOST"

    # Check for mission-critical flag
    is_mission_critical = await _check_mission_critical_dependency(
        session, geography_coverage.geography_id, OverlapDimension.GEOGRAPHY, tenant_id, subscription_id
    )

    return CoverageImpactItem(
        dimension=OverlapDimension.GEOGRAPHY,
        item_id=geography_coverage.geography_id,
        item_name=geography_coverage.geography_name,
        current_depth=geography_coverage.coverage_depth
        if geography_coverage.coverage_depth
        else None,
        covered_elsewhere=covered_elsewhere,
        alternative_depth=None,
        status=status,
        is_mission_critical=is_mission_critical,
    )


async def _analyze_datatype_impact(
    session: AsyncSession,
    datatype_coverage,
    other_subscriptions: list[Subscription],
    tenant_id: UUID,
    subscription_id: UUID,
) -> CoverageImpactItem:
    """Analyze datatype coverage impact with depth consideration.

    Returns:
        CoverageImpactItem with:
        - status: "COVERED" | "DEGRADED" | "LOST"
        - covered_elsewhere: bool
        - alternative_depth: depth from best alternative
    """
    # Check if other subscriptions cover this datatype
    current_depth = datatype_coverage.coverage_depth
    best_alternative_depth = None
    covered_elsewhere = False

    for sub in other_subscriptions:
        for dt in sub.product.datatype_coverages:
            if dt.data_type_id == datatype_coverage.data_type_id:
                covered_elsewhere = True
                if best_alternative_depth is None or _depth_order(
                    dt.coverage_depth
                ) > _depth_order(best_alternative_depth):
                    best_alternative_depth = dt.coverage_depth

    # Determine status
    if not covered_elsewhere:
        status = "LOST"
    elif _depth_order(best_alternative_depth) < _depth_order(current_depth):
        status = "DEGRADED"
    else:
        status = "COVERED"

    # Check for mission-critical flag
    is_mission_critical = await _check_mission_critical_dependency(
        session, datatype_coverage.data_type_id, OverlapDimension.DATATYPE, tenant_id, subscription_id
    )

    return CoverageImpactItem(
        dimension=OverlapDimension.DATATYPE,
        item_id=datatype_coverage.data_type_id,
        item_name=datatype_coverage.data_type_name,
        current_depth=current_depth if current_depth else None,
        covered_elsewhere=covered_elsewhere,
        alternative_depth=best_alternative_depth if best_alternative_depth else None,
        status=status,
        is_mission_critical=is_mission_critical,
    )


async def _check_mission_critical_dependency(
    session: AsyncSession,
    item_id: UUID,
    dimension: OverlapDimension,
    tenant_id: UUID,
    subscription_id: UUID,
) -> bool:
    """Check if a coverage item has a mission-critical dependency.

    Note: This is a simplified check. In a real implementation, you might want
    to have a more sophisticated way to link dependencies to specific coverage items.
    For now, we just check if the subscription has ANY mission-critical dependencies.
    """
    stmt = (
        select(func.count(SubscriptionDependency.dependency_id))
        .where(
            SubscriptionDependency.subscription_id == subscription_id,
            SubscriptionDependency.tenant_id == tenant_id,
            SubscriptionDependency.criticality == Criticality.MISSION_CRITICAL,
        )
    )
    result = await session.execute(stmt)
    count = result.scalar_one()
    return count > 0


async def _get_mission_critical_dependencies(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> list[dict]:
    """Get all MISSION_CRITICAL dependencies for a subscription."""
    stmt = select(SubscriptionDependency).where(
        SubscriptionDependency.subscription_id == subscription_id,
        SubscriptionDependency.tenant_id == tenant_id,
        SubscriptionDependency.criticality == Criticality.MISSION_CRITICAL,
    )
    result = await session.execute(stmt)
    dependencies = result.scalars().all()

    return [
        {
            "dependency_type": dep.dependency_type.value,
            "dependent_process": dep.dependent_process,
            "business_unit_name": dep.business_unit_name,
            "regulatory_reference": dep.regulatory_reference,
        }
        for dep in dependencies
    ]


def _categorize_impact_item(
    impact_item: CoverageImpactItem,
    lost_items: list[CoverageImpactItem],
    degraded_items: list[CoverageImpactItem],
    maintained_items: list[CoverageImpactItem],
) -> None:
    """Categorize impact item into the appropriate list."""
    if impact_item.status == "LOST":
        lost_items.append(impact_item)
    elif impact_item.status == "DEGRADED":
        degraded_items.append(impact_item)
    else:  # COVERED
        maintained_items.append(impact_item)


def _depth_order(depth) -> int:
    """Return numeric order for depth comparison."""
    order = {
        DatatypeCoverageDepth.BASIC: 1,
        DatatypeCoverageDepth.STANDARD: 2,
        DatatypeCoverageDepth.ADVANCED: 3,
        DatatypeCoverageDepth.COMPREHENSIVE: 4,
    }
    return order.get(depth, 0)


# ─── Alternative Products Helper Functions ────────────────────────────────────


def _extract_coverage_profile(subscription: Subscription) -> dict:
    """Extract coverage profile from a subscription's product."""
    return {
        "commodity_ids": {
            c.commodity_id for c in subscription.product.commodity_coverages
        },
        "geography_ids": {
            g.geography_id for g in subscription.product.geography_coverages
        },
        "datatype_ids": {d.data_type_id for d in subscription.product.datatype_coverages},
    }


def _extract_product_coverage_profile(product: VendorProduct) -> dict:
    """Extract coverage profile from a product."""
    return {
        "commodity_ids": {c.commodity_id for c in product.commodity_coverages},
        "geography_ids": {g.geography_id for g in product.geography_coverages},
        "datatype_ids": {d.data_type_id for d in product.datatype_coverages},
    }


async def _get_available_products(
    session: AsyncSession,
    tenant_id: UUID,
    exclude_product_id: UUID,
) -> list[VendorProduct]:
    """Get all available products (not currently subscribed by tenant).

    For simplicity, we return all active products except the current one.
    In a more sophisticated implementation, you might filter out products
    that the tenant already subscribes to.
    """
    stmt = select(VendorProduct).where(
        VendorProduct.product_id != exclude_product_id,
        VendorProduct.is_active == True,  # noqa: E712
        VendorProduct.deleted_at.is_(None),
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


def _calculate_coverage_match(
    current_coverage: dict,
    product_coverage: dict,
) -> Decimal:
    """Calculate coverage match percentage.

    Calculates what percentage of the current coverage is matched by the product.
    Uses a weighted average across all three dimensions.

    IMPORTANT: All three dimensions (commodity, geography, datatype) are considered
    equally important. If the current subscription has coverage in a dimension but
    the alternative product has 0% match in that dimension, it penalizes the overall
    match score. This prevents products with missing critical dimensions from
    appearing as good alternatives.

    Returns:
        Decimal: Coverage match percentage (0-100). Returns 0 if current has no coverage.
    """
    # Count matches for each dimension
    commodity_match = len(
        current_coverage["commodity_ids"] & product_coverage["commodity_ids"]
    )
    geography_match = len(
        current_coverage["geography_ids"] & product_coverage["geography_ids"]
    )
    datatype_match = len(
        current_coverage["datatype_ids"] & product_coverage["datatype_ids"]
    )

    # Count totals for each dimension
    commodity_total = len(current_coverage["commodity_ids"])
    geography_total = len(current_coverage["geography_ids"])
    datatype_total = len(current_coverage["datatype_ids"])

    # Calculate match percentages for each dimension
    commodity_pct = (
        Decimal(commodity_match) / Decimal(commodity_total) * Decimal(100)
        if commodity_total > 0
        else Decimal(0)
    )
    geography_pct = (
        Decimal(geography_match) / Decimal(geography_total) * Decimal(100)
        if geography_total > 0
        else Decimal(0)
    )
    datatype_pct = (
        Decimal(datatype_match) / Decimal(datatype_total) * Decimal(100)
        if datatype_total > 0
        else Decimal(0)
    )

    # FIX: Count all dimensions that current subscription has coverage in
    # If current subscription has coverage in a dimension, it MUST be matched
    dimensions_to_consider = []
    if commodity_total > 0:
        dimensions_to_consider.append(commodity_pct)
    if geography_total > 0:
        dimensions_to_consider.append(geography_pct)
    if datatype_total > 0:
        dimensions_to_consider.append(datatype_pct)

    if not dimensions_to_consider:
        # Current subscription has no coverage at all
        return Decimal(0)

    # Weighted average: sum all dimension percentages and divide by count
    # This ensures products with 0% match in any dimension get penalized
    total_pct = sum(dimensions_to_consider)
    return (total_pct / Decimal(len(dimensions_to_consider))).quantize(
        Decimal("0.01")
    )


async def _estimate_product_cost(
    session: AsyncSession,
    product_id: UUID,
    tenant_id: UUID,
) -> Decimal | None:
    """Estimate annual cost for a product.

    Uses average cost from existing subscriptions for this product.
    If no subscriptions exist, returns None.
    """
    stmt = (
        select(func.avg(Subscription.annual_cost))
        .where(
            Subscription.product_id == product_id,
            Subscription.subscription_status == SubscriptionStatus.ACTIVE,
            Subscription.deleted_at.is_(None),
        )
    )
    result = await session.execute(stmt)
    avg_cost = result.scalar_one_or_none()

    return Decimal(str(avg_cost)) if avg_cost else None


async def _compare_capabilities(
    session: AsyncSession,
    current_product_id: UUID,
    alternative_product_id: UUID,
) -> dict:
    """Compare capabilities between current and alternative products.

    Returns:
        {
            "current_only": ["EXCEL_INTEGRATION", "MOBILE_ACCESS"],
            "alternative_only": ["API_ACCESS", "REAL_TIME_DATA"],
            "shared": ["CHARTING", "EXPORT_FORMATS"]
        }
    """
    # Get capabilities for both products
    stmt_current = select(ProductCapability.capability_type).where(
        ProductCapability.product_id == current_product_id
    )
    stmt_alternative = select(ProductCapability.capability_type).where(
        ProductCapability.product_id == alternative_product_id
    )

    current_caps = set((await session.execute(stmt_current)).scalars().all())
    alt_caps = set((await session.execute(stmt_alternative)).scalars().all())

    return {
        "current_only": [c.value for c in current_caps - alt_caps],
        "alternative_only": [c.value for c in alt_caps - current_caps],
        "shared": [c.value for c in current_caps & alt_caps],
    }
