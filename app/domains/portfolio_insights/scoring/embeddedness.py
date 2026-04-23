"""4-dimension product embeddedness + vendor rollup — pure functions, no DB access.

§16 Q2 committed defaults (label banding):
  HIGH_BAND   = 9   (score >= 9 → HIGH)
  MEDIUM_BAND = 6   (score >= 6 → MEDIUM, else LOW)

RATING_VALUE is the canonical mapping from taxonomy_rating_levels.code to numeric value.
It is provided here as a default convenience; callers may inject a live dict
loaded from the DB (via `rating_values` parameter) when taxonomy customisation is needed.
"""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

# ─── §16 Q2 committed defaults ────────────────────────────────────────────────
HIGH_BAND: int = 9
MEDIUM_BAND: int = 6

# Default mapping — mirrors the taxonomy_rating_levels seed rows in migration p64.
# Callers that load live values from the DB should inject their own dict.
RATING_VALUE: dict[str, Decimal] = {
    "HIGH": Decimal("3"),
    "MEDIUM": Decimal("2"),
    "LOW": Decimal("1"),
}


@dataclass(frozen=True)
class ProductRatingInputs:
    api_integrated: str           # taxonomy_rating_levels code
    used_in_model: str
    benchmark_dependency: str
    reporting_dependency: str


@dataclass(frozen=True)
class SubscriptionRollupInput:
    subscription_id: UUID
    product_id: UUID
    score_0_to_12: Decimal
    annual_cost: Decimal
    licensed_seats: int | None
    criticality_value: Decimal    # from taxonomy_criticalities.numeric_value


@dataclass(frozen=True)
class RollupWeights:
    ew_cost: Decimal
    ew_seat_count: Decimal
    ew_criticality: Decimal


def _embed_label(score: Decimal) -> str:
    if score >= HIGH_BAND:
        return "HIGH"
    if score >= MEDIUM_BAND:
        return "MEDIUM"
    return "LOW"


def compute_product_embeddedness(
    inputs: ProductRatingInputs,
    rating_values: dict[str, Decimal] | None = None,
) -> tuple[Decimal, str]:
    """Sum the four dimension ratings into a 0–12 score and derive a label.

    Args:
        inputs: four dimension rating codes (HIGH / MEDIUM / LOW).
        rating_values: optional live mapping from taxonomy_rating_levels; defaults
            to the module-level RATING_VALUE dict.

    Returns:
        (score_0_to_12, label) where label is HIGH / MEDIUM / LOW.
    """
    rv = rating_values if rating_values is not None else RATING_VALUE
    score = (
        rv.get(inputs.api_integrated, Decimal("0"))
        + rv.get(inputs.used_in_model, Decimal("0"))
        + rv.get(inputs.benchmark_dependency, Decimal("0"))
        + rv.get(inputs.reporting_dependency, Decimal("0"))
    )
    return score, _embed_label(score)


def rollup_to_vendor(
    subscriptions: list[SubscriptionRollupInput],
    weights: RollupWeights,
) -> tuple[Decimal, str]:
    """Weighted average of per-subscription embeddedness scores → vendor rollup.

    Each subscription's influence is proportional to its share of cost, seat-count,
    and criticality — blended by ew_cost / ew_seat_count / ew_criticality.

    If all licensed_seats values are None/0, the seat-count weight is redistributed
    to cost (proportional to existing ew_cost share) to avoid a zero-weight dimension.

    Returns (vendor_score_0_to_12, label).
    Returns (Decimal(0), "LOW") for an empty subscription list.
    """
    if not subscriptions:
        return Decimal("0"), "LOW"

    total_cost = sum(s.annual_cost for s in subscriptions)
    total_seats = sum(Decimal(s.licensed_seats or 0) for s in subscriptions)
    total_crit = sum(s.criticality_value for s in subscriptions)

    # When all seats are zero, absorb ew_seat_count into ew_cost
    if total_seats == 0:
        effective_cost_w = weights.ew_cost + weights.ew_seat_count
        effective_seat_w = Decimal("0")
    else:
        effective_cost_w = weights.ew_cost
        effective_seat_w = weights.ew_seat_count

    def _sub_weight(sub: SubscriptionRollupInput) -> Decimal:
        cost_share = sub.annual_cost / total_cost if total_cost > 0 else Decimal(1) / len(subscriptions)
        seat_share = Decimal(sub.licensed_seats or 0) / total_seats if total_seats > 0 else Decimal("0")
        crit_share = sub.criticality_value / total_crit if total_crit > 0 else Decimal(1) / len(subscriptions)
        return effective_cost_w * cost_share + effective_seat_w * seat_share + weights.ew_criticality * crit_share

    vendor_score = sum(_sub_weight(s) * s.score_0_to_12 for s in subscriptions)
    return vendor_score, _embed_label(vendor_score)
