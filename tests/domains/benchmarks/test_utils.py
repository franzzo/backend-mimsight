"""Unit tests for benchmark pricing network pure-math utilities.

All functions under test are stateless (no DB, no mocks needed).
Tests cover _percentile and _estimate_percentile including the GAP-10B fix
(above-p75 extrapolation now uses full IQR instead of p75 − median).
"""

from decimal import Decimal

import pytest

from app.domains.benchmarks.utils import _estimate_percentile, _percentile


# ═══════════════════════════════════════════════════════════════════════════
# _percentile — linear-interpolation percentile (numpy-compatible)
# ═══════════════════════════════════════════════════════════════════════════


def test_percentile_empty_list_returns_none():
    assert _percentile([], 50) is None


def test_percentile_single_element_any_pct():
    """Single element must return that element for any percentile."""
    assert _percentile([Decimal("42")], 0) == Decimal("42")
    assert _percentile([Decimal("42")], 50) == Decimal("42")
    assert _percentile([Decimal("42")], 100) == Decimal("42")


def test_percentile_two_elements_median():
    """p50 of [10, 20] = 15 (linear interpolation midpoint)."""
    result = _percentile([Decimal("10"), Decimal("20")], 50)
    assert result == Decimal("15.00")


def test_percentile_two_elements_p25():
    """p25 of [10, 20]: idx=0.25, frac=0.25 → 10×0.75 + 20×0.25 = 12.50."""
    result = _percentile([Decimal("10"), Decimal("20")], 25)
    assert result == Decimal("12.50")


def test_percentile_two_elements_p100():
    """p100 always returns the maximum element."""
    result = _percentile([Decimal("10"), Decimal("20")], 100)
    assert result == Decimal("20")


def test_percentile_five_sorted_elements():
    """[10, 20, 30, 40, 50]: p25=20, p50=30, p75=40 (integer indices)."""
    vals = [Decimal(str(v)) for v in [10, 20, 30, 40, 50]]
    assert _percentile(vals, 25) == Decimal("20.00")
    assert _percentile(vals, 50) == Decimal("30.00")
    assert _percentile(vals, 75) == Decimal("40.00")
    assert _percentile(vals, 100) == Decimal("50")


def test_percentile_unsorted_input_sorts_before_computing():
    """Function must sort its input — order must not affect result."""
    shuffled = [Decimal("50"), Decimal("10"), Decimal("30"), Decimal("40"), Decimal("20")]
    sorted_ = [Decimal(str(v)) for v in [10, 20, 30, 40, 50]]
    assert _percentile(shuffled, 50) == _percentile(sorted_, 50)


def test_percentile_interpolation_between_elements():
    """p37.5 of [0, 100]: idx=0.375, frac=0.375 → 37.50."""
    result = _percentile([Decimal("0"), Decimal("100")], 37.5)
    assert result == Decimal("37.50")


def test_percentile_result_quantized_to_cents():
    """All results are quantized to 2 decimal places (Decimal('0.01'))."""
    vals = [Decimal("1"), Decimal("3")]
    result = _percentile(vals, 33)
    # result should have at most 2 decimal places
    assert result == result.quantize(Decimal("0.01"))


# ═══════════════════════════════════════════════════════════════════════════
# _estimate_percentile — quadrant-based interpolation from aggregate stats
# ═══════════════════════════════════════════════════════════════════════════

# Reference quartiles used across all tests below.
_P25 = Decimal("100")
_MED = Decimal("150")
_P75 = Decimal("200")
# IQR = P75 - P25 = 100  (used after GAP-10B fix)


class TestEstimatePercentileBelowP25:
    def test_at_zero(self):
        """Cost = 0 → 0th percentile."""
        result = _estimate_percentile(Decimal("0"), _P25, _MED, _P75)
        assert result == 0

    def test_at_midpoint_below_p25(self):
        """Cost = 50 (half of P25=100) → round(25 × 50/100) = 13."""
        result = _estimate_percentile(Decimal("50"), _P25, _MED, _P75)
        assert result == 13

    def test_at_p25_boundary(self):
        """Cost = P25 → exactly 25th percentile."""
        result = _estimate_percentile(_P25, _P25, _MED, _P75)
        assert result == 25

    def test_capped_at_25(self):
        """Result never exceeds 25 within this branch."""
        result = _estimate_percentile(_P25, _P25, _MED, _P75)
        assert result <= 25

    def test_p25_zero_guard(self):
        """When P25 ≤ 0 the branch returns 0 to avoid division by zero."""
        result = _estimate_percentile(Decimal("5"), Decimal("0"), _MED, _P75)
        assert result == 0


