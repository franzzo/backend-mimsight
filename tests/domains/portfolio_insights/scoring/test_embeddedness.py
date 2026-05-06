from decimal import Decimal
from uuid import uuid4

import pytest

from app.domains.portfolio_insights.scoring.embeddedness import (
    HIGH_BAND,
    MEDIUM_BAND,
    RATING_VALUE,
    RollupWeights,
    SubscriptionRollupInput,
    compute_product_embeddedness,
    rollup_to_vendor,
)

_CODES = ["API_INTEGRATED", "USED_IN_TRADING_MODEL", "USED_IN_ERP", "COUNTERPARTY_CONTRACT"]
_EQ = {c: Decimal("1") for c in _CODES}

_WEIGHTS = RollupWeights(
    ew_cost=Decimal("0.60"),
    ew_seat_count=Decimal("0.25"),
    ew_criticality=Decimal("0.15"),
)


# ─── compute_product_embeddedness ─────────────────────────────────────────────

def test_empty_ratings_returns_zero_low():
    score, label = compute_product_embeddedness({}, _EQ)
    assert score == Decimal("0")
    assert label == "LOW"


def test_empty_weights_returns_zero_low():
    score, label = compute_product_embeddedness({c: "HIGH" for c in _CODES}, {})
    assert score == Decimal("0")
    assert label == "LOW"


def test_all_low_returns_score_4_and_low_label():
    # equal weights: raw/max = 1/3 → 1/3×12 = 4
    score, label = compute_product_embeddedness({c: "LOW" for c in _CODES}, _EQ)
    assert score == Decimal("4")
    assert label == "LOW"


def test_all_medium_returns_score_8_and_medium_label():
    # equal weights: raw/max = 2/3 → 2/3×12 = 8
    score, label = compute_product_embeddedness({c: "MEDIUM" for c in _CODES}, _EQ)
    assert score == Decimal("8")
    assert label == "MEDIUM"


def test_all_high_returns_score_12_and_high_label():
    # equal weights: raw/max = 3/3 → 12
    score, label = compute_product_embeddedness({c: "HIGH" for c in _CODES}, _EQ)
    assert score == Decimal("12")
    assert label == "HIGH"


def test_mixed_three_high_one_low_above_high_band():
    # (3+3+3+1)/(4×3)×12 = 10 → HIGH
    ratings = {
        "API_INTEGRATED": "HIGH",
        "USED_IN_TRADING_MODEL": "HIGH",
        "USED_IN_ERP": "HIGH",
        "COUNTERPARTY_CONTRACT": "LOW",
    }
    score, label = compute_product_embeddedness(ratings, _EQ)
    assert score == Decimal("10")
    assert label == "HIGH"


def test_mixed_two_high_two_low_is_medium():
    # (3+3+1+1)/(4×3)×12 = 8 → MEDIUM (above MEDIUM_BAND, below HIGH_BAND)
    ratings = {
        "API_INTEGRATED": "HIGH",
        "USED_IN_TRADING_MODEL": "HIGH",
        "USED_IN_ERP": "LOW",
        "COUNTERPARTY_CONTRACT": "LOW",
    }
    score, label = compute_product_embeddedness(ratings, _EQ)
    assert score == Decimal("8")
    assert label == "MEDIUM"


def test_score_at_medium_band_boundary_is_medium():
    # 1×MEDIUM + 1×LOW, equal weights: (2+1)/(2×3)×12 = 6 → MEDIUM (exactly at band)
    ratings = {"API_INTEGRATED": "MEDIUM", "USED_IN_TRADING_MODEL": "LOW"}
    weights = {"API_INTEGRATED": Decimal("1"), "USED_IN_TRADING_MODEL": Decimal("1")}
    score, label = compute_product_embeddedness(ratings, weights)
    assert score == Decimal("6")
    assert label == "MEDIUM"


def test_score_below_medium_band_is_low():
    # 2×LOW, equal weights: (1+1)/(2×3)×12 = 4 → LOW
    ratings = {"API_INTEGRATED": "LOW", "USED_IN_TRADING_MODEL": "LOW"}
    weights = {"API_INTEGRATED": Decimal("1"), "USED_IN_TRADING_MODEL": Decimal("1")}
    score, label = compute_product_embeddedness(ratings, weights)
    assert score == Decimal("4")
    assert label == "LOW"


def test_unequal_weights_higher_weight_indicator_dominates():
    # API_INTEGRATED weight=3 HIGH, COUNTERPARTY_CONTRACT weight=1 LOW
    # raw = 3×3 + 1×1 = 10, max = (3+1)×3 = 12, score = 10/12×12 = 10 → HIGH
    ratings = {"API_INTEGRATED": "HIGH", "COUNTERPARTY_CONTRACT": "LOW"}
    weights = {"API_INTEGRATED": Decimal("3"), "COUNTERPARTY_CONTRACT": Decimal("1")}
    score, label = compute_product_embeddedness(ratings, weights)
    assert score == Decimal("10")
    assert label == "HIGH"


def test_custom_rating_values_injected():
    # custom max=4; all HIGH: score = 4/4×12 = 12
    custom = {"HIGH": Decimal("4"), "MEDIUM": Decimal("2"), "LOW": Decimal("1")}
    score, _ = compute_product_embeddedness({c: "HIGH" for c in _CODES}, _EQ, rating_values=custom)
    assert score == Decimal("12")


def test_unknown_rating_code_treated_as_zero():
    # UNKNOWN → 0; 3×LOW = raw 3, total_weight 4, max_rating 3
    # score = 3/(4×3)×12 = 3 → LOW
    ratings = {
        "API_INTEGRATED": "UNKNOWN",
        "USED_IN_TRADING_MODEL": "LOW",
        "USED_IN_ERP": "LOW",
        "COUNTERPARTY_CONTRACT": "LOW",
    }
    score, label = compute_product_embeddedness(ratings, _EQ)
    assert score == Decimal("3")
    assert label == "LOW"


def test_indicator_absent_from_weights_contributes_zero():
    # USED_IN_ERP missing from weights → weight 0 → excluded from raw and total_weight
    # 3 remaining indicators all HIGH: raw = 3×3 = 9, total_weight = 3, score = 9/(3×3)×12 = 12
    weights = {c: Decimal("1") for c in _CODES if c != "USED_IN_ERP"}
    score, label = compute_product_embeddedness({c: "HIGH" for c in _CODES}, weights)
    assert score == Decimal("12")
    assert label == "HIGH"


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
    assert score == pytest.approx(Decimal("10"), abs=Decimal("0.01"))
    assert label == "HIGH"


def test_rollup_two_subs_higher_cost_dominates():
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
    assert score > Decimal("7")


def test_rollup_no_seats_falls_back_to_cost_weight():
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
    assert HIGH_BAND == 9
    assert MEDIUM_BAND == 6
    assert RATING_VALUE["HIGH"] == Decimal("3")
    assert RATING_VALUE["MEDIUM"] == Decimal("2")
    assert RATING_VALUE["LOW"] == Decimal("1")
