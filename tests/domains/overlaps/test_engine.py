"""Tests for the overlap detection engine — all pure functions, no mocking."""

from decimal import Decimal
from uuid import UUID

from app.domains.overlaps.engine import (
    CoverageSet,
    OverlapWeights,
    classify_severity,
    compute_all_pairs,
    compute_composite_score,
    compute_jaccard,
    estimate_savings,
)
from app.shared.enums import OverlapSeverity


# ---------------------------------------------------------------------------
# compute_jaccard
# ---------------------------------------------------------------------------


def test_compute_jaccard_both_empty():
    assert compute_jaccard(frozenset(), frozenset()) == Decimal("0.00")


def test_compute_jaccard_identical_sets():
    s = frozenset({UUID(int=1), UUID(int=2)})
    assert compute_jaccard(s, s) == Decimal("100.00")


def test_compute_jaccard_disjoint_sets():
    a = frozenset({UUID(int=1)})
    b = frozenset({UUID(int=2)})
    assert compute_jaccard(a, b) == Decimal("0.00")


def test_compute_jaccard_partial_overlap():
    a = frozenset({UUID(int=1), UUID(int=2), UUID(int=3)})
    b = frozenset({UUID(int=2), UUID(int=3), UUID(int=4)})
    # intersection={2,3}=2, union={1,2,3,4}=4, 2/4*100=50.00
    assert compute_jaccard(a, b) == Decimal("50.00")


def test_compute_jaccard_one_empty():
    a = frozenset({UUID(int=1)})
    b = frozenset()
    # intersection=0, union=1, 0/1*100=0.00
    assert compute_jaccard(a, b) == Decimal("0.00")


def test_compute_jaccard_single_element_match():
    s = frozenset({UUID(int=1)})
    assert compute_jaccard(s, s) == Decimal("100.00")


# ---------------------------------------------------------------------------
# compute_composite_score
# ---------------------------------------------------------------------------


def test_compute_composite_score_all_100_default_weights():
    cfg = OverlapWeights()
    result = compute_composite_score(
        Decimal("100"), Decimal("100"), Decimal("100"), cfg
    )
    assert result == Decimal("100.00")


def test_compute_composite_score_all_zero():
    cfg = OverlapWeights()
    result = compute_composite_score(
        Decimal("0"), Decimal("0"), Decimal("0"), cfg
    )
    assert result == Decimal("0.00")


def test_compute_composite_score_weighted_mix():
    cfg = OverlapWeights()  # 0.45, 0.30, 0.25
    result = compute_composite_score(
        Decimal("80"), Decimal("60"), Decimal("40"), cfg
    )
    # 0.45*80 + 0.30*60 + 0.25*40 = 36 + 18 + 10 = 64.00
    assert result == Decimal("64.00")


def test_compute_composite_score_custom_weights():
    cfg = OverlapWeights(
        commodity_weight=Decimal("0.50"),
        geography_weight=Decimal("0.30"),
        datatype_weight=Decimal("0.20"),
    )
    result = compute_composite_score(
        Decimal("100"), Decimal("50"), Decimal("0"), cfg
    )
    # 0.50*100 + 0.30*50 + 0.20*0 = 50 + 15 + 0 = 65.00
    assert result == Decimal("65.00")


# ---------------------------------------------------------------------------
# classify_severity
# ---------------------------------------------------------------------------


def test_classify_severity_critical():
    cfg = OverlapWeights()
    result = classify_severity(Decimal("80"), Decimal("60000"), cfg)
    assert result == OverlapSeverity.CRITICAL


def test_classify_severity_not_critical_when_cost_low():
    """Score meets CRITICAL threshold but cost doesn't → falls to HIGH."""
    cfg = OverlapWeights()
    result = classify_severity(Decimal("80"), Decimal("40000"), cfg)
    assert result == OverlapSeverity.HIGH


def test_classify_severity_high_by_score():
    cfg = OverlapWeights()
    result = classify_severity(Decimal("65"), Decimal("30000"), cfg)
    assert result == OverlapSeverity.HIGH


def test_classify_severity_high_by_cost():
    """Cost exceeds high_cost_threshold even though score is low."""
    cfg = OverlapWeights()
    result = classify_severity(Decimal("30"), Decimal("150000"), cfg)
    assert result == OverlapSeverity.HIGH


def test_classify_severity_medium():
    cfg = OverlapWeights()
    result = classify_severity(Decimal("45"), Decimal("30000"), cfg)
    assert result == OverlapSeverity.MEDIUM


def test_classify_severity_low():
    cfg = OverlapWeights()
    result = classify_severity(Decimal("20"), Decimal("10000"), cfg)
    assert result == OverlapSeverity.LOW


def test_classify_severity_critical_boundary():
    """Exactly at critical_threshold=75, cost just above critical_cost_threshold."""
    cfg = OverlapWeights()
    result = classify_severity(Decimal("75"), Decimal("50000.01"), cfg)
    assert result == OverlapSeverity.CRITICAL


