"""Coverage Impact Service for subscription cancellation analysis and alternative product suggestions.

Phase 4c: Coverage-Gap-Aware Rationalisation moat feature.
"""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domains.contracts.models import Subscription, SubscriptionDependency
from app.domains.vendors import service as vendor_service  # cross-domain service boundary
from app.domains.vendors.models import (  # cross-domain JOIN dependency — repository-style queries only
    VendorProduct,
    ProductCapability,
)
from app.shared.reference_data import Commodity, DataType, Geography  # cross-domain JOIN dependency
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
    SwitchingDifficulty,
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

    # Step 3: Pre-fetch MC dependencies once — single DB call, not one per item.
    # The result serves two purposes:
    #   (a) has_mc_dependency flag applied uniformly to every coverage item
    #   (b) mission_critical_dependencies list returned in the final response
    # Granularity is subscription-level until SubscriptionDependency gains item-FK columns.
    dependencies = await _get_mission_critical_dependencies(session, subscription_id, tenant_id)
    ctx = _ImpactContext(has_mc_dependency=len(dependencies) > 0)

    # Pre-fetch coverage item names in three batch queries (no N+1).
    # The hybrid_properties commodity_name/geography_name/data_type_name were removed
    # from the coverage ORM models (cross-domain relationship refactor); names are now
    # fetched explicitly here and passed into the synchronous analyzer functions.
    commodity_ids = {c.commodity_id for c in subscription.product.commodity_coverages}
    geography_ids = {g.geography_id for g in subscription.product.geography_coverages}
    data_type_ids = {d.data_type_id for d in subscription.product.datatype_coverages}

    commodity_name_map: dict[UUID, str] = {}
    if commodity_ids:
        rows = await session.execute(
            select(Commodity.commodity_id, Commodity.commodity_name)
            .where(Commodity.commodity_id.in_(commodity_ids))
        )
        commodity_name_map = {row.commodity_id: row.commodity_name for row in rows}

    geography_name_map: dict[UUID, str] = {}
    if geography_ids:
        rows = await session.execute(
            select(Geography.geography_id, Geography.geography_name)
            .where(Geography.geography_id.in_(geography_ids))
        )
        geography_name_map = {row.geography_id: row.geography_name for row in rows}

    data_type_name_map: dict[UUID, str] = {}
    if data_type_ids:
        rows = await session.execute(
            select(DataType.data_type_id, DataType.label)
            .where(DataType.data_type_id.in_(data_type_ids))
        )
        data_type_name_map = {row.data_type_id: row.label for row in rows}

    # Step 4: Analyze each coverage item (synchronous — no per-item DB queries)
    coverage_items_lost = []
    coverage_items_degraded = []
    coverage_items_maintained = []

    # Analyze commodities
    for commodity in subscription.product.commodity_coverages:
        item_name = commodity_name_map.get(commodity.commodity_id, "")
        impact_item = _analyze_commodity_impact(commodity, item_name, other_subscriptions, ctx)
        _categorize_impact_item(
            impact_item,
            coverage_items_lost,
            coverage_items_degraded,
            coverage_items_maintained,
        )

    # Analyze geographies
    for geography in subscription.product.geography_coverages:
        item_name = geography_name_map.get(geography.geography_id, "")
        impact_item = _analyze_geography_impact(geography, item_name, other_subscriptions, ctx)
        _categorize_impact_item(
            impact_item,
            coverage_items_lost,
            coverage_items_degraded,
            coverage_items_maintained,
        )

    # Analyze datatypes (with depth consideration)
    for datatype in subscription.product.datatype_coverages:
        item_name = data_type_name_map.get(datatype.data_type_id, "")
        impact_item = _analyze_datatype_impact(datatype, item_name, other_subscriptions, ctx)
        _categorize_impact_item(
            impact_item,
            coverage_items_lost,
            coverage_items_degraded,
            coverage_items_maintained,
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

    _vendor_id = subscription.product.vendor_id
    _vendor_identity = await vendor_service.get_vendor_identity(session, _vendor_id)
    return CancellationImpactRead(
        subscription_id=subscription_id,
        product_name=subscription.product.product_name,
        vendor_name=_vendor_identity.vendor_name if _vendor_identity else "",
        vendor_id=_vendor_id,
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
    # Phase 2B: Use vendor_service for procurement intel and relationship scores
    alternatives = []
    for product in available_products:
        product_coverage = _extract_product_coverage_profile(product)

        coverage_match_pct = _calculate_coverage_match(
            current_coverage, product_coverage
        )
        coverage_gap_pct = Decimal(100) - coverage_match_pct

        if coverage_match_pct >= min_coverage_pct:
            cost_result = await _estimate_product_cost(
                session, product.product_id, tenant_id
            )
            if cost_result is not None:
                estimated_cost, cost_currency = cost_result
            else:
                estimated_cost, cost_currency = None, None

            capabilities = await _compare_capabilities(
                session, subscription.product_id, product.product_id
            )

            # Phase 2B: Enrich with vendor procurement intel and relationship score
            procurement_intel = await vendor_service.get_vendor_procurement_intel(
                session, product.vendor_id
            )
            rel_score = await vendor_service.get_latest_vendor_relationship_score(
                session, product.vendor_id, tenant_id
            )

            alternatives.append(
                AlternativeProduct(
                    product_id=product.product_id,
                    product_name=product.product_name,
                    vendor_id=product.vendor_id,
                    vendor_name=product.vendor_name,
                    coverage_match_pct=coverage_match_pct,
                    coverage_gap_pct=coverage_gap_pct,
                    estimated_annual_cost=estimated_cost,
                    currency_code=cost_currency,
                    capabilities_comparison=capabilities,
                    typical_discount_range_low=(
                        procurement_intel.typical_discount_range_low
                        if procurement_intel else None
                    ),
                    typical_discount_range_high=(
                        procurement_intel.typical_discount_range_high
                        if procurement_intel else None
                    ),
                    switching_difficulty=(
                        procurement_intel.switching_difficulty
                        if procurement_intel else None
                    ),
                    relationship_score=(
                        rel_score.overall_score if rel_score else None
                    ),
                )
            )

    # Phase 5: Enrich alternatives with attestation-reported user signals.
    # Products mentioned by real users as alternatives get a validation boost.
    from app.domains.attestations import repository as attestation_repo

    attestation_alternatives = await attestation_repo.get_alternative_product_signals(
        session, tenant_id, subscription_ids=[subscription_id]
    )
    # Build lookup: alternative_product_id -> mention_count
    attest_by_product: dict[UUID, int] = {
        a.alternative_product_id: a.mention_count for a in attestation_alternatives
    }

    for alt in alternatives:
        mention_count = attest_by_product.get(alt.product_id, 0)
        if mention_count > 0:
            alt.user_validated = True
            alt.user_mention_count = mention_count

    # Step 5: Rank alternatives.
    # Phase 2B: Factor switching_difficulty into ranking — prefer vendors that are
    # easier to switch TO (lower switching difficulty = better recommendation).
    # Phase 5: User-validated alternatives (mentioned by real users) rank higher.
    alternatives.sort(
        key=lambda x: (
            -x.coverage_match_pct,
            0 if x.user_validated else 1,  # user-validated ranks before non-validated
            _switching_difficulty_order(x.switching_difficulty),
            x.estimated_annual_cost or Decimal("999999"),
        )
    )

    return AlternativeProductsRead(
        subscription_id=subscription_id,
        current_product_name=subscription.product.product_name,
        alternatives=alternatives[:10],  # Top 10
        min_coverage_threshold=min_coverage_pct,
    )


# ─── Context Object ────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _ImpactContext:
    """Pre-fetched context shared across all per-item coverage analyzers.

    Today this holds a subscription-level MC flag only, because
    SubscriptionDependency has no item-FK columns (commodity_id / geography_id /
    data_type_id).  When those columns are added via migration, extend this
    dataclass (e.g. mc_commodity_ids: frozenset[UUID]) and update the check
    inside each analyzer — no function signatures need to change.
    """

    has_mc_dependency: bool


# ─── Helper Functions ──────────────────────────────────────────────────────────


async def _get_subscription_with_coverage(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> Subscription:
    """Get subscription with product coverage relationships pre-loaded."""
    stmt = (
        select(Subscription)
        .where(
            Subscription.subscription_id == subscription_id,
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
        )
        .options(
            selectinload(Subscription.product).selectinload(VendorProduct.commodity_coverages),
            selectinload(Subscription.product).selectinload(VendorProduct.geography_coverages),
            selectinload(Subscription.product).selectinload(VendorProduct.datatype_coverages),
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
    """Get all other active subscriptions with coverage pre-loaded — prevents N+1."""
    stmt = (
        select(Subscription)
        .where(
            Subscription.tenant_id == tenant_id,
            Subscription.subscription_id != exclude_subscription_id,
            Subscription.subscription_status == SubscriptionStatus.ACTIVE,
            Subscription.deleted_at.is_(None),
        )
        .options(
            selectinload(Subscription.product).selectinload(VendorProduct.commodity_coverages),
            selectinload(Subscription.product).selectinload(VendorProduct.geography_coverages),
            selectinload(Subscription.product).selectinload(VendorProduct.datatype_coverages),
        )
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


def _analyze_commodity_impact(
    commodity_coverage,
    item_name: str,
    other_subscriptions: list[Subscription],
    ctx: _ImpactContext,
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

    status = "COVERED" if covered_elsewhere else "LOST"

    return CoverageImpactItem(
        dimension=OverlapDimension.COMMODITY,
        item_id=commodity_coverage.commodity_id,
        item_name=item_name,
        current_depth=commodity_coverage.coverage_depth
        if commodity_coverage.coverage_depth
        else None,
        covered_elsewhere=covered_elsewhere,
        alternative_depth=None,
        status=status,
        is_mission_critical=ctx.has_mc_dependency,
    )


def _analyze_geography_impact(
    geography_coverage,
    item_name: str,
    other_subscriptions: list[Subscription],
    ctx: _ImpactContext,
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

    status = "COVERED" if covered_elsewhere else "LOST"

    return CoverageImpactItem(
        dimension=OverlapDimension.GEOGRAPHY,
        item_id=geography_coverage.geography_id,
        item_name=item_name,
        current_depth=geography_coverage.coverage_depth
        if geography_coverage.coverage_depth
        else None,
        covered_elsewhere=covered_elsewhere,
        alternative_depth=None,
        status=status,
        is_mission_critical=ctx.has_mc_dependency,
    )


def _analyze_datatype_impact(
    datatype_coverage,
    item_name: str,
    other_subscriptions: list[Subscription],
    ctx: _ImpactContext,
) -> CoverageImpactItem:
    """Analyze datatype coverage impact with depth consideration.

    Returns:
        CoverageImpactItem with:
        - status: "COVERED" | "DEGRADED" | "LOST"
        - covered_elsewhere: bool
        - alternative_depth: depth from best alternative
    """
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

    if not covered_elsewhere:
        status = "LOST"
    elif _depth_order(best_alternative_depth) < _depth_order(current_depth):
        status = "DEGRADED"
    else:
        status = "COVERED"

    return CoverageImpactItem(
        dimension=OverlapDimension.DATATYPE,
        item_id=datatype_coverage.data_type_id,
        item_name=item_name,
        current_depth=current_depth if current_depth else None,
        covered_elsewhere=covered_elsewhere,
        alternative_depth=best_alternative_depth if best_alternative_depth else None,
        status=status,
        is_mission_critical=ctx.has_mc_dependency,
    )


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
) -> tuple[Decimal, str] | None:
    """Estimate annual cost for a product.

    Uses average cost from existing subscriptions for this product.
    Returns (avg_cost, currency_code) tuple, or None when no subscriptions exist.
    currency_code is taken from the first matching subscription (same filter).
    """
    base_filter = (
        Subscription.product_id == product_id,
        Subscription.subscription_status == SubscriptionStatus.ACTIVE,
        Subscription.deleted_at.is_(None),
    )

    stmt_avg = select(func.avg(Subscription.annual_cost)).where(*base_filter)
    result_avg = await session.execute(stmt_avg)
    avg_cost = result_avg.scalar_one_or_none()

    if avg_cost is None:
        return None

    stmt_currency = (
        select(Subscription.currency_code)
        .where(*base_filter)
        .limit(1)
    )
    result_currency = await session.execute(stmt_currency)
    currency_code = result_currency.scalar_one_or_none() or "USD"

    return Decimal(str(avg_cost)), currency_code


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
    stmt_current = select(ProductCapability.capability_code).where(
        ProductCapability.product_id == current_product_id
    )
    stmt_alternative = select(ProductCapability.capability_code).where(
        ProductCapability.product_id == alternative_product_id
    )

    current_caps = set((await session.execute(stmt_current)).scalars().all())
    alt_caps = set((await session.execute(stmt_alternative)).scalars().all())

    return {
        "current_only": list(current_caps - alt_caps),
        "alternative_only": list(alt_caps - current_caps),
        "shared": list(current_caps & alt_caps),
    }


# Phase 2B: Switching difficulty ordering for recommendation ranking
_SWITCHING_DIFFICULTY_ORDER: dict[str, int] = {
    SwitchingDifficulty.LOW.value: 1,
    SwitchingDifficulty.MEDIUM.value: 2,
    SwitchingDifficulty.HIGH.value: 3,
    SwitchingDifficulty.VERY_HIGH.value: 4,
}


def _switching_difficulty_order(difficulty: str | None) -> int:
    """Return numeric order for switching difficulty (lower = easier to switch to).

    Unknown or None values sort last (highest order) so vendors with known
    switching difficulty are preferred over unknowns.
    """
    return _SWITCHING_DIFFICULTY_ORDER.get(difficulty or "", 5)
