"""Coverage Impact Service for subscription cancellation analysis and alternative product suggestions.

Phase 4c: Coverage-Gap-Aware Rationalisation moat feature.
"""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.contracts.models import Subscription, SubscriptionDependency
from app.domains.vendors import service as vendor_service  # cross-domain service boundary
from app.domains.vendors.models import (  # cross-domain JOIN dependency — repository-style queries only
    VendorProduct,
    ProductCapability,
    ProductCommodityCoverage,
    ProductMarketCoverage,
    ProductDatatypeCoverage,
)
from app.domains.tenants.models import BusinessUnit  # cross-domain JOIN dependency
from app.shared.reference_data import Commodity, DataType  # cross-domain JOIN dependency
from app.domains.taxonomy.models import TaxonomyGeographicMarket  # cross-domain JOIN dependency
from app.domains.overlaps.models import OverlapDimension
from app.domains.overlaps.schemas import (
    CancellationImpactRead,
    CoverageImpactItem,
    AlternativeProductsRead,
    AlternativeProduct,
)
from app.shared.enums import (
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
    1. Get the subscription's product coverage (commodities, pricing markets, datatypes)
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
    sub_data = await _get_subscription_with_coverage(session, subscription_id, tenant_id)
    subscription = sub_data.subscription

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
    commodity_ids = {c.dimension_id for c in sub_data.commodity_coverages}
    market_ids = {g.dimension_id for g in sub_data.market_coverages}
    data_type_ids = {d.dimension_id for d in sub_data.datatype_coverages}

    commodity_name_map: dict[UUID, str] = {}
    if commodity_ids:
        rows = await session.execute(
            select(Commodity.commodity_id, Commodity.commodity_name)
            .where(Commodity.commodity_id.in_(commodity_ids))
        )
        commodity_name_map = {row.commodity_id: row.commodity_name for row in rows}

    market_label_map: dict[str, str] = {}
    if market_ids:
        rows = await session.execute(
            select(TaxonomyGeographicMarket.code, TaxonomyGeographicMarket.label)
            .where(TaxonomyGeographicMarket.code.in_(market_ids))
        )
        market_label_map = {row.code: row.label for row in rows}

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
    for coverage in sub_data.commodity_coverages:
        item_name = commodity_name_map.get(coverage.dimension_id, "")
        impact_item = _analyze_commodity_impact(coverage, item_name, other_subscriptions, ctx)
        _categorize_impact_item(
            impact_item,
            coverage_items_lost,
            coverage_items_degraded,
            coverage_items_maintained,
        )

    # Analyze pricing markets
    for coverage in sub_data.market_coverages:
        item_name = market_label_map.get(coverage.dimension_id, "")
        impact_item = _analyze_market_coverage_impact(coverage, item_name, other_subscriptions, ctx)
        _categorize_impact_item(
            impact_item,
            coverage_items_lost,
            coverage_items_degraded,
            coverage_items_maintained,
        )

    # Analyze datatypes (with depth consideration)
    for coverage in sub_data.datatype_coverages:
        item_name = data_type_name_map.get(coverage.dimension_id, "")
        impact_item = _analyze_datatype_impact(coverage, item_name, other_subscriptions, ctx)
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

    _vendor_id = subscription.vendor_id
    _vendor_identity = await vendor_service.get_vendor_identity(session, _vendor_id)

    product_name_row = await session.execute(
        select(VendorProduct.product_name)
        .where(VendorProduct.product_id == subscription.product_id)
    )
    _product_name = product_name_row.scalar_one_or_none() or ""

    return CancellationImpactRead(
        subscription_id=subscription_id,
        product_name=_product_name,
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
    sub_data = await _get_subscription_with_coverage(session, subscription_id, tenant_id)
    subscription = sub_data.subscription
    current_coverage = _extract_coverage_profile(sub_data)

    # Step 2: Get all available products
    available_products = await _get_available_products(
        session, tenant_id, subscription.product_id
    )

    # Fetch source vendor switching difficulty once (same for all alternatives in this list)
    from app.domains.portfolio_insights import repository as pi_repo  # cross-domain service call
    source_vendor_risk = await pi_repo.get_vendor_risk_score_by_vendor(
        session, tenant_id, subscription.vendor_id
    )
    source_vendor_switching_difficulty = (
        source_vendor_risk.switching_difficulty if source_vendor_risk else None
    )

    # Fetch the current subscription's pricing/license terms once — used for
    # the compatibility bonus applied to each candidate alternative below.
    current_pricing_model = sub_data.subscription.pricing_model
    current_license_structure = sub_data.subscription.license_structure

    # Step 3 & 4: Analyze and filter candidates
    # Phase 2B: Use vendor_service for procurement intel and relationship scores
    alternatives = []
    for product in available_products:
        product_coverage = _extract_product_coverage_profile(product)

        coverage_match_pct = _calculate_coverage_match(
            current_coverage, product_coverage
        )

        # Compatibility bonus (+3 pts for matching pricing model, +2 pts for matching
        # license structure, each capped at 100).  Applied before the threshold check
        # so compatible alternatives are not unfairly filtered out.
        if current_pricing_model and product.pricing_model == current_pricing_model:
            coverage_match_pct = min(Decimal(100), coverage_match_pct + Decimal(3))
        if current_license_structure and product.license_structure == current_license_structure:
            coverage_match_pct = min(Decimal(100), coverage_match_pct + Decimal(2))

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
                    relationship_score=(
                        rel_score.overall_score if rel_score else None
                    ),
                    source_vendor_switching_difficulty=source_vendor_switching_difficulty,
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
    # Phase 2B: Factor switching_difficulty into ranking — lower source vendor
    # switching difficulty means the exit is operationally easier; rank those paths higher.
    # Phase 5: User-validated alternatives (mentioned by real users) rank higher.
    alternatives.sort(
        key=lambda x: (
            x.source_vendor_switching_difficulty if x.source_vendor_switching_difficulty is not None else Decimal("50"),
            -x.coverage_match_pct,
            0 if x.user_validated else 1,  # user-validated ranks before non-validated
            x.estimated_annual_cost if x.estimated_annual_cost is not None else Decimal("999999"),
        )
    )

    current_product_name_row = await session.execute(
        select(VendorProduct.product_name)
        .where(VendorProduct.product_id == subscription.product_id)
    )
    _current_product_name = current_product_name_row.scalar_one_or_none() or ""

    return AlternativeProductsRead(
        subscription_id=subscription_id,
        current_product_name=_current_product_name,
        alternatives=alternatives[:10],  # Top 10
        min_coverage_threshold=min_coverage_pct,
    )


# ─── Context Object ────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _ImpactContext:
    """Pre-fetched context shared across all per-item coverage analyzers.

    Today this holds a subscription-level MC flag only, because
    SubscriptionDependency has no item-FK columns (commodity_id / geographic_market_code /
    data_type_id).  When those columns are added via migration, extend this
    dataclass (e.g. mc_commodity_ids: frozenset[UUID]) and update the check
    inside each analyzer — no function signatures need to change.
    """

    has_mc_dependency: bool


# ─── Helper Functions ──────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _CoverageItem:
    """One coverage row for in-memory comparison (replaces ORM object graph traversal)."""
    dimension_id: UUID | str  # UUID for commodity/datatype; str code for geographic market
    coverage_depth: str | None


@dataclass(frozen=True, slots=True)
class _SubscriptionCoverageData:
    """Pre-fetched coverage data for one subscription, ready for the analysis loops."""
    subscription: Subscription
    commodity_coverages: list[_CoverageItem]
    market_coverages: list[_CoverageItem]
    datatype_coverages: list[_CoverageItem]


async def _fetch_coverage_for_subscription(
    session: AsyncSession, product_id: UUID
) -> tuple[list[_CoverageItem], list[_CoverageItem], list[_CoverageItem]]:
    """Fetch commodity, pricing market, and datatype coverages for one product via SQL JOINs."""
    commodity_rows = await session.execute(
        select(ProductCommodityCoverage.commodity_id, ProductCommodityCoverage.coverage_depth)
        .where(ProductCommodityCoverage.product_id == product_id)
    )
    market_rows = await session.execute(
        select(ProductMarketCoverage.geographic_market_code, ProductMarketCoverage.coverage_depth)
        .where(ProductMarketCoverage.product_id == product_id)
    )
    datatype_rows = await session.execute(
        select(ProductDatatypeCoverage.data_type_id, ProductDatatypeCoverage.coverage_depth)
        .where(ProductDatatypeCoverage.product_id == product_id)
    )
    return (
        [_CoverageItem(r.commodity_id, r.coverage_depth) for r in commodity_rows],
        [_CoverageItem(r.geographic_market_code, r.coverage_depth) for r in market_rows],
        [_CoverageItem(r.data_type_id, r.coverage_depth) for r in datatype_rows],
    )


async def _get_subscription_with_coverage(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> _SubscriptionCoverageData:
    """Get subscription with product coverage data via targeted SQL queries."""
    result = await session.execute(
        select(Subscription)
        .where(
            Subscription.subscription_id == subscription_id,
            Subscription.tenant_id == tenant_id,
            Subscription.deleted_at.is_(None),
        )
    )
    subscription = result.scalar_one_or_none()
    if not subscription:
        raise EntityNotFound("Subscription", subscription_id)

    commodities, markets, datatypes = await _fetch_coverage_for_subscription(
        session, subscription.product_id
    )
    return _SubscriptionCoverageData(
        subscription=subscription,
        commodity_coverages=commodities,
        market_coverages=markets,
        datatype_coverages=datatypes,
    )


async def _get_other_active_subscriptions(
    session: AsyncSession,
    tenant_id: UUID,
    exclude_subscription_id: UUID,
) -> list[_SubscriptionCoverageData]:
    """Get all other active subscriptions with coverage data — batch queries, no N+1."""
    subs_result = await session.execute(
        select(Subscription)
        .where(
            Subscription.tenant_id == tenant_id,
            Subscription.subscription_id != exclude_subscription_id,
            Subscription.subscription_status == SubscriptionStatus.ACTIVE,
            Subscription.deleted_at.is_(None),
        )
    )
    subs = list(subs_result.scalars().all())
    if not subs:
        return []

    # Collect all product_ids and fetch coverage data in three batch queries.
    product_ids = list({s.product_id for s in subs})

    commodity_rows = await session.execute(
        select(
            ProductCommodityCoverage.product_id,
            ProductCommodityCoverage.commodity_id,
            ProductCommodityCoverage.coverage_depth,
        )
        .where(ProductCommodityCoverage.product_id.in_(product_ids))
    )
    market_rows = await session.execute(
        select(
            ProductMarketCoverage.product_id,
            ProductMarketCoverage.geographic_market_code,
            ProductMarketCoverage.coverage_depth,
        )
        .where(ProductMarketCoverage.product_id.in_(product_ids))
    )
    datatype_rows = await session.execute(
        select(
            ProductDatatypeCoverage.product_id,
            ProductDatatypeCoverage.data_type_id,
            ProductDatatypeCoverage.coverage_depth,
        )
        .where(ProductDatatypeCoverage.product_id.in_(product_ids))
    )

    # Build per-product coverage lookup maps.
    commodity_map: dict[UUID, list[_CoverageItem]] = {}
    for r in commodity_rows:
        commodity_map.setdefault(r.product_id, []).append(
            _CoverageItem(r.commodity_id, r.coverage_depth)
        )
    market_map: dict[UUID, list[_CoverageItem]] = {}
    for r in market_rows:
        market_map.setdefault(r.product_id, []).append(
            _CoverageItem(r.geographic_market_code, r.coverage_depth)
        )
    datatype_map: dict[UUID, list[_CoverageItem]] = {}
    for r in datatype_rows:
        datatype_map.setdefault(r.product_id, []).append(
            _CoverageItem(r.data_type_id, r.coverage_depth)
        )

    return [
        _SubscriptionCoverageData(
            subscription=s,
            commodity_coverages=commodity_map.get(s.product_id, []),
            market_coverages=market_map.get(s.product_id, []),
            datatype_coverages=datatype_map.get(s.product_id, []),
        )
        for s in subs
    ]


def _analyze_commodity_impact(
    coverage: _CoverageItem,
    item_name: str,
    other_subscriptions: list[_SubscriptionCoverageData],
    ctx: _ImpactContext,
) -> CoverageImpactItem:
    """Analyze commodity coverage impact — operates on plain _CoverageItem dataclasses."""
    covered_elsewhere = any(
        c.dimension_id == coverage.dimension_id
        for other in other_subscriptions
        for c in other.commodity_coverages
    )
    return CoverageImpactItem(
        dimension=OverlapDimension.COMMODITY,
        item_id=coverage.dimension_id,
        item_name=item_name,
        current_depth=coverage.coverage_depth or None,
        covered_elsewhere=covered_elsewhere,
        alternative_depth=None,
        status="COVERED" if covered_elsewhere else "LOST",
        is_mission_critical=ctx.has_mc_dependency,
    )


def _analyze_market_coverage_impact(
    coverage: _CoverageItem,
    item_name: str,
    other_subscriptions: list[_SubscriptionCoverageData],
    ctx: _ImpactContext,
) -> CoverageImpactItem:
    """Analyze geographic market coverage impact — operates on plain _CoverageItem dataclasses."""
    covered_elsewhere = any(
        g.dimension_id == coverage.dimension_id
        for other in other_subscriptions
        for g in other.market_coverages
    )
    return CoverageImpactItem(
        dimension=OverlapDimension.MARKET,
        item_id=coverage.dimension_id,
        item_name=item_name,
        current_depth=coverage.coverage_depth or None,
        covered_elsewhere=covered_elsewhere,
        alternative_depth=None,
        status="COVERED" if covered_elsewhere else "LOST",
        is_mission_critical=ctx.has_mc_dependency,
    )


def _analyze_datatype_impact(
    coverage: _CoverageItem,
    item_name: str,
    other_subscriptions: list[_SubscriptionCoverageData],
    ctx: _ImpactContext,
) -> CoverageImpactItem:
    """Analyze datatype coverage impact with depth — operates on plain _CoverageItem dataclasses."""
    best_alternative_depth = None
    covered_elsewhere = False

    for other in other_subscriptions:
        for dt in other.datatype_coverages:
            if dt.dimension_id == coverage.dimension_id:
                covered_elsewhere = True
                if best_alternative_depth is None or _depth_order(
                    dt.coverage_depth
                ) > _depth_order(best_alternative_depth):
                    best_alternative_depth = dt.coverage_depth

    if not covered_elsewhere:
        status = "LOST"
    elif _depth_order(best_alternative_depth) < _depth_order(coverage.coverage_depth):
        status = "DEGRADED"
    else:
        status = "COVERED"

    return CoverageImpactItem(
        dimension=OverlapDimension.DATATYPE,
        item_id=coverage.dimension_id,
        item_name=item_name,
        current_depth=coverage.coverage_depth or None,
        covered_elsewhere=covered_elsewhere,
        alternative_depth=best_alternative_depth or None,
        status=status,
        is_mission_critical=ctx.has_mc_dependency,
    )


async def _get_mission_critical_dependencies(
    session: AsyncSession,
    subscription_id: UUID,
    tenant_id: UUID,
) -> list[dict]:
    """Get all MISSION_CRITICAL dependencies with BU name via explicit JOIN."""
    rows = await session.execute(
        select(
            SubscriptionDependency.dependency_type,
            SubscriptionDependency.dependent_process,
            SubscriptionDependency.regulatory_reference,
            BusinessUnit.unit_name,
        )
        .select_from(SubscriptionDependency)
        .outerjoin(
            BusinessUnit,
            BusinessUnit.business_unit_id == SubscriptionDependency.dependent_business_unit_id,
        )
        .where(
            SubscriptionDependency.subscription_id == subscription_id,
            SubscriptionDependency.tenant_id == tenant_id,
            SubscriptionDependency.criticality == "MISSION_CRITICAL",
        )
    )
    return [
        {
            "dependency_type": row.dependency_type,
            "dependent_process": row.dependent_process,
            "business_unit_name": row.unit_name,
            "regulatory_reference": row.regulatory_reference,
        }
        for row in rows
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


def _extract_coverage_profile(sub_data: _SubscriptionCoverageData) -> dict:
    """Extract coverage profile from pre-fetched _SubscriptionCoverageData."""
    return {
        "commodity_ids": {c.dimension_id for c in sub_data.commodity_coverages},
        "market_ids": {g.dimension_id for g in sub_data.market_coverages},
        "datatype_ids": {d.dimension_id for d in sub_data.datatype_coverages},
    }


def _extract_product_coverage_profile(product: VendorProduct) -> dict:
    """Extract coverage profile from a product."""
    return {
        "commodity_ids": {c.commodity_id for c in product.commodity_coverages},
        "market_ids": {g.geographic_market_code for g in product.market_coverages},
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

    IMPORTANT: All three dimensions (commodity, pricing market, datatype) are considered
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
    market_match = len(
        current_coverage["market_ids"] & product_coverage["market_ids"]
    )
    datatype_match = len(
        current_coverage["datatype_ids"] & product_coverage["datatype_ids"]
    )

    # Count totals for each dimension
    commodity_total = len(current_coverage["commodity_ids"])
    market_total = len(current_coverage["market_ids"])
    datatype_total = len(current_coverage["datatype_ids"])

    # Calculate match percentages for each dimension
    commodity_pct = (
        Decimal(commodity_match) / Decimal(commodity_total) * Decimal(100)
        if commodity_total > 0
        else Decimal(0)
    )
    market_pct = (
        Decimal(market_match) / Decimal(market_total) * Decimal(100)
        if market_total > 0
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
    if market_total > 0:
        dimensions_to_consider.append(market_pct)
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


