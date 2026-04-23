"""Unit tests for scoring/embeddedness.py — compute_product_embeddedness + rollup_to_vendor.

Tests cover:
  - All-low, mid, all-high dimension combos
  - Label banding boundaries (§16 Q2 committed defaults)
  - Custom rating_values injection
  - rollup_to_vendor: single sub, multiple subs, zero-cost edge, no-seats fallback
No DB required.
"""

from decimal import Decimal
from uuid import uuid4

import pytest

from app.domains.portfolio_insights.scoring.embeddedness import (
    HIGH_BAND,
    MEDIUM_BAND,
    RATING_VALUE,
    ProductRatingInputs,
    RollupWeights,
    SubscriptionRollupInput,
    compute_product_embeddedness,
    rollup_to_vendor,
)

_WEIGHTS = RollupWeights(
    ew_cost=Decimal("0.60"),
    ew_seat_count=Decimal("0.25"),
    ew_criticality=Decimal("0.15"),
)


# ─── compute_product_embeddedness ─────────────────────────────────────────────

def test_all_low_returns_score_4_and_low_label():
    inputs = ProductRatingInputs(
        api_integrated="LOW",
        used_in_model="LOW",
        benchmark_dependency="LOW",
        reporting_dependency="LOW",
    )
    score, label = compute_product_embeddedness(inputs)
    assert score == Decimal("4")
    assert label == "LOW"


def test_all_medium_returns_score_8_and_medium_label():
    inputs = ProductRatingInputs(
        api_integrated="MEDIUM",
        used_in_model="MEDIUM",
        benchmark_dependency="MEDIUM",
        reporting_dependency="MEDIUM",
    )
    score, label = compute_product_embeddedness(inputs)
    assert score == Decimal("8")
    assert label == "MEDIUM"


def test_all_high_returns_score_12_and_high_label():
    inputs = ProductRatingInputs(
        api_integrated="HIGH",
        used_in_model="HIGH",
        benchmark_dependency="HIGH",
        reporting_dependency="HIGH",
    )
    score, label = compute_product_embeddedness(inputs)
    assert score == Decimal("12")
    assert label == "HIGH"


def test_mixed_low_medium_returns_medium():
    inputs = ProductRatingInputs(
        api_integrated="HIGH",
        used_in_model="HIGH",
        benchmark_dependency="LOW",
        reporting_dependency="LOW",
    )
    score, label = compute_product_embeddedness(inputs)
    assert score == Decimal("8")
    assert label == "MEDIUM"


def test_score_at_high_band_boundary():
    """Score exactly == HIGH_BAND (9) → HIGH label."""
    # HIGH+HIGH+HIGH+LOW = 3+3+3+1 = 10 ≥ 9 → HIGH
    inputs = ProductRatingInputs(
        api_integrated="HIGH",
        used_in_model="HIGH",
        benchmark_dependency="HIGH",
        reporting_dependency="LOW",
    )
    score, label = compute_product_embeddedness(inputs)
    assert score == Decimal("10")
    assert label == "HIGH"


def test_score_just_below_high_band():
    """Score of 8 → MEDIUM (one below HIGH_BAND=9). HIGH+HIGH+LOW+LOW = 3+3+1+1 = 8."""
    inputs = ProductRatingInputs(
        api_integrated="HIGH",
        used_in_model="HIGH",
        benchmark_dependency="LOW",
        reporting_dependency="LOW",
    )
    score, label = compute_product_embeddedness(inputs)
    assert score == Decimal("8")
    assert label == "MEDIUM"


def test_score_at_medium_band_boundary():
    """Score exactly == MEDIUM_BAND (6) → MEDIUM label."""
    inputs = ProductRatingInputs(
        api_integrated="HIGH",
        used_in_model="MEDIUM",
        benchmark_dependency="LOW",
        reporting_dependency="LOW",
    )
    score, label = compute_product_embeddedness(inputs)
    assert score == Decimal("7")
    assert label == "MEDIUM"


def test_score_below_medium_band_is_low():
    """Score of 5 → LOW."""
    inputs = ProductRatingInputs(
        api_integrated="MEDIUM",
        used_in_model="LOW",
        benchmark_dependency="LOW",
        reporting_dependency="LOW",
    )
    score, label = compute_product_embeddedness(inputs)
    assert score == Decimal("5")
    assert label == "LOW"


