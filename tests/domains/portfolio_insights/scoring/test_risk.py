"""Unit tests for scoring/risk.py — 6 factor functions + compute_risk aggregator.

Each factor function is tested with at least 3 cases covering low/mid/high inputs plus
edge cases (None values, boundary conditions). compute_risk is tested for all 3 risk bands.
No DB required.
"""

from decimal import Decimal

import pytest

from app.domains.portfolio_insights.scoring.risk import (
    RiskInputs,
    RiskResult,
    RiskWeights,
    _concentration_factor,
    _governance_factor,
    _overlap_factor,
    _pricing_factor,
    _renewal_factor,
    _usage_factor,
    compute_risk,
)

# ─── Standard weights matching GENERIC preset (migration p65) ─────────────────
WEIGHTS = RiskWeights(
    w_renewal=Decimal("0.25"),
    w_concentration=Decimal("0.20"),
    w_overlap=Decimal("0.20"),
    w_pricing=Decimal("0.15"),
    w_usage=Decimal("0.10"),
    w_governance=Decimal("0.10"),
)
THRESHOLD_HIGH = Decimal("70")
THRESHOLD_MODERATE = Decimal("40")


def _base_inputs(**kwargs) -> RiskInputs:
    """Return a low-risk baseline inputs dict; override with kwargs."""
    defaults = dict(
        days_to_expiry=365,
        has_owner=True,
        auto_renewal=False,
        notice_deadline_days=30,
        vendor_spend=Decimal("50000"),
        tenant_total_spend=Decimal("1000000"),
        composite_overlap_score=Decimal("10"),
        overlap_segment_match=False,
        benchmark_delta_pct=Decimal("0"),
        discount_vs_typical_pct=Decimal("0"),
        avg_utilisation_pct=Decimal("80"),
        missing_attestations_count=0,
    )
    defaults.update(kwargs)
    return RiskInputs(**defaults)


# ─── _renewal_factor ──────────────────────────────────────────────────────────

def test_renewal_low_risk_far_expiry_with_owner():
    score, _ = _renewal_factor(_base_inputs(days_to_expiry=365, has_owner=True))
    assert score <= Decimal("25")


def test_renewal_medium_risk_60_days_no_owner():
    score, _ = _renewal_factor(_base_inputs(days_to_expiry=60, has_owner=False))
    # 40 pts (expiry) + 20 pts (no owner) = 60
    assert Decimal("50") <= score <= Decimal("75")


def test_renewal_high_risk_imminent_no_owner_missed_notice():
    score, detail = _renewal_factor(_base_inputs(
        days_to_expiry=7,
        has_owner=False,
        auto_renewal=True,
        notice_deadline_days=0,
    ))
    # 80 + 20 + 15 = 115 → clamped to 100
    assert score == Decimal("100")
    assert detail["factor_score"] == 100


def test_renewal_no_expiry_date():
    """None days_to_expiry → 0 expiry points; only owner/notice can add risk."""
    score, detail = _renewal_factor(_base_inputs(days_to_expiry=None))
    assert detail["days_to_expiry"] is None
    assert score <= Decimal("40")


def test_renewal_14_days_boundary():
    score, _ = _renewal_factor(_base_inputs(days_to_expiry=14, has_owner=True))
    assert score == Decimal("80")


def test_renewal_auto_renewal_notice_not_yet_missed():
    """Auto-renewal with 5 days remaining on notice window → no missed-notice penalty."""
    score, detail = _renewal_factor(_base_inputs(
        days_to_expiry=30,
        auto_renewal=True,
        notice_deadline_days=5,
    ))
    assert "missed_notice_pts" not in detail


# ─── _concentration_factor ────────────────────────────────────────────────────

def test_concentration_low_small_vendor():
    score, detail = _concentration_factor(_base_inputs(
        vendor_spend=Decimal("30000"),
        tenant_total_spend=Decimal("1000000"),
    ))
    assert score <= Decimal("30")
    assert detail["concentration_pct"] == pytest.approx(3.0)


def test_concentration_medium_15_percent():
    score, _ = _concentration_factor(_base_inputs(
        vendor_spend=Decimal("150000"),
        tenant_total_spend=Decimal("1000000"),
    ))
    assert score == Decimal("50")


def test_concentration_high_40_plus_percent():
    score, _ = _concentration_factor(_base_inputs(
        vendor_spend=Decimal("450000"),
        tenant_total_spend=Decimal("1000000"),
    ))
    assert score == Decimal("90")


