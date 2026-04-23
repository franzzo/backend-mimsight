"""Unit tests for scoring/concentration.py — classify_concentration pure function.

Tests cover:
  - Blue (core) bucket assignment
  - Yellow (overlap) bucket assignment
  - Grey bucket assignment + None utilisation edge case
  - Priority ordering (grey > overlap > core)
  - Multi-vendor grouping
  - Empty input
No DB required.
"""

from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.domains.portfolio_insights.scoring.concentration import (
    CORE_OVERLAP_THRESHOLD,
    CORE_UTIL_THRESHOLD,
    GREY_UTIL_THRESHOLD,
    SubscriptionConcentrationInput,
    VendorConcentrationResult,
    classify_concentration,
)

V1 = uuid4()
V2 = uuid4()


def _sub(
    vendor_id: UUID = V1,
    cost: float = 100_000,
    overlap: float = 0,
    util: float | None = 80,
) -> SubscriptionConcentrationInput:
    return SubscriptionConcentrationInput(
        subscription_id=uuid4(),
        vendor_id=vendor_id,
        annual_cost=Decimal(str(cost)),
        composite_overlap_score=Decimal(str(overlap)),
        utilisation_pct=Decimal(str(util)) if util is not None else None,
    )


# ─── Empty input ──────────────────────────────────────────────────────────────

def test_empty_returns_empty():
    assert classify_concentration([]) == []


# ─── Core (Blue) bucket ───────────────────────────────────────────────────────

def test_core_bucket_low_overlap_high_util():
    subs = [_sub(overlap=10, util=80)]
    results = classify_concentration(subs)
    assert len(results) == 1
    r = results[0]
    assert r.core_spend == Decimal("100000")
    assert r.overlap_spend == Decimal("0")
    assert r.grey_spend == Decimal("0")


def test_core_bucket_at_util_threshold():
    """util == GREY_UTIL_THRESHOLD + 1 AND overlap < CORE_OVERLAP_THRESHOLD → core."""
    util = float(GREY_UTIL_THRESHOLD) + 1
    subs = [_sub(overlap=0, util=util)]
    r = classify_concentration(subs)[0]
    assert r.core_spend > 0
    assert r.grey_spend == 0


def test_core_bucket_medium_overlap_medium_util():
    subs = [_sub(overlap=35, util=60)]
    r = classify_concentration(subs)[0]
    assert r.core_spend == Decimal("100000")
    assert r.overlap_spend == 0
    assert r.grey_spend == 0


# ─── Yellow (overlap) bucket ──────────────────────────────────────────────────

def test_overlap_bucket_high_overlap_high_util():
    """High util (> grey) + high overlap → yellow."""
    subs = [_sub(overlap=float(CORE_OVERLAP_THRESHOLD), util=60)]
    r = classify_concentration(subs)[0]
    assert r.overlap_spend == Decimal("100000")
    assert r.core_spend == 0
    assert r.grey_spend == 0


def test_overlap_bucket_just_at_threshold():
    subs = [_sub(overlap=float(CORE_OVERLAP_THRESHOLD), util=55)]
    r = classify_concentration(subs)[0]
    assert r.overlap_spend == Decimal("100000")


def test_overlap_bucket_very_high_overlap():
    subs = [_sub(overlap=90, util=70)]
    r = classify_concentration(subs)[0]
    assert r.overlap_spend == Decimal("100000")
    assert r.grey_spend == 0


# ─── Grey bucket ──────────────────────────────────────────────────────────────

def test_grey_bucket_low_util():
    subs = [_sub(util=float(GREY_UTIL_THRESHOLD))]
    r = classify_concentration(subs)[0]
    assert r.grey_spend == Decimal("100000")
    assert r.core_spend == 0
    assert r.overlap_spend == 0


def test_grey_bucket_none_utilisation():
    """None utilisation is treated as grey (worst-case assumption)."""
    subs = [_sub(util=None)]
    r = classify_concentration(subs)[0]
    assert r.grey_spend == Decimal("100000")


def test_grey_bucket_zero_util():
    subs = [_sub(util=0)]
    r = classify_concentration(subs)[0]
    assert r.grey_spend == Decimal("100000")


# ─── Priority: grey > overlap > core ─────────────────────────────────────────

def test_grey_wins_over_high_overlap():
    """Even with high overlap, low util → grey (priority 1)."""
    subs = [_sub(overlap=80, util=float(GREY_UTIL_THRESHOLD))]
    r = classify_concentration(subs)[0]
    assert r.grey_spend == Decimal("100000")
    assert r.overlap_spend == 0


def test_grey_wins_over_none_util_and_high_overlap():
    subs = [_sub(overlap=95, util=None)]
    r = classify_concentration(subs)[0]
    assert r.grey_spend == Decimal("100000")


# ─── Multi-vendor grouping ────────────────────────────────────────────────────

def test_two_vendors_aggregated_separately():
    subs = [
        _sub(vendor_id=V1, cost=200_000, overlap=0, util=80),
        _sub(vendor_id=V2, cost=50_000, overlap=60, util=60),
    ]
    results = {r.vendor_id: r for r in classify_concentration(subs)}
    assert results[V1].core_spend == Decimal("200000")
    assert results[V2].overlap_spend == Decimal("50000")


def test_same_vendor_multiple_subs_totalled():
    subs = [
        _sub(vendor_id=V1, cost=100_000, overlap=0, util=90),     # core
        _sub(vendor_id=V1, cost=50_000, overlap=70, util=60),      # overlap
        _sub(vendor_id=V1, cost=30_000, util=float(GREY_UTIL_THRESHOLD)),  # grey
    ]
    r = classify_concentration(subs)[0]
    assert r.vendor_id == V1
    assert r.total_spend == Decimal("180000")
    assert r.core_spend == Decimal("100000")
    assert r.overlap_spend == Decimal("50000")
    assert r.grey_spend == Decimal("30000")


# ─── Totals consistency ───────────────────────────────────────────────────────

def test_bucket_totals_sum_to_total_spend():
    subs = [
        _sub(vendor_id=V1, cost=120_000, overlap=0, util=90),
        _sub(vendor_id=V1, cost=80_000, overlap=55, util=60),
        _sub(vendor_id=V1, cost=40_000, util=20),
    ]
    r = classify_concentration(subs)[0]
    assert r.core_spend + r.overlap_spend + r.grey_spend == r.total_spend


# ─── Module constants guard ───────────────────────────────────────────────────

def test_committed_constant_values():
    """§16 Q1 committed defaults must not drift."""
    assert CORE_OVERLAP_THRESHOLD == Decimal("40")
    assert GREY_UTIL_THRESHOLD == Decimal("30")
    assert CORE_UTIL_THRESHOLD == Decimal("50")
