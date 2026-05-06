"""Weighted product embeddedness scoring + vendor rollup — pure functions, no DB access.

Score is normalised to the 0–12 range so existing HIGH_BAND / MEDIUM_BAND thresholds
(9 and 6) remain valid without any migration to scoring_presets or tenant configs.

Formula:
  raw   = SUM(indicator_weight_i × rating_numeric_value_i)
  max   = SUM(indicator_weight_i) × max_rating_value
  score = raw / max × 12       [range: 0–12]

Indicator weights come from taxonomy_embeddedness_indicators.numeric_value, with
optional per-tenant overrides from tenant_embeddedness_weight_overrides.
Rating values come from taxonomy_rating_levels.numeric_value (e.g. HIGH=3, MEDIUM=2, LOW=1).
Both are loaded by the caller (service._load_rating_values / repo.load_indicator_weights)
and injected — this module stays DB-free per portfolio_insights/CLAUDE.md §Scoring.

§16 Q2 committed defaults:
  HIGH_BAND   = 9   (score >= 9 → HIGH)
  MEDIUM_BAND = 6   (score >= 6 → MEDIUM, else LOW)
"""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

# ─── Module constants — stable product semantics, approved per CLAUDE.md ──────
HIGH_BAND: int = 9
MEDIUM_BAND: int = 6

# Default rating values — mirrors taxonomy_rating_levels seed rows in migration p64.
# Callers should inject live DB values via service._load_rating_values().
RATING_VALUE: dict[str, Decimal] = {
    "HIGH": Decimal("3"),
    "MEDIUM": Decimal("2"),
    "LOW": Decimal("1"),
}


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


def _embed_label(score: Decimal, high_band: int = HIGH_BAND, medium_band: int = MEDIUM_BAND) -> str:
    if score >= high_band:
        return "HIGH"
    if score >= medium_band:
        return "MEDIUM"
    return "LOW"


def compute_product_embeddedness(
    ratings: dict[str, str],
    indicator_weights: dict[str, Decimal],
    rating_values: dict[str, Decimal] | None = None,
    high_band: int = HIGH_BAND,
    medium_band: int = MEDIUM_BAND,
) -> tuple[Decimal, str]:
    """Compute a weighted embeddedness score normalised to 0–12.

    Args:
        ratings: {indicator_code: rating_code} — one entry per active indicator.
                 Indicators absent from this dict contribute 0 to the score.
        indicator_weights: {indicator_code: weight} — platform defaults or
                 tenant-overridden values, loaded from DB by the caller.
        rating_values: optional {rating_code: numeric_value} — defaults to
                 module-level RATING_VALUE if not provided.
        high_band: score >= this → HIGH.
        medium_band: score >= this → MEDIUM.

    Returns:
        (score_0_to_12, label) where label is HIGH / MEDIUM / LOW.
        Returns (Decimal(0), "LOW") when ratings or indicator_weights is empty.
    """
    if not ratings or not indicator_weights:
        return Decimal("0"), "LOW"

    rv = rating_values if rating_values is not None else RATING_VALUE
    max_rating = max(rv.values()) if rv else Decimal("3")

    total_weight = sum(indicator_weights.get(code, Decimal("0")) for code in ratings)
    if total_weight <= 0:
        return Decimal("0"), "LOW"

    raw = sum(
        indicator_weights.get(code, Decimal("0")) * rv.get(rating_code, Decimal("0"))
        for code, rating_code in ratings.items()
    )

    # Normalise to 0–12 so HIGH_BAND=9, MEDIUM_BAND=6 remain valid
    score = raw / (total_weight * max_rating) * Decimal("12")
    return score, _embed_label(score, high_band, medium_band)


def rollup_to_vendor(
    subscriptions: list[SubscriptionRollupInput],
    weights: RollupWeights,
    high_band: int = HIGH_BAND,
    medium_band: int = MEDIUM_BAND,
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
    return vendor_score, _embed_label(vendor_score, high_band, medium_band)
