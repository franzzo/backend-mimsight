"""Pure computation engine for overlap detection — NO database access.

Implements:
  R-OVL-01  Coverage overlap computation (Jaccard similarity)
  R-OVL-02  Severity classification
  R-CST-04  Savings estimation
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from app.shared.enums import OverlapSeverity

TWO_PLACES = Decimal("0.01")


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CoverageSet:
    """Extracted coverage IDs for a single subscription."""

    subscription_id: UUID
    product_id: UUID
    annual_cost: Decimal
    commodity_ids: frozenset[UUID] = field(default_factory=frozenset)
    geography_ids: frozenset[UUID] = field(default_factory=frozenset)
    datatype_ids: frozenset[UUID] = field(default_factory=frozenset)


@dataclass(frozen=True, slots=True)
class OverlapWeights:
    """Tenant-configurable weights and thresholds for overlap scoring."""

    commodity_weight: Decimal = Decimal("0.45")
    geography_weight: Decimal = Decimal("0.30")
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
    geography_overlap_pct: Decimal
    datatype_overlap_pct: Decimal
    composite_overlap_score: Decimal
    overlap_severity: OverlapSeverity
    combined_annual_cost: Decimal
    potential_savings_low: Decimal | None
    potential_savings_high: Decimal | None


# ---------------------------------------------------------------------------
# Pure computation functions
# ---------------------------------------------------------------------------


def compute_jaccard(set_a: frozenset[UUID], set_b: frozenset[UUID]) -> Decimal:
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


def compute_composite_score(
    commodity_pct: Decimal,
    geography_pct: Decimal,
    datatype_pct: Decimal,
    config: OverlapWeights,
) -> Decimal:
    """Weighted composite overlap score.

    composite = commodity_weight * commodity_pct
              + geography_weight * geography_pct
              + datatype_weight  * datatype_pct
    """
    score = (
        config.commodity_weight * commodity_pct
        + config.geography_weight * geography_pct
        + config.datatype_weight * datatype_pct
    )
    return score.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def classify_severity(
    composite_score: Decimal,
    combined_cost: Decimal,
    config: OverlapWeights,
) -> OverlapSeverity:
    """R-OVL-02: Classify overlap severity.

    - CRITICAL: score >= critical_threshold AND combined_cost > critical_cost_threshold
    - HIGH:     score >= high_threshold OR combined_cost > high_cost_threshold
    - MEDIUM:   score >= medium_threshold (configurable, default 40)
    - LOW:      otherwise
    """
    if (
        composite_score >= config.critical_threshold
        and combined_cost > config.critical_cost_threshold
    ):
        return OverlapSeverity.CRITICAL
    if (
        composite_score >= config.high_threshold
        or combined_cost > config.high_cost_threshold
    ):
        return OverlapSeverity.HIGH
    if composite_score >= config.medium_threshold:
        return OverlapSeverity.MEDIUM
    return OverlapSeverity.LOW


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


def extract_coverage_set(subscription) -> CoverageSet:
    """Extract coverage IDs from a Subscription ORM object with eagerly loaded product.

    Expects subscription.product with commodity_coverages, geography_coverages,
    and datatype_coverages already loaded (lazy='selectin').
    """
    product = subscription.product
    commodity_ids = frozenset(
        cov.commodity_id for cov in (product.commodity_coverages or [])
    )
    geography_ids = frozenset(
        cov.geography_id for cov in (product.geography_coverages or [])
    )
    datatype_ids = frozenset(
        cov.data_type_id for cov in (product.datatype_coverages or [])
    )
    return CoverageSet(
        subscription_id=subscription.subscription_id,
        product_id=subscription.product_id,
        annual_cost=subscription.annual_cost,
        commodity_ids=commodity_ids,
        geography_ids=geography_ids,
        datatype_ids=datatype_ids,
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

        commodity_pct = compute_jaccard(a.commodity_ids, b.commodity_ids)
        geography_pct = compute_jaccard(a.geography_ids, b.geography_ids)
        datatype_pct = compute_jaccard(a.datatype_ids, b.datatype_ids)

        composite = compute_composite_score(
            commodity_pct, geography_pct, datatype_pct, config
        )
        combined_cost = a.annual_cost + b.annual_cost
        severity = classify_severity(composite, combined_cost, config)
        savings_low, savings_high = estimate_savings(
            composite, a.annual_cost, b.annual_cost
        )

        results.append(
            OverlapResult(
                subscription_a_id=a.subscription_id,
                subscription_b_id=b.subscription_id,
                product_a_id=a.product_id,
                product_b_id=b.product_id,
                commodity_overlap_pct=commodity_pct,
                geography_overlap_pct=geography_pct,
                datatype_overlap_pct=datatype_pct,
                composite_overlap_score=composite,
                overlap_severity=severity,
                combined_annual_cost=combined_cost,
                potential_savings_low=savings_low,
                potential_savings_high=savings_high,
            )
        )

    return results