def test_classify_severity_high_boundary():
    """Exactly at high_threshold=60, no cost contribution."""
    cfg = OverlapWeights()
    result = classify_severity(Decimal("60"), Decimal("0"), cfg)
    assert result == OverlapSeverity.HIGH


def test_classify_severity_medium_boundary():
    """Exactly at medium_threshold=40."""
    cfg = OverlapWeights()
    result = classify_severity(Decimal("40"), Decimal("0"), cfg)
    assert result == OverlapSeverity.MEDIUM


def test_classify_severity_below_medium_boundary():
    """Just below medium_threshold."""
    cfg = OverlapWeights()
    result = classify_severity(Decimal("39.99"), Decimal("0"), cfg)
    assert result == OverlapSeverity.LOW


# ---------------------------------------------------------------------------
# estimate_savings
# ---------------------------------------------------------------------------


def test_estimate_savings_below_threshold():
    low, high = estimate_savings(Decimal("59.99"), Decimal("1000"), Decimal("2000"))
    assert low is None
    assert high is None


def test_estimate_savings_at_threshold():
    low, high = estimate_savings(Decimal("60"), Decimal("10000"), Decimal("20000"))
    # min_cost=10000, factor=0.6
    assert low == Decimal("3000.00")  # 10000 * 0.6 * 0.5
    assert high == Decimal("5100.00")  # 10000 * 0.6 * 0.85


def test_estimate_savings_above_threshold():
    low, high = estimate_savings(Decimal("80"), Decimal("5000"), Decimal("8000"))
    # min_cost=5000, factor=0.8
    assert low == Decimal("2000.00")  # 5000 * 0.8 * 0.5
    assert high == Decimal("3400.00")  # 5000 * 0.8 * 0.85


def test_estimate_savings_uses_min_cost():
    low, high = estimate_savings(Decimal("100"), Decimal("3000"), Decimal("7000"))
    # min_cost=3000, factor=1.0
    assert low == Decimal("1500.00")  # 3000 * 1.0 * 0.5
    assert high == Decimal("2550.00")  # 3000 * 1.0 * 0.85


# ---------------------------------------------------------------------------
# OverlapWeights defaults
# ---------------------------------------------------------------------------


def test_overlap_weights_defaults():
    cfg = OverlapWeights()
    assert cfg.commodity_weight == Decimal("0.45")
    assert cfg.geography_weight == Decimal("0.30")
    assert cfg.datatype_weight == Decimal("0.25")
    assert cfg.critical_threshold == 75
    assert cfg.high_threshold == 60
    assert cfg.medium_threshold == 40
    assert cfg.critical_cost_threshold == Decimal("50000.00")
    assert cfg.high_cost_threshold == Decimal("100000.00")
    # Weights sum to 1.0
    total = cfg.commodity_weight + cfg.geography_weight + cfg.datatype_weight
    assert total == Decimal("1.00")


# ---------------------------------------------------------------------------
# compute_all_pairs
# ---------------------------------------------------------------------------


def _cs(n: int, *, product_n: int | None = None, **kwargs) -> CoverageSet:
    """Helper to build a CoverageSet with deterministic UUIDs."""
    return CoverageSet(
        subscription_id=UUID(int=n),
        product_id=UUID(int=product_n if product_n is not None else n + 100),
        annual_cost=kwargs.get("annual_cost", Decimal("10000")),
        commodity_ids=frozenset(kwargs.get("commodity_ids", set())),
        geography_ids=frozenset(kwargs.get("geography_ids", set())),
        datatype_ids=frozenset(kwargs.get("datatype_ids", set())),
    )


def test_compute_all_pairs_empty_input():
    assert compute_all_pairs([], OverlapWeights(), set()) == []


def test_compute_all_pairs_single_item():
    assert compute_all_pairs([_cs(1)], OverlapWeights(), set()) == []


def test_compute_all_pairs_same_product_skipped():
    a = _cs(1, product_n=999)
    b = _cs(2, product_n=999)
    results = compute_all_pairs([a, b], OverlapWeights(), set())
    assert len(results) == 0


def test_compute_all_pairs_excluded_pair_skipped():
    a = _cs(1)
    b = _cs(2)
    excluded = {tuple(sorted((a.subscription_id, b.subscription_id)))}
    results = compute_all_pairs([a, b], OverlapWeights(), excluded)
    assert len(results) == 0


def test_compute_all_pairs_two_different_products():
    shared = {UUID(int=500), UUID(int=501)}
    a = _cs(1, commodity_ids=shared, geography_ids={UUID(int=600)})
    b = _cs(2, commodity_ids=shared, geography_ids={UUID(int=600)})
    results = compute_all_pairs([a, b], OverlapWeights(), set())
    assert len(results) == 1
    r = results[0]
    assert r.subscription_a_id == a.subscription_id
    assert r.subscription_b_id == b.subscription_id
    assert r.commodity_overlap_pct == Decimal("100.00")
    assert r.geography_overlap_pct == Decimal("100.00")


def test_compute_all_pairs_three_items_three_pairs():
    items = [_cs(1), _cs(2), _cs(3)]
    results = compute_all_pairs(items, OverlapWeights(), set())
    assert len(results) == 3  # C(3,2) = 3
