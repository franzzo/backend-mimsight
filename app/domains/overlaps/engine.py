"""Pure computation engine for overlap detection — NO database access.

Implements:
  R-OVL-01  Coverage overlap computation (Jaccard similarity)
  R-OVL-02  Severity classification
  R-CST-04  Savings estimation
  Phase 4b: Coverage depth comparison and detail storage
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from app.shared.enums import DatatypeCoverageDepth, DepthComparison, OverlapSeverity

TWO_PLACES = Decimal("0.01")

# Phase 2B: Product criticality weight for overlap risk scoring.
# Higher weight = more critical to the business = higher risk when overlapping.
CRITICALITY_WEIGHT: dict[str, int] = {
    "COMPLIANCE_REQUIRED": 4,
    "CONTRACT_BENCHMARK": 4,
    "OPERATIONAL_SIGNAL": 3,
    "STRATEGIC_PLANNING": 2,
    "RESEARCH_ONLY": 1,
    "NICE_TO_HAVE": 0,
}

# Depth ordering for datatype coverage comparison (Phase 4b)
DEPTH_ORDER = {
    DatatypeCoverageDepth.BASIC: 1,
    DatatypeCoverageDepth.STANDARD: 2,
    DatatypeCoverageDepth.ADVANCED: 3,
    DatatypeCoverageDepth.COMPREHENSIVE: 4,
}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CoverageSet:
    """Extracted coverage IDs for a single subscription.

    ``annual_cost`` must be pre-normalised to the tenant's reporting currency
    by the caller (overlaps/service.py) before constructing this object.
    Cross-currency arithmetic in the pure engine is forbidden (Monetary Rule 2).
    """

    subscription_id: UUID
    product_id: UUID
    annual_cost: Decimal          # reporting-currency amount — caller must normalise
    currency_code: str = "USD"    # reporting currency of annual_cost (for reference only)
    commodity_ids: frozenset[UUID] = field(default_factory=frozenset)
    market_ids: frozenset[str] = field(default_factory=frozenset)  # geographic_market_code strings
    datatype_ids: frozenset[UUID] = field(default_factory=frozenset)
    # Phase 4b: datatype depth mapping {datatype_id: DatatypeCoverageDepth}
    datatype_depths: dict[UUID, DatatypeCoverageDepth] = field(default_factory=dict)
    # Phase 2B: product criticality and embeddedness for risk scoring
    product_criticality: str | None = None
    embeddedness_count: int = 0
    # Subscription-level pricing and license terms (taxonomy string codes)
    pricing_model: str | None = None
    license_structure: str | None = None


@dataclass
class OverlapUsageContext:
    """Usage and attestation signals for a subscription pair — used to adjust overlap severity.

    Populated from the latest UsageRecord per subscription (if available).
    sub_a/sub_b correspond to subscription_a_id / subscription_b_id in the OverlapResult.
    """
    sub_a_utilisation_pct: Decimal | None
    sub_b_utilisation_pct: Decimal | None
    sub_a_dominant_frequency: str | None  # from attestation signal (e.g. "NEVER", "DAILY")
    sub_b_dominant_frequency: str | None


@dataclass(frozen=True, slots=True)
class OverlapWeights:
    """Tenant-configurable weights and thresholds for overlap scoring."""

    commodity_weight: Decimal = Decimal("0.45")
    market_weight: Decimal = Decimal("0.30")
    datatype_weight: Decimal = Decimal("0.25")
    critical_threshold: int = 75
    high_threshold: int = 60
    medium_threshold: int = 40
    critical_cost_threshold: Decimal = Decimal("50000.00")
    high_cost_threshold: Decimal = Decimal("100000.00")


@dataclass(frozen=True, slots=True)
class OverlapResult:
    """Result of a pairwise overlap computation."""

    subscription_a_id: UUID
    subscription_b_id: UUID
    product_a_id: UUID
    product_b_id: UUID
    commodity_overlap_pct: Decimal
    market_overlap_pct: Decimal
    datatype_overlap_pct: Decimal
    composite_overlap_score: Decimal
    overlap_severity: OverlapSeverity
    combined_annual_cost: Decimal
    potential_savings_low: Decimal | None
    potential_savings_high: Decimal | None
    # Phase 4b: Shared coverage items for detail storage
    shared_commodity_ids: frozenset[UUID] = field(default_factory=frozenset)
    shared_market_ids: frozenset[str] = field(default_factory=frozenset)
    shared_datatype_ids: frozenset[UUID] = field(default_factory=frozenset)
    # Phase 4b: Datatype depth information
    datatype_depth_info: dict[UUID, tuple[DatatypeCoverageDepth | None, DatatypeCoverageDepth | None, DepthComparison]] = field(default_factory=dict)
    # Pricing and license match flags (True only when both sides are non-null and equal)
    pricing_model_match: bool = False
    license_structure_match: bool = False
    # Raw code values — needed for taxonomy lookup in _store_overlap_details
    pricing_model_a: str | None = None
    pricing_model_b: str | None = None
    license_structure_a: str | None = None
    license_structure_b: str | None = None


# ---------------------------------------------------------------------------
# Pure computation functions
# ---------------------------------------------------------------------------


def compute_jaccard(set_a: frozenset, set_b: frozenset) -> Decimal:
    """Compute Jaccard similarity percentage: |A & B| / |A | B| * 100.

    Returns Decimal(0) when both sets are empty (no coverage = no overlap).
    """
    union = set_a | set_b
    if not union:
        return Decimal("0.00")
    intersection = set_a & set_b
    return (Decimal(len(intersection)) / Decimal(len(union)) * 100).quantize(
        TWO_PLACES, rounding=ROUND_HALF_UP
    )


def compare_depth(
    depth_a: DatatypeCoverageDepth | None,
    depth_b: DatatypeCoverageDepth | None,
) -> DepthComparison:
    """Compare coverage depth between two products (Phase 4b).

    Returns:
        A_DEEPER: depth_a > depth_b
        B_DEEPER: depth_b > depth_a
        EQUAL: depth_a == depth_b
        NOT_COMPARABLE: either depth is None
    """
    if depth_a is None or depth_b is None:
        return DepthComparison.NOT_COMPARABLE

    order_a = DEPTH_ORDER[depth_a]
    order_b = DEPTH_ORDER[depth_b]

    if order_a > order_b:
        return DepthComparison.A_DEEPER
    elif order_a < order_b:
        return DepthComparison.B_DEEPER
    else:
        return DepthComparison.EQUAL


def compute_composite_score(
    commodity_pct: Decimal,
    market_pct: Decimal,
    datatype_pct: Decimal,
    config: OverlapWeights,
) -> Decimal:
    """Weighted composite overlap score.

    composite = commodity_weight * commodity_pct
              + market_weight    * market_pct
              + datatype_weight  * datatype_pct
    """
    score = (
        config.commodity_weight * commodity_pct
        + config.market_weight * market_pct
        + config.datatype_weight * datatype_pct
    )
    return score.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def classify_severity(
    composite_score: Decimal,
    combined_cost: Decimal,
    config: OverlapWeights,
    *,
    usage_data: OverlapUsageContext | None = None,
) -> OverlapSeverity:
    """R-OVL-02: Classify overlap severity.

    - CRITICAL: score >= critical_threshold AND combined_cost > critical_cost_threshold
    - HIGH:     score >= high_threshold OR combined_cost > high_cost_threshold
    - MEDIUM:   score >= medium_threshold (configurable, default 40)
    - LOW:      otherwise

    If usage_data is provided, severity may be adjusted:
    - If one subscription has NEVER frequency from attestation → reduce by two levels
      (users explicitly report they never use it, making the overlap much less critical)
    - If one subscription has utilisation_pct < 20% → reduce by one level
      (the low-usage one is an obvious cancellation candidate, making the overlap less critical)
    - If both subscriptions have utilisation_pct > 80% → keep severity as-is
      (both are heavily used — genuine overlap risk, no downgrade)
    """
    _SEVERITY_ORDER = [
        OverlapSeverity.LOW,
        OverlapSeverity.MEDIUM,
        OverlapSeverity.HIGH,
        OverlapSeverity.CRITICAL,
    ]

    if (
        composite_score >= config.critical_threshold
        and combined_cost > config.critical_cost_threshold
    ):
        base_severity = OverlapSeverity.CRITICAL
    elif (
        composite_score >= config.high_threshold
        or combined_cost > config.high_cost_threshold
    ):
        base_severity = OverlapSeverity.HIGH
    elif composite_score >= config.medium_threshold:
        base_severity = OverlapSeverity.MEDIUM
    else:
        base_severity = OverlapSeverity.LOW

    if usage_data is None:
        return base_severity

    # Usage-weighted adjustments — evaluated in priority order.
    #
    # Priority 1 (highest): NEVER frequency from attestation.
    #   Users explicitly report they never use the subscription.
    #   This is a direct behavioural signal that cannot be contradicted by
    #   utilisation percentages (which measure seat occupation, not actual use).
    #   → Always reduce 2 levels, regardless of utilisation figures.
    #
    # Priority 2: Utilisation-based adjustments (only when no NEVER signal).
    #   both_high guard: if both subs are heavily used (>80%), the overlap is a
    #   genuine dual-dependency risk — skip the utilisation downgrade entirely.
    #   one_low: one subscription is barely used (<20%) → reduce 1 level.
    downgrade_levels = 0

    never_freq = "NEVER"
    never_signal = (
        usage_data.sub_a_dominant_frequency == never_freq
        or usage_data.sub_b_dominant_frequency == never_freq
    )

    if never_signal:
        # Strongest signal — bypass utilisation checks.
        downgrade_levels = 2
    else:
        low_threshold = Decimal("20")
        high_threshold = Decimal("80")
        sub_a_low = (
            usage_data.sub_a_utilisation_pct is not None
            and usage_data.sub_a_utilisation_pct < low_threshold
        )
        sub_b_low = (
            usage_data.sub_b_utilisation_pct is not None
            and usage_data.sub_b_utilisation_pct < low_threshold
        )
        both_high = (
            usage_data.sub_a_utilisation_pct is not None
            and usage_data.sub_b_utilisation_pct is not None
            and usage_data.sub_a_utilisation_pct > high_threshold
            and usage_data.sub_b_utilisation_pct > high_threshold
        )

        if not both_high and (sub_a_low or sub_b_low):
            downgrade_levels = 1
        # both_high with no NEVER signal → genuine overlap risk, no downgrade

    if downgrade_levels == 0:
        return base_severity

    current_idx = _SEVERITY_ORDER.index(base_severity)
    adjusted_idx = max(0, current_idx - downgrade_levels)
    return _SEVERITY_ORDER[adjusted_idx]


def estimate_savings(
    composite_score: Decimal,
    cost_a: Decimal,
    cost_b: Decimal,
) -> tuple[Decimal | None, Decimal | None]:
    """R-CST-04: Savings estimation — only when composite >= 60%.

    savings_low  = min(cost_a, cost_b) * (composite / 100) * 0.50
    savings_high = min(cost_a, cost_b) * (composite / 100) * 0.85
    """
    if composite_score < 60:
        return None, None

    min_cost = min(cost_a, cost_b)
    factor = composite_score / Decimal("100")
    savings_low = (min_cost * factor * Decimal("0.50")).quantize(
        TWO_PLACES, rounding=ROUND_HALF_UP
    )
    savings_high = (min_cost * factor * Decimal("0.85")).quantize(
        TWO_PLACES, rounding=ROUND_HALF_UP
    )
    return savings_low, savings_high


def _criticality_multiplier(
    criticality_a: str | None, criticality_b: str | None
) -> Decimal:
    """Phase 2B: Compute criticality adjustment multiplier for overlap risk.

    Two high-criticality products overlapping is higher risk than two
    STANDARD/NICE_TO_HAVE products. Uses the max criticality of the pair,
    with a bonus when BOTH products are high-criticality.
    """
    weight_a = CRITICALITY_WEIGHT.get(criticality_a or "", 0)
    weight_b = CRITICALITY_WEIGHT.get(criticality_b or "", 0)
    max_weight = max(weight_a, weight_b)

    if max_weight <= 1:
        return Decimal("1.00")
    if max_weight == 2:
        return Decimal("1.03")
    if max_weight == 3:
        return Decimal("1.06")
    # max_weight >= 4 (COMPLIANCE_REQUIRED / CONTRACT_BENCHMARK)
    if weight_a >= 4 and weight_b >= 4:
        return Decimal("1.15")
    return Decimal("1.10")


def _embeddedness_multiplier(
    embeddedness_count_a: int, embeddedness_count_b: int
) -> Decimal:
    """Phase 2B: Compute embeddedness adjustment multiplier for overlap risk.

    Deeply embedded products (more embeddedness indicators) are harder to
    resolve when overlapping, increasing effective risk.
    """
    max_count = max(embeddedness_count_a, embeddedness_count_b)

    if max_count >= 3:
        return Decimal("1.10")
    if max_count >= 2:
        return Decimal("1.05")
    return Decimal("1.00")


def extract_coverage_set(
    subscription,
    normalised_cost: Decimal | None = None,
    reporting_currency: str = "USD",
) -> CoverageSet:
    """Extract coverage IDs from a Subscription ORM object with eagerly loaded product.

    Expects subscription.product with commodity_coverages, market_coverages,
    and datatype_coverages already loaded (lazy='selectin').

    ``normalised_cost`` must be the subscription's annual_cost already converted
    to the tenant's reporting currency by the caller.  If omitted, the raw
    subscription.annual_cost is used (single-currency tenants only).

    Phase 4b: Also extracts datatype depth information for depth comparison.
    """
    product = subscription.product
    commodity_ids = frozenset(
        cov.commodity_id for cov in (product.commodity_coverages or [])
    )
    market_ids = frozenset(
        cov.geographic_market_code for cov in (product.market_coverages or [])
    )
    datatype_ids = frozenset(
        cov.data_type_id for cov in (product.datatype_coverages or [])
    )
    # Phase 4b: Extract depth information for datatypes
    datatype_depths = {
        cov.data_type_id: cov.coverage_depth
        for cov in (product.datatype_coverages or [])
    }
    return CoverageSet(
        subscription_id=subscription.subscription_id,
        product_id=subscription.product_id,
        annual_cost=normalised_cost if normalised_cost is not None else subscription.annual_cost,
        currency_code=reporting_currency,
        commodity_ids=commodity_ids,
        market_ids=market_ids,
        datatype_ids=datatype_ids,
        datatype_depths=datatype_depths,
        product_criticality=getattr(product, "product_criticality", None),
        embeddedness_count=0,
        pricing_model=getattr(product, "pricing_model", None),
        license_structure=getattr(product, "license_structure", None),
    )


def compute_all_pairs(
    coverage_sets: list[CoverageSet],
    config: OverlapWeights,
    excluded_pairs: set[tuple[UUID, UUID]],
) -> list[OverlapResult]:
    """Compute pairwise overlaps for all subscription combinations.

    Skips pairs where both subscriptions reference the same product
    (a product cannot overlap with itself).
    Skips pairs present in ``excluded_pairs`` (canonicalised as sorted tuple).

    Phase 4b: Also computes shared coverage items and depth comparisons for detail storage.
    """
    results: list[OverlapResult] = []

    for a, b in itertools.combinations(coverage_sets, 2):
        # A product does not overlap with itself
        if a.product_id == b.product_id:
            continue

        # Check excluded pairs (canonical order by subscription_id)
        pair_key = tuple(sorted((a.subscription_id, b.subscription_id)))
        if pair_key in excluded_pairs:
            continue

        # Compute shared coverage items (Phase 4b)
        shared_commodity_ids = a.commodity_ids & b.commodity_ids
        shared_market_ids = a.market_ids & b.market_ids
        shared_datatype_ids = a.datatype_ids & b.datatype_ids

        # Compute depth comparison for shared datatypes (Phase 4b)
        datatype_depth_info: dict[UUID, tuple[DatatypeCoverageDepth | None, DatatypeCoverageDepth | None, DepthComparison]] = {}
        for dt_id in shared_datatype_ids:
            depth_a = a.datatype_depths.get(dt_id)
            depth_b = b.datatype_depths.get(dt_id)
            comparison = compare_depth(depth_a, depth_b)
            datatype_depth_info[dt_id] = (depth_a, depth_b, comparison)

        commodity_pct = compute_jaccard(a.commodity_ids, b.commodity_ids)
        market_pct = compute_jaccard(a.market_ids, b.market_ids)
        datatype_pct = compute_jaccard(a.datatype_ids, b.datatype_ids)

        raw_composite = compute_composite_score(
            commodity_pct, market_pct, datatype_pct, config
        )

        # Phase 2B: Adjust composite score for product criticality and embeddedness
        crit_mult = _criticality_multiplier(a.product_criticality, b.product_criticality)
        embed_mult = _embeddedness_multiplier(a.embeddedness_count, b.embeddedness_count)
        composite = min(
            (raw_composite * crit_mult * embed_mult).quantize(
                TWO_PLACES, rounding=ROUND_HALF_UP
            ),
            Decimal("100.00"),
        )

        combined_cost = a.annual_cost + b.annual_cost
        severity = classify_severity(composite, combined_cost, config)
        savings_low, savings_high = estimate_savings(
            composite, a.annual_cost, b.annual_cost
        )

        pricing_model_match = (
            a.pricing_model is not None
            and b.pricing_model is not None
            and a.pricing_model == b.pricing_model
        )
        license_structure_match = (
            a.license_structure is not None
            and b.license_structure is not None
            and a.license_structure == b.license_structure
        )

        results.append(
            OverlapResult(
                subscription_a_id=a.subscription_id,
                subscription_b_id=b.subscription_id,
                product_a_id=a.product_id,
                product_b_id=b.product_id,
                commodity_overlap_pct=commodity_pct,
                market_overlap_pct=market_pct,
                datatype_overlap_pct=datatype_pct,
                composite_overlap_score=composite,
                overlap_severity=severity,
                combined_annual_cost=combined_cost,
                potential_savings_low=savings_low,
                potential_savings_high=savings_high,
                shared_commodity_ids=shared_commodity_ids,
                shared_market_ids=shared_market_ids,
                shared_datatype_ids=shared_datatype_ids,
                datatype_depth_info=datatype_depth_info,
                pricing_model_match=pricing_model_match,
                license_structure_match=license_structure_match,
                pricing_model_a=a.pricing_model,
                pricing_model_b=b.pricing_model,
                license_structure_a=a.license_structure,
                license_structure_b=b.license_structure,
            )
        )

    return results