def test_concentration_zero_total_spend():
    """Guard against division by zero: returns 0 factor."""
    score, _ = _concentration_factor(_base_inputs(
        vendor_spend=Decimal("100000"),
        tenant_total_spend=Decimal("0"),
    ))
    assert score == Decimal("0")


def test_concentration_25_percent_boundary():
    score, _ = _concentration_factor(_base_inputs(
        vendor_spend=Decimal("250000"),
        tenant_total_spend=Decimal("1000000"),
    ))
    assert score == Decimal("70")


# ─── _overlap_factor ──────────────────────────────────────────────────────────

def test_overlap_low_no_segment_match():
    score, _ = _overlap_factor(_base_inputs(
        composite_overlap_score=Decimal("10"),
        overlap_segment_match=False,
    ))
    assert score == Decimal("10")


def test_overlap_medium_with_segment_match():
    score, detail = _overlap_factor(_base_inputs(
        composite_overlap_score=Decimal("50"),
        overlap_segment_match=True,
    ))
    # 50 + 15 = 65
    assert score == Decimal("65")
    assert detail.get("segment_match_bonus") == 15


def test_overlap_high_clamped_at_100():
    score, _ = _overlap_factor(_base_inputs(
        composite_overlap_score=Decimal("90"),
        overlap_segment_match=True,
    ))
    assert score == Decimal("100")


def test_overlap_zero_no_match():
    score, _ = _overlap_factor(_base_inputs(
        composite_overlap_score=Decimal("0"),
        overlap_segment_match=False,
    ))
    assert score == Decimal("0")


# ─── _pricing_factor ──────────────────────────────────────────────────────────

def test_pricing_no_data_returns_neutral_50():
    score, detail = _pricing_factor(_base_inputs(
        benchmark_delta_pct=None,
        discount_vs_typical_pct=None,
    ))
    assert score == Decimal("50")
    assert detail.get("note") == "no_benchmark_data"


def test_pricing_low_risk_at_market():
    score, _ = _pricing_factor(_base_inputs(
        benchmark_delta_pct=Decimal("0"),
        discount_vs_typical_pct=Decimal("0"),
    ))
    assert score <= Decimal("30")


def test_pricing_high_risk_25_percent_above():
    score, _ = _pricing_factor(_base_inputs(
        benchmark_delta_pct=Decimal("25"),
        discount_vs_typical_pct=None,
    ))
    assert score == Decimal("90")


def test_pricing_below_typical_discount_adds_risk():
    score_no_discount, _ = _pricing_factor(_base_inputs(
        benchmark_delta_pct=Decimal("5"),
        discount_vs_typical_pct=Decimal("0"),
    ))
    score_poor_discount, _ = _pricing_factor(_base_inputs(
        benchmark_delta_pct=Decimal("5"),
        discount_vs_typical_pct=Decimal("-15"),
    ))
    assert score_poor_discount > score_no_discount


def test_pricing_high_discount_reduces_score():
    score_no_discount, _ = _pricing_factor(_base_inputs(
        benchmark_delta_pct=Decimal("10"),
        discount_vs_typical_pct=Decimal("0"),
    ))
    score_high_discount, _ = _pricing_factor(_base_inputs(
        benchmark_delta_pct=Decimal("10"),
        discount_vs_typical_pct=Decimal("15"),
    ))
    assert score_high_discount < score_no_discount


# ─── _usage_factor ────────────────────────────────────────────────────────────

def test_usage_none_returns_neutral_50():
    score, detail = _usage_factor(_base_inputs(avg_utilisation_pct=None))
    assert score == Decimal("50")
    assert detail.get("note") == "no_usage_data"


def test_usage_low_utilisation_high_risk():
    score, _ = _usage_factor(_base_inputs(avg_utilisation_pct=Decimal("10")))
    assert score == Decimal("85")


def test_usage_medium_utilisation():
    score, _ = _usage_factor(_base_inputs(avg_utilisation_pct=Decimal("50")))
    assert score == Decimal("40")


def test_usage_high_utilisation_low_risk():
    score, _ = _usage_factor(_base_inputs(avg_utilisation_pct=Decimal("90")))
    assert score == Decimal("5")


def test_usage_boundary_40_percent():
    score, _ = _usage_factor(_base_inputs(avg_utilisation_pct=Decimal("40")))
    # 40 is > 20 and <= 40 → 65
    assert score == Decimal("65")


