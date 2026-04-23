"""Unit tests for scoring/quadrant.py — classify_quadrant pure function.

Each of the four quadrants is tested across low/mid/high inputs plus boundary/edge cases.
No DB required.
"""

from decimal import Decimal

import pytest

from app.domains.portfolio_insights.scoring.quadrant import classify_quadrant

# Default cutoffs matching migration p65 server defaults
CRIT_CUT = Decimal("50")
SWITCH_CUT = Decimal("50")


# ─── STRATEGIC_LOCKIN (high criticality, high switching) ──────────────────────

def test_strategic_lockin_clear():
    result = classify_quadrant(Decimal("90"), Decimal("80"), CRIT_CUT, SWITCH_CUT)
    assert result == "STRATEGIC_LOCKIN"


def test_strategic_lockin_at_both_cutoffs():
    """Exactly on the cutoff boundary → STRATEGIC_LOCKIN (>= comparison)."""
    result = classify_quadrant(CRIT_CUT, SWITCH_CUT, CRIT_CUT, SWITCH_CUT)
    assert result == "STRATEGIC_LOCKIN"


def test_strategic_lockin_midrange():
    result = classify_quadrant(Decimal("65"), Decimal("70"), CRIT_CUT, SWITCH_CUT)
    assert result == "STRATEGIC_LOCKIN"


# ─── REPLACEABLE_CRITICAL (high criticality, low switching) ───────────────────

def test_replaceable_critical_clear():
    result = classify_quadrant(Decimal("85"), Decimal("20"), CRIT_CUT, SWITCH_CUT)
    assert result == "REPLACEABLE_CRITICAL"


def test_replaceable_critical_low_switch():
    result = classify_quadrant(Decimal("70"), Decimal("10"), CRIT_CUT, SWITCH_CUT)
    assert result == "REPLACEABLE_CRITICAL"


def test_replaceable_critical_just_below_switch_cutoff():
    """Switching at cutoff - 1 → REPLACEABLE_CRITICAL."""
    result = classify_quadrant(Decimal("80"), Decimal("49"), CRIT_CUT, SWITCH_CUT)
    assert result == "REPLACEABLE_CRITICAL"


# ─── LOW_PRIORITY (low criticality, high switching) ───────────────────────────

def test_low_priority_clear():
    result = classify_quadrant(Decimal("10"), Decimal("90"), CRIT_CUT, SWITCH_CUT)
    assert result == "LOW_PRIORITY"


def test_low_priority_just_below_crit_cutoff():
    """Criticality at cutoff - 1 → LOW_PRIORITY (given high switching)."""
    result = classify_quadrant(Decimal("49"), Decimal("75"), CRIT_CUT, SWITCH_CUT)
    assert result == "LOW_PRIORITY"


def test_low_priority_midrange():
    result = classify_quadrant(Decimal("30"), Decimal("60"), CRIT_CUT, SWITCH_CUT)
    assert result == "LOW_PRIORITY"


# ─── NON_CRITICAL (low criticality, low switching) ────────────────────────────

def test_non_critical_clear():
    result = classify_quadrant(Decimal("5"), Decimal("5"), CRIT_CUT, SWITCH_CUT)
    assert result == "NON_CRITICAL"


def test_non_critical_just_below_both_cutoffs():
    result = classify_quadrant(Decimal("49"), Decimal("49"), CRIT_CUT, SWITCH_CUT)
    assert result == "NON_CRITICAL"


def test_non_critical_zeros():
    result = classify_quadrant(Decimal("0"), Decimal("0"), CRIT_CUT, SWITCH_CUT)
    assert result == "NON_CRITICAL"


# ─── Custom cutoffs ───────────────────────────────────────────────────────────

def test_custom_cutoffs_change_quadrant():
    """With a high criticality_cutoff of 80, a score of 75 should be NON_CRITICAL (not STRATEGIC)."""
    result = classify_quadrant(Decimal("75"), Decimal("75"), Decimal("80"), Decimal("80"))
    assert result == "NON_CRITICAL"


def test_custom_cutoffs_boundary():
    """Exactly at custom cutoffs → STRATEGIC_LOCKIN."""
    result = classify_quadrant(Decimal("70"), Decimal("70"), Decimal("70"), Decimal("70"))
    assert result == "STRATEGIC_LOCKIN"