class TestEstimatePercentileP25ToMedian:
    def test_at_p25(self):
        """Cost = P25 → 25 (lower boundary of this band; also caught by branch above)."""
        result = _estimate_percentile(_P25, _P25, _MED, _P75)
        assert result == 25

    def test_midpoint(self):
        """Cost = 125 (midway P25→median): round(25 + 25×25/50) = 38."""
        result = _estimate_percentile(Decimal("125"), _P25, _MED, _P75)
        assert result == 38

    def test_at_median_boundary(self):
        """Cost = median → exactly 50th percentile."""
        result = _estimate_percentile(_MED, _P25, _MED, _P75)
        assert result == 50

    def test_zero_span_guard(self):
        """When P25 = median (span=0) return 25 without division-by-zero."""
        result = _estimate_percentile(
            Decimal("101"),  # just above p25=100, but <= median=100 impossible — hits next branch
            Decimal("100"), Decimal("100"), _P75,
        )
        # span = median - p25 = 0 would trigger guard; but 101 > median(100) too,
        # so it falls to median→p75 branch: span = 200-100=100, round(50+0.25) = 50
        assert result == 50


class TestEstimatePercentileMedianToP75:
    def test_at_median(self):
        """Cost = median → 50 (lower boundary of this band)."""
        result = _estimate_percentile(_MED, _P25, _MED, _P75)
        assert result == 50

    def test_midpoint(self):
        """Cost = 175 (midway median→P75): round(50 + 25×25/50) = 62 (rounds 62.5→62)."""
        result = _estimate_percentile(Decimal("175"), _P25, _MED, _P75)
        assert result == 62

    def test_at_p75_boundary(self):
        """Cost = P75 → exactly 75th percentile."""
        result = _estimate_percentile(_P75, _P25, _MED, _P75)
        assert result == 75

    def test_zero_span_guard(self):
        """When median = P75 (span=0) return 50 without division-by-zero."""
        result = _estimate_percentile(
            Decimal("155"), _P25, Decimal("150"), Decimal("150")
        )
        # span = p75-median = 0, guard returns 50
        assert result == 50


class TestEstimatePercentileAboveP75:
    """GAP-10B fix: span is now IQR = p75 − p25, not p75 − median."""

    def test_at_p75_returns_75(self):
        """Cost = P75 → caught by the ≤ p75 branch above; not extrapolated."""
        result = _estimate_percentile(_P75, _P25, _MED, _P75)
        assert result == 75

    def test_half_iqr_above_p75(self):
        """Cost = P75 + 0.5×IQR → round(75 + 25×50/100) = 88.

        With the old span (p75−median=50): round(75 + 25×50/50) = 100 — wrong.
        With the new span (IQR=100):        round(75 + 25×50/100) = 88   — correct.
        """
        result = _estimate_percentile(Decimal("250"), _P25, _MED, _P75)
        assert result == 88  # not 100 as the old formula would produce

    def test_one_iqr_above_p75_caps_at_100(self):
        """Cost = P75 + IQR → round(75 + 25) = 100, capped at 100."""
        result = _estimate_percentile(Decimal("300"), _P25, _MED, _P75)
        assert result == 100

    def test_far_above_p75_capped_at_100(self):
        """Extreme outlier → always capped at 100, never exceeds it."""
        result = _estimate_percentile(Decimal("99999"), _P25, _MED, _P75)
        assert result == 100

    def test_zero_iqr_guard(self):
        """When P25 = P75 (all contributors priced identically) return 75."""
        result = _estimate_percentile(
            Decimal("105"), Decimal("100"), Decimal("100"), Decimal("100")
        )
        assert result == 75

    def test_result_type_is_int(self):
        """_estimate_percentile always returns a plain int."""
        result = _estimate_percentile(Decimal("250"), _P25, _MED, _P75)
        assert isinstance(result, int)