def test_usage_boundary_20_percent():
    score, _ = _usage_factor(_base_inputs(avg_utilisation_pct=Decimal("20")))
    # <= 20 → 85
    assert score == Decimal("85")


# ─── _governance_factor ───────────────────────────────────────────────────────

def test_governance_zero_missing():
    score, detail = _governance_factor(_base_inputs(missing_attestations_count=0))
    assert score == Decimal("0")
    assert detail["missing_attestations_count"] == 0


def test_governance_one_missing():
    score, _ = _governance_factor(_base_inputs(missing_attestations_count=1))
    assert score == Decimal("30")


def test_governance_three_missing():
    score, _ = _governance_factor(_base_inputs(missing_attestations_count=3))
    assert score == Decimal("60")


def test_governance_ten_missing():
    score, _ = _governance_factor(_base_inputs(missing_attestations_count=10))
    assert score == Decimal("90")


def test_governance_boundary_two():
    score, _ = _governance_factor(_base_inputs(missing_attestations_count=2))
    assert score == Decimal("30")


def test_governance_boundary_five():
    score, _ = _governance_factor(_base_inputs(missing_attestations_count=5))
    assert score == Decimal("60")


# ─── compute_risk — full aggregator ───────────────────────────────────────────

def test_compute_risk_low_risk_all_good():
    inputs = _base_inputs()
    result = compute_risk(inputs, WEIGHTS, THRESHOLD_HIGH, THRESHOLD_MODERATE)
    assert isinstance(result, RiskResult)
    assert result.risk_level == "LOW"
    assert result.final_score < THRESHOLD_MODERATE


def test_compute_risk_moderate_risk():
    inputs = _base_inputs(
        days_to_expiry=60,
        has_owner=False,
        vendor_spend=Decimal("200000"),     # 20% concentration
        composite_overlap_score=Decimal("45"),
        overlap_segment_match=True,         # +15 → 60 overlap factor
        avg_utilisation_pct=Decimal("35"),
        missing_attestations_count=2,
    )
    result = compute_risk(inputs, WEIGHTS, THRESHOLD_HIGH, THRESHOLD_MODERATE)
    assert result.risk_level in ("MODERATE", "HIGH")
    assert result.final_score >= THRESHOLD_MODERATE


def test_compute_risk_high_risk():
    inputs = _base_inputs(
        days_to_expiry=7,
        has_owner=False,
        auto_renewal=True,
        notice_deadline_days=0,
        vendor_spend=Decimal("500000"),
        tenant_total_spend=Decimal("1000000"),
        composite_overlap_score=Decimal("80"),
        overlap_segment_match=True,
        benchmark_delta_pct=Decimal("30"),
        avg_utilisation_pct=Decimal("10"),
        missing_attestations_count=8,
    )
    result = compute_risk(inputs, WEIGHTS, THRESHOLD_HIGH, THRESHOLD_MODERATE)
    assert result.risk_level == "HIGH"
    assert result.final_score >= THRESHOLD_HIGH


def test_compute_risk_rationale_contains_all_keys():
    result = compute_risk(_base_inputs(), WEIGHTS, THRESHOLD_HIGH, THRESHOLD_MODERATE)
    assert "renewal" in result.rationale
    assert "concentration" in result.rationale
    assert "overlap" in result.rationale
    assert "pricing" in result.rationale
    assert "usage" in result.rationale
    assert "governance" in result.rationale
    assert "weights" in result.rationale


def test_compute_risk_factors_in_result():
    result = compute_risk(_base_inputs(), WEIGHTS, THRESHOLD_HIGH, THRESHOLD_MODERATE)
    assert isinstance(result.renewal_factor, Decimal)
    assert isinstance(result.concentration_factor, Decimal)
    assert Decimal("0") <= result.final_score <= Decimal("100")


def test_compute_risk_custom_thresholds():
    """Adjusting thresholds changes classification."""
    inputs = _base_inputs(
        days_to_expiry=30,
        vendor_spend=Decimal("200000"),
        tenant_total_spend=Decimal("1000000"),
    )
    result_strict = compute_risk(inputs, WEIGHTS, Decimal("20"), Decimal("10"))
    result_lenient = compute_risk(inputs, WEIGHTS, Decimal("90"), Decimal("80"))
    # Same score, different classification
    assert result_strict.final_score == result_lenient.final_score
    assert result_strict.risk_level in ("MODERATE", "HIGH")
    assert result_lenient.risk_level == "LOW"