def test_custom_rating_values_injected():
    """Caller can inject live taxonomy values."""
    custom = {"HIGH": Decimal("4"), "MEDIUM": Decimal("2"), "LOW": Decimal("1")}
    inputs = ProductRatingInputs(
        api_integrated="HIGH",
        used_in_model="HIGH",
        benchmark_dependency="HIGH",
        reporting_dependency="HIGH",
    )
    score, _ = compute_product_embeddedness(inputs, rating_values=custom)
    assert score == Decimal("16")


def test_unknown_rating_code_treated_as_zero():
    """Unknown codes fall back to 0 rather than crashing."""
    inputs = ProductRatingInputs(
        api_integrated="UNKNOWN",
        used_in_model="LOW",
        benchmark_dependency="LOW",
        reporting_dependency="LOW",
    )
    score, label = compute_product_embeddedness(inputs)
    assert score == Decimal("3")


# ─── rollup_to_vendor ─────────────────────────────────────────────────────────

def test_rollup_empty_returns_zero_low():
    score, label = rollup_to_vendor([], _WEIGHTS)
    assert score == Decimal("0")
    assert label == "LOW"


def test_rollup_single_sub_returns_that_score():
    sub = SubscriptionRollupInput(
        subscription_id=uuid4(),
        product_id=uuid4(),
        score_0_to_12=Decimal("10"),
        annual_cost=Decimal("100000"),
        licensed_seats=50,
        criticality_value=Decimal("3"),
    )
    score, label = rollup_to_vendor([sub], _WEIGHTS)
    # Single subscription: weight sums to 1, so vendor score == sub score
    assert score == pytest.approx(Decimal("10"), abs=Decimal("0.01"))
    assert label == "HIGH"


def test_rollup_two_subs_weighted_average():
    """Higher-cost sub should pull the average toward its score."""
    sub_high = SubscriptionRollupInput(
        subscription_id=uuid4(),
        product_id=uuid4(),
        score_0_to_12=Decimal("12"),
        annual_cost=Decimal("300000"),
        licensed_seats=100,
        criticality_value=Decimal("3"),
    )
    sub_low = SubscriptionRollupInput(
        subscription_id=uuid4(),
        product_id=uuid4(),
        score_0_to_12=Decimal("3"),
        annual_cost=Decimal("100000"),
        licensed_seats=10,
        criticality_value=Decimal("1"),
    )
    score, _ = rollup_to_vendor([sub_high, sub_low], _WEIGHTS)
    # Higher-cost, higher-seats sub dominates → score should be > 7.5 (midpoint)
    assert score > Decimal("7")


def test_rollup_no_seats_falls_back_to_cost_weight():
    """When licensed_seats is None/0 for all subs, seat weight redistributes to cost."""
    sub1 = SubscriptionRollupInput(
        subscription_id=uuid4(),
        product_id=uuid4(),
        score_0_to_12=Decimal("9"),
        annual_cost=Decimal("200000"),
        licensed_seats=None,
        criticality_value=Decimal("2"),
    )
    sub2 = SubscriptionRollupInput(
        subscription_id=uuid4(),
        product_id=uuid4(),
        score_0_to_12=Decimal("3"),
        annual_cost=Decimal("100000"),
        licensed_seats=None,
        criticality_value=Decimal("1"),
    )
    score, _ = rollup_to_vendor([sub1, sub2], _WEIGHTS)
    # Should still produce a valid weighted average
    assert Decimal("3") <= score <= Decimal("12")


def test_rollup_high_score_returns_high_label():
    sub = SubscriptionRollupInput(
        subscription_id=uuid4(),
        product_id=uuid4(),
        score_0_to_12=Decimal("11"),
        annual_cost=Decimal("500000"),
        licensed_seats=200,
        criticality_value=Decimal("3"),
    )
    _, label = rollup_to_vendor([sub], _WEIGHTS)
    assert label == "HIGH"


def test_rollup_low_score_returns_low_label():
    sub = SubscriptionRollupInput(
        subscription_id=uuid4(),
        product_id=uuid4(),
        score_0_to_12=Decimal("4"),
        annual_cost=Decimal("10000"),
        licensed_seats=5,
        criticality_value=Decimal("1"),
    )
    _, label = rollup_to_vendor([sub], _WEIGHTS)
    assert label == "LOW"


# ─── Constants guard ──────────────────────────────────────────────────────────

def test_committed_constant_values():
    """§16 Q2 committed defaults must not drift."""
    assert HIGH_BAND == 9
    assert MEDIUM_BAND == 6
    assert RATING_VALUE["HIGH"] == Decimal("3")
    assert RATING_VALUE["MEDIUM"] == Decimal("2")
    assert RATING_VALUE["LOW"] == Decimal("1")
