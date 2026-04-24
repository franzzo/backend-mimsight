"""Unit tests for scoring/insights.py — rule primitives and run_all_rules.

Tests cover:
  - Each rule class: at least 3 cases (no-emit, low-confidence, high-confidence)
  - run_all_rules: sorting by severity/confidence, empty context
  - Confidence band discipline: no result emitted below 30
No DB required.
"""

from decimal import Decimal
from uuid import uuid4

import pytest

from app.domains.portfolio_insights.scoring.insights import (
    AboveMarketPricingRule,
    AllPricingBenchmarksUnknownRule,
    AutoRenewalNoticeMissedRule,
    BenchmarkSnapshot,
    ConsolidationOpportunityRule,
    CriticalRenewal90DaysRule,
    CrossSegmentOverlapSprawlRule,
    CrossVendorBenchmarkDuplicationRule,
    DiscountBelowTypicalRule,
    DormantSubscriptionRule,
    EmbeddedHighRiskDoubleJeopardyRule,
    EmbeddednessSnapshot,
    HighEmbedLowSwitchingAvailabilityRule,
    HighOverlapSameSegmentRule,
    HighRiskVendorNoMitigationRule,
    ImminentRenewalNoOwnerRule,
    LowUsageHighEmbeddednessRule,
    MajorityContractsUnownedRule,
    MissingAttestationRule,
    MultipleHighRiskVendorsRule,
    OverlapSnapshot,
    RenewalClusterBottleneckRule,
    RenewalSnapshot,
    RulePrimitiveResult,
    SeatInflationRule,
    SegmentConcentrationRule,
    SingleVendorOverexposureRule,
    StrategicLockinRenewalRiskRule,
    TenantAnalyticsContext,
    UnderutilizedHighCostRule,
    UnownedContractRule,
    UtilisationSnapshot,
    VendorRiskScoreSnapshot,
    _ALL_RULES,
    run_all_rules,
)

_TENANT = uuid4()


def _ctx(**kwargs) -> TenantAnalyticsContext:
    defaults = dict(
        tenant_id=_TENANT,
        risk_scores=[],
        overlaps=[],
        renewals=[],
        utilisation=[],
        embeddedness=[],
        benchmarks=[],
    )
    defaults.update(kwargs)
    return TenantAnalyticsContext(**defaults)


def _overlap(
    score: float = 70,
    segment_match: bool = True,
    segment: str = "OIL",
    vendor_a_id=None,
    vendor_b_id=None,
) -> OverlapSnapshot:
    return OverlapSnapshot(
        overlap_id=uuid4(),
        vendor_a_id=vendor_a_id or uuid4(),
        vendor_b_id=vendor_b_id or uuid4(),
        vendor_a_name="VendorA",
        vendor_b_name="VendorB",
        composite_overlap_score=Decimal(str(score)),
        segment_match=segment_match,
        market_segment=segment,
    )


def _renewal(
    days: int | None = 200,
    has_owner: bool = True,
    auto_renewal: bool = False,
    notice_days: int | None = 30,
    crit: float = 1,
    cost: float = 50000,
    vendor_id=None,
) -> RenewalSnapshot:
    return RenewalSnapshot(
        subscription_id=uuid4(),
        vendor_id=vendor_id or uuid4(),
        vendor_name="TestVendor",
        contract_id=uuid4(),
        days_to_expiry=days,
        has_owner=has_owner,
        auto_renewal=auto_renewal,
        notice_deadline_days=notice_days,
        criticality_value=Decimal(str(crit)),
        annual_cost=Decimal(str(cost)),
    )


def _util(
    vendor_id=None,
    sub_id=None,
    util_pct: float | None = 80,
    cost: float = 50000,
    seats: int | None = 20,
    active: int | None = 16,
) -> UtilisationSnapshot:
    return UtilisationSnapshot(
        subscription_id=sub_id or uuid4(),
        vendor_id=vendor_id or uuid4(),
        vendor_name="UtilVendor",
        avg_utilisation_pct=Decimal(str(util_pct)) if util_pct is not None else None,
        licensed_seats=seats,
        active_seats=active,
        annual_cost=Decimal(str(cost)),
    )


def _embed(
    vendor_id=None,
    sub_id=None,
    embed_score: float = 10,
    switch_diff: float = 70,
) -> EmbeddednessSnapshot:
    return EmbeddednessSnapshot(
        subscription_id=sub_id or uuid4(),
        vendor_id=vendor_id or uuid4(),
        vendor_name="EmbedVendor",
        embed_score=Decimal(str(embed_score)),
        embed_label="HIGH" if embed_score >= 9 else ("MEDIUM" if embed_score >= 6 else "LOW"),
        switching_difficulty=Decimal(str(switch_diff)),
    )


def _risk_score(
    vendor_id=None,
    risk_level: str = "LOW",
    final_score: float = 20,
    spend_pct: float = 5,
    governance_factor: float = 10,
    renewal_factor: float = 5,
    concentration_factor: float = 10,
) -> VendorRiskScoreSnapshot:
    return VendorRiskScoreSnapshot(
        vendor_id=vendor_id or uuid4(),
        vendor_name="RiskVendor",
        final_score=Decimal(str(final_score)),
        risk_level=risk_level,
        renewal_factor=Decimal(str(renewal_factor)),
        concentration_factor=Decimal(str(concentration_factor)),
        overlap_factor=Decimal("10"),
        pricing_factor=Decimal("10"),
        usage_factor=Decimal("10"),
        governance_factor=Decimal(str(governance_factor)),
        spend_pct=Decimal(str(spend_pct)),
    )


def _bm(
    vendor_id=None,
    delta_pct: float | None = None,
    discount_vs_typical: float | None = None,
) -> BenchmarkSnapshot:
    return BenchmarkSnapshot(
        subscription_id=uuid4(),
        vendor_id=vendor_id or uuid4(),
        vendor_name="BmVendor",
        product_id=uuid4(),
        benchmark_delta_pct=Decimal(str(delta_pct)) if delta_pct is not None else None,
        discount_vs_typical_pct=Decimal(str(discount_vs_typical)) if discount_vs_typical is not None else None,
    )


# ─── run_all_rules — empty context ────────────────────────────────────────────

def test_run_all_rules_empty_context_returns_list():
    results = run_all_rules(_ctx())
    assert isinstance(results, list)


def test_run_all_rules_results_sorted_high_first():
    v = uuid4()
    ctx = _ctx(
        risk_scores=[_risk_score(vendor_id=v, risk_level="HIGH", final_score=85, spend_pct=45)],
        overlaps=[_overlap(score=90, segment_match=True)],
        renewals=[_renewal(days=5, has_owner=False)],
    )
    results = run_all_rules(ctx)
    if len(results) > 1:
        severities = [r.severity for r in results]
        order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        for i in range(len(severities) - 1):
            assert order[severities[i]] <= order[severities[i + 1]]


def test_run_all_rules_no_result_below_min_confidence():
    results = run_all_rules(_ctx())
    for r in results:
        assert r.confidence >= Decimal("30"), f"Rule {r.rule_code} emitted with confidence {r.confidence}"


# ─── HighOverlapSameSegmentRule ────────────────────────────────────────────────

def test_high_overlap_same_segment_emits():
    ctx = _ctx(overlaps=[_overlap(score=80, segment_match=True)])
    results = HighOverlapSameSegmentRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].rule_code == "OVERLAP_HIGH_SAME_SEGMENT"


def test_high_overlap_no_segment_match_does_not_emit():
    ctx = _ctx(overlaps=[_overlap(score=90, segment_match=False)])
    results = HighOverlapSameSegmentRule().evaluate(ctx)
    assert results == []


def test_high_overlap_low_score_does_not_emit():
    ctx = _ctx(overlaps=[_overlap(score=15, segment_match=True)])
    results = HighOverlapSameSegmentRule().evaluate(ctx)
    assert results == []


def test_high_overlap_below_threshold_does_not_emit():
    ctx = _ctx(overlaps=[_overlap(score=50, segment_match=True)])
    results = HighOverlapSameSegmentRule().evaluate(ctx)
    assert results == []


def test_high_overlap_result_has_two_vendor_ids():
    ctx = _ctx(overlaps=[_overlap(score=75, segment_match=True)])
    results = HighOverlapSameSegmentRule().evaluate(ctx)
    assert len(results[0].vendor_ids) == 2


# ─── CrossVendorBenchmarkDuplicationRule ──────────────────────────────────────

def test_benchmark_duplication_above_threshold_emits():
    ctx = _ctx(overlaps=[_overlap(score=60, segment_match=False)])
    results = CrossVendorBenchmarkDuplicationRule().evaluate(ctx)
    assert len(results) >= 1


def test_benchmark_duplication_below_threshold_no_emit():
    ctx = _ctx(overlaps=[_overlap(score=30, segment_match=False)])
    results = CrossVendorBenchmarkDuplicationRule().evaluate(ctx)
    assert results == []


def test_benchmark_duplication_high_confidence():
    ctx = _ctx(overlaps=[_overlap(score=90, segment_match=False)])
    results = CrossVendorBenchmarkDuplicationRule().evaluate(ctx)
    if results:
        assert results[0].confidence >= Decimal("50")


# ─── ConsolidationOpportunityRule ─────────────────────────────────────────────

def test_consolidation_fewer_than_3_vendors_no_emit():
    ctx = _ctx(overlaps=[_overlap(score=80)])
    results = ConsolidationOpportunityRule().evaluate(ctx)
    assert results == []


def test_consolidation_3_or_more_vendors_emits():
    v1, v2, v3 = uuid4(), uuid4(), uuid4()
    ctx = _ctx(overlaps=[
        _overlap(score=70, vendor_a_id=v1, vendor_b_id=v2),
        _overlap(score=65, vendor_a_id=v2, vendor_b_id=v3),
        _overlap(score=50, vendor_a_id=v1, vendor_b_id=v3),
    ])
    results = ConsolidationOpportunityRule().evaluate(ctx)
    assert len(results) == 1
    assert len(results[0].vendor_ids) >= 3


def test_consolidation_low_overlap_no_emit():
    ctx = _ctx(overlaps=[
        _overlap(score=20),
        _overlap(score=15),
    ])
    results = ConsolidationOpportunityRule().evaluate(ctx)
    assert results == []


# ─── ImminentRenewalNoOwnerRule ────────────────────────────────────────────────

def test_imminent_no_owner_emits():
    ctx = _ctx(renewals=[_renewal(days=20, has_owner=False)])
    results = ImminentRenewalNoOwnerRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].rule_code == "RENEWAL_IMMINENT_NO_OWNER"


def test_imminent_has_owner_no_emit():
    ctx = _ctx(renewals=[_renewal(days=20, has_owner=True)])
    results = ImminentRenewalNoOwnerRule().evaluate(ctx)
    assert results == []


def test_imminent_far_expiry_no_emit():
    ctx = _ctx(renewals=[_renewal(days=180, has_owner=False)])
    results = ImminentRenewalNoOwnerRule().evaluate(ctx)
    assert results == []


def test_imminent_very_close_expiry_high_confidence():
    ctx = _ctx(renewals=[_renewal(days=3, has_owner=False)])
    results = ImminentRenewalNoOwnerRule().evaluate(ctx)
    assert results[0].confidence >= Decimal("80")


# ─── AutoRenewalNoticeMissedRule ───────────────────────────────────────────────

def test_auto_renewal_notice_missed_emits():
    ctx = _ctx(renewals=[_renewal(auto_renewal=True, notice_days=-5)])
    results = AutoRenewalNoticeMissedRule().evaluate(ctx)
    assert len(results) == 1


def test_auto_renewal_notice_not_missed_no_emit():
    ctx = _ctx(renewals=[_renewal(auto_renewal=True, notice_days=5)])
    results = AutoRenewalNoticeMissedRule().evaluate(ctx)
    assert results == []


def test_auto_renewal_not_enabled_no_emit():
    ctx = _ctx(renewals=[_renewal(auto_renewal=False, notice_days=-5)])
    results = AutoRenewalNoticeMissedRule().evaluate(ctx)
    assert results == []


def test_auto_renewal_notice_exactly_zero_emits():
    ctx = _ctx(renewals=[_renewal(auto_renewal=True, notice_days=0)])
    results = AutoRenewalNoticeMissedRule().evaluate(ctx)
    assert len(results) == 1


# ─── CriticalRenewal90DaysRule ─────────────────────────────────────────────────

def test_critical_renewals_multiple_emits():
    ctx = _ctx(renewals=[
        _renewal(days=30, crit=2),
        _renewal(days=60, crit=3),
        _renewal(days=90, crit=2),
    ])
    results = CriticalRenewal90DaysRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].metric_json["renewal_count"] == 3


def test_critical_renewals_only_one_no_emit():
    ctx = _ctx(renewals=[_renewal(days=30, crit=3)])
    results = CriticalRenewal90DaysRule().evaluate(ctx)
    assert results == []


def test_critical_renewals_beyond_90_days_excluded():
    ctx = _ctx(renewals=[
        _renewal(days=30, crit=3),
        _renewal(days=91, crit=3),   # outside 90-day window
    ])
    results = CriticalRenewal90DaysRule().evaluate(ctx)
    assert results == []  # only 1 within window


def test_critical_renewals_low_criticality_excluded():
    """Criticality < 2 not counted."""
    ctx = _ctx(renewals=[
        _renewal(days=30, crit=1),
        _renewal(days=60, crit=1),
    ])
    results = CriticalRenewal90DaysRule().evaluate(ctx)
    assert results == []


# ─── SingleVendorOverexposureRule ─────────────────────────────────────────────

def test_single_vendor_overexposure_emits():
    ctx = _ctx(risk_scores=[_risk_score(spend_pct=40)])
    results = SingleVendorOverexposureRule().evaluate(ctx)
    assert len(results) == 1


def test_single_vendor_below_threshold_no_emit():
    ctx = _ctx(risk_scores=[_risk_score(spend_pct=25)])
    results = SingleVendorOverexposureRule().evaluate(ctx)
    assert results == []


def test_single_vendor_at_threshold_emits():
    ctx = _ctx(risk_scores=[_risk_score(spend_pct=30)])
    results = SingleVendorOverexposureRule().evaluate(ctx)
    assert len(results) == 1


# ─── SegmentConcentrationRule ──────────────────────────────────────────────────

def test_segment_concentration_high_overlap_same_segment_emits():
    ctx = _ctx(overlaps=[
        _overlap(score=70, segment_match=True, segment="OIL"),
        _overlap(score=65, segment_match=True, segment="OIL"),
    ])
    results = SegmentConcentrationRule().evaluate(ctx)
    assert any(r.metric_json.get("segment") == "OIL" for r in results)


def test_segment_concentration_below_threshold_no_emit():
    ctx = _ctx(overlaps=[_overlap(score=40, segment_match=True, segment="OIL")])
    results = SegmentConcentrationRule().evaluate(ctx)
    assert results == []


def test_segment_concentration_no_segment_tag_excluded():
    ov = _overlap(score=80, segment_match=True)
    ov.market_segment = None
    ctx = _ctx(overlaps=[ov])
    results = SegmentConcentrationRule().evaluate(ctx)
    assert results == []


# ─── AboveMarketPricingRule ────────────────────────────────────────────────────

def test_above_market_pricing_emits():
    ctx = _ctx(benchmarks=[_bm(delta_pct=20)])
    results = AboveMarketPricingRule().evaluate(ctx)
    assert len(results) == 1


def test_above_market_pricing_below_threshold_no_emit():
    ctx = _ctx(benchmarks=[_bm(delta_pct=5)])
    results = AboveMarketPricingRule().evaluate(ctx)
    assert results == []


def test_above_market_pricing_none_delta_no_emit():
    ctx = _ctx(benchmarks=[_bm(delta_pct=None)])
    results = AboveMarketPricingRule().evaluate(ctx)
    assert results == []


# ─── DiscountBelowTypicalRule ──────────────────────────────────────────────────

def test_discount_below_typical_emits():
    ctx = _ctx(benchmarks=[_bm(discount_vs_typical=-15)])
    results = DiscountBelowTypicalRule().evaluate(ctx)
    assert len(results) == 1


def test_discount_above_typical_no_emit():
    ctx = _ctx(benchmarks=[_bm(discount_vs_typical=5)])
    results = DiscountBelowTypicalRule().evaluate(ctx)
    assert results == []


def test_discount_none_no_emit():
    ctx = _ctx(benchmarks=[_bm(discount_vs_typical=None)])
    results = DiscountBelowTypicalRule().evaluate(ctx)
    assert results == []


# ─── UnderutilizedHighCostRule ─────────────────────────────────────────────────

def test_underutilized_high_cost_emits():
    subs = [
        _util(util_pct=20, cost=500_000),
        _util(util_pct=80, cost=100_000),
        _util(util_pct=90, cost=100_000),
        _util(util_pct=95, cost=200_000),
    ]
    ctx = _ctx(utilisation=subs)
    results = UnderutilizedHighCostRule().evaluate(ctx)
    assert len(results) >= 1


def test_underutilized_low_cost_no_emit():
    """Low-cost sub even with low utilisation does not emit (not in top quartile)."""
    subs = [
        _util(util_pct=10, cost=1_000),
        _util(util_pct=90, cost=500_000),
        _util(util_pct=85, cost=400_000),
        _util(util_pct=80, cost=300_000),
    ]
    ctx = _ctx(utilisation=subs)
    results = UnderutilizedHighCostRule().evaluate(ctx)
    # The 10% util sub has the lowest cost → won't pass cost threshold
    assert not any(r.metric_json.get("avg_utilisation_pct") == 10.0 for r in results)


def test_underutilized_empty_no_emit():
    ctx = _ctx(utilisation=[])
    results = UnderutilizedHighCostRule().evaluate(ctx)
    assert results == []


# ─── DormantSubscriptionRule ────────────────────────────────────────────────────

def test_dormant_zero_util_emits():
    ctx = _ctx(utilisation=[_util(util_pct=0)])
    results = DormantSubscriptionRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].severity == "MEDIUM"


def test_dormant_none_util_emits_with_lower_confidence():
    ctx = _ctx(utilisation=[_util(util_pct=None)])
    results = DormantSubscriptionRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].confidence == Decimal("45")


def test_dormant_active_subscription_no_emit():
    ctx = _ctx(utilisation=[_util(util_pct=60)])
    results = DormantSubscriptionRule().evaluate(ctx)
    assert results == []


# ─── MissingAttestationRule ─────────────────────────────────────────────────────

def test_missing_attestation_high_governance_factor_emits():
    ctx = _ctx(risk_scores=[_risk_score(governance_factor=70)])
    results = MissingAttestationRule().evaluate(ctx)
    assert len(results) == 1


def test_missing_attestation_low_governance_no_emit():
    ctx = _ctx(risk_scores=[_risk_score(governance_factor=30)])
    results = MissingAttestationRule().evaluate(ctx)
    assert results == []


def test_missing_attestation_empty_no_emit():
    ctx = _ctx(risk_scores=[])
    results = MissingAttestationRule().evaluate(ctx)
    assert results == []


# ─── UnownedContractRule ────────────────────────────────────────────────────────

def test_unowned_contract_approaching_emits():
    ctx = _ctx(renewals=[_renewal(days=60, has_owner=False)])
    results = UnownedContractRule().evaluate(ctx)
    assert len(results) == 1


def test_unowned_contract_has_owner_no_emit():
    ctx = _ctx(renewals=[_renewal(days=60, has_owner=True)])
    results = UnownedContractRule().evaluate(ctx)
    assert results == []


def test_unowned_contract_far_expiry_no_emit():
    ctx = _ctx(renewals=[_renewal(days=300, has_owner=False)])
    results = UnownedContractRule().evaluate(ctx)
    assert results == []


# ─── HighEmbedLowSwitchingAvailabilityRule ─────────────────────────────────────

def test_high_embed_high_switch_emits():
    ctx = _ctx(embeddedness=[_embed(embed_score=10, switch_diff=70)])
    results = HighEmbedLowSwitchingAvailabilityRule().evaluate(ctx)
    assert len(results) == 1


def test_high_embed_low_switch_no_emit():
    ctx = _ctx(embeddedness=[_embed(embed_score=10, switch_diff=30)])
    results = HighEmbedLowSwitchingAvailabilityRule().evaluate(ctx)
    assert results == []


def test_low_embed_high_switch_no_emit():
    ctx = _ctx(embeddedness=[_embed(embed_score=4, switch_diff=90)])
    results = HighEmbedLowSwitchingAvailabilityRule().evaluate(ctx)
    assert results == []


def test_multiple_high_embed_vendors_aggregated():
    ctx = _ctx(embeddedness=[
        _embed(embed_score=10, switch_diff=75),
        _embed(embed_score=9, switch_diff=70),
    ])
    results = HighEmbedLowSwitchingAvailabilityRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].metric_json["at_risk_count"] == 2


# ─── HighRiskVendorNoMitigationRule ─────────────────────────────────────────────

def test_high_risk_vendor_emits():
    ctx = _ctx(risk_scores=[_risk_score(risk_level="HIGH", final_score=80)])
    results = HighRiskVendorNoMitigationRule().evaluate(ctx)
    assert len(results) == 1


def test_moderate_risk_vendor_no_emit():
    ctx = _ctx(risk_scores=[_risk_score(risk_level="MODERATE", final_score=55)])
    results = HighRiskVendorNoMitigationRule().evaluate(ctx)
    assert results == []


def test_low_risk_vendor_no_emit():
    ctx = _ctx(risk_scores=[_risk_score(risk_level="LOW", final_score=25)])
    results = HighRiskVendorNoMitigationRule().evaluate(ctx)
    assert results == []


# ─── MultipleHighRiskVendorsRule ────────────────────────────────────────────────

def test_multiple_high_risk_three_vendors_emits():
    ctx = _ctx(risk_scores=[
        _risk_score(risk_level="HIGH", final_score=80),
        _risk_score(risk_level="HIGH", final_score=75),
        _risk_score(risk_level="HIGH", final_score=72),
    ])
    results = MultipleHighRiskVendorsRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].metric_json["high_risk_vendor_count"] == 3


def test_multiple_high_risk_two_vendors_no_emit():
    ctx = _ctx(risk_scores=[
        _risk_score(risk_level="HIGH"),
        _risk_score(risk_level="HIGH"),
    ])
    results = MultipleHighRiskVendorsRule().evaluate(ctx)
    assert results == []


def test_multiple_high_risk_only_moderate_no_emit():
    ctx = _ctx(risk_scores=[
        _risk_score(risk_level="MODERATE"),
        _risk_score(risk_level="MODERATE"),
        _risk_score(risk_level="MODERATE"),
    ])
    results = MultipleHighRiskVendorsRule().evaluate(ctx)
    assert results == []


# ─── AllPricingBenchmarksUnknownRule ────────────────────────────────────────────

def test_all_benchmarks_none_emits():
    ctx = _ctx(benchmarks=[_bm(delta_pct=None), _bm(delta_pct=None)])
    results = AllPricingBenchmarksUnknownRule().evaluate(ctx)
    assert len(results) == 1


def test_one_benchmark_known_no_emit():
    ctx = _ctx(benchmarks=[_bm(delta_pct=5), _bm(delta_pct=None)])
    results = AllPricingBenchmarksUnknownRule().evaluate(ctx)
    assert results == []


def test_no_benchmarks_no_emit():
    ctx = _ctx(benchmarks=[])
    results = AllPricingBenchmarksUnknownRule().evaluate(ctx)
    assert results == []


# ─── StrategicLockinRenewalRiskRule ─────────────────────────────────────────────

def test_strategic_lockin_renewal_emits_when_high_conc_and_imminent():
    v = uuid4()
    ctx = _ctx(
        risk_scores=[_risk_score(vendor_id=v, concentration_factor=65, renewal_factor=40)],
        renewals=[_renewal(vendor_id=v, days=30)],
    )
    results = StrategicLockinRenewalRiskRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].rule_code == "RENEWAL_STRATEGIC_LOCKIN"


def test_strategic_lockin_renewal_no_emit_when_far_expiry():
    v = uuid4()
    ctx = _ctx(
        risk_scores=[_risk_score(vendor_id=v, concentration_factor=70, renewal_factor=50)],
        renewals=[_renewal(vendor_id=v, days=120)],  # beyond 90-day threshold
    )
    results = StrategicLockinRenewalRiskRule().evaluate(ctx)
    assert results == []


def test_strategic_lockin_renewal_no_emit_when_low_concentration():
    v = uuid4()
    # concentration_factor < 60 → vendor not in high_risk_ids
    ctx = _ctx(
        risk_scores=[_risk_score(vendor_id=v, concentration_factor=30, renewal_factor=40)],
        renewals=[_renewal(vendor_id=v, days=15)],
    )
    results = StrategicLockinRenewalRiskRule().evaluate(ctx)
    assert results == []


def test_strategic_lockin_renewal_confidence_increases_as_days_decrease():
    v = uuid4()
    ctx_near = _ctx(
        risk_scores=[_risk_score(vendor_id=v, concentration_factor=65, renewal_factor=40)],
        renewals=[_renewal(vendor_id=v, days=1)],
    )
    ctx_far = _ctx(
        risk_scores=[_risk_score(vendor_id=v, concentration_factor=65, renewal_factor=40)],
        renewals=[_renewal(vendor_id=v, days=90)],
    )
    near_conf = StrategicLockinRenewalRiskRule().evaluate(ctx_near)[0].confidence
    far_conf = StrategicLockinRenewalRiskRule().evaluate(ctx_far)[0].confidence
    assert near_conf > far_conf


# ─── LowUsageHighEmbeddednessRule ───────────────────────────────────────────────

def test_low_usage_high_embed_emits():
    sub_id = uuid4()
    ctx = _ctx(
        utilisation=[_util(sub_id=sub_id, util_pct=20, cost=100000)],
        embeddedness=[_embed(sub_id=sub_id, embed_score=8, switch_diff=70)],
    )
    results = LowUsageHighEmbeddednessRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].rule_code == "USAGE_LOW_UTILISATION_HIGH_EMBED"


def test_low_usage_high_embed_no_emit_when_high_util():
    sub_id = uuid4()
    ctx = _ctx(
        utilisation=[_util(sub_id=sub_id, util_pct=60, cost=100000)],   # util >= 40
        embeddedness=[_embed(sub_id=sub_id, embed_score=10)],
    )
    results = LowUsageHighEmbeddednessRule().evaluate(ctx)
    assert results == []


def test_low_usage_high_embed_no_emit_when_low_embed():
    sub_id = uuid4()
    ctx = _ctx(
        utilisation=[_util(sub_id=sub_id, util_pct=10, cost=100000)],
        embeddedness=[_embed(sub_id=sub_id, embed_score=4)],   # embed < 7
    )
    results = LowUsageHighEmbeddednessRule().evaluate(ctx)
    assert results == []


def test_low_usage_high_embed_no_embed_record_no_emit():
    """Subscription has no embeddedness record → no emit."""
    sub_id = uuid4()
    ctx = _ctx(
        utilisation=[_util(sub_id=sub_id, util_pct=10, cost=100000)],
        embeddedness=[],
    )
    results = LowUsageHighEmbeddednessRule().evaluate(ctx)
    assert results == []


# ─── RulePrimitiveResult structure ───────────────────────────────────────────

def test_rule_result_fields():
    """Spot-check the frozen dataclass fields."""
    ctx = _ctx(overlaps=[_overlap(score=80)])
    results = HighOverlapSameSegmentRule().evaluate(ctx)
    r = results[0]
    assert isinstance(r.rule_code, str)
    assert r.severity in ("HIGH", "MEDIUM", "LOW")
    assert isinstance(r.confidence, Decimal)
    assert isinstance(r.vendor_ids, list)
    assert isinstance(r.subscription_ids, list)
    assert isinstance(r.metric_json, dict)
    assert isinstance(r.message, str)


# ─── RenewalClusterBottleneckRule (session 3a) ────────────────────────────────

def test_renewal_cluster_no_emit_below_threshold():
    """Fewer than 3 renewals in window → no emit."""
    ctx = _ctx(renewals=[
        _renewal(days=10),
        _renewal(days=20),
    ])
    assert RenewalClusterBottleneckRule().evaluate(ctx) == []


def test_renewal_cluster_no_emit_outside_window():
    """3 renewals but all outside 30-day window → no emit."""
    ctx = _ctx(renewals=[
        _renewal(days=31),
        _renewal(days=45),
        _renewal(days=60),
    ])
    assert RenewalClusterBottleneckRule().evaluate(ctx) == []


def test_renewal_cluster_emits_at_threshold():
    """Exactly 3 renewals within 30 days → emits."""
    ctx = _ctx(renewals=[
        _renewal(days=5, cost=40000),
        _renewal(days=10, cost=60000),
        _renewal(days=25, cost=50000),
    ])
    results = RenewalClusterBottleneckRule().evaluate(ctx)
    assert len(results) == 1
    r = results[0]
    assert r.rule_code == "RENEWAL_CLUSTER_BOTTLENECK"
    assert r.metric_json["renewal_count"] == 3
    assert r.confidence >= Decimal("30")


def test_renewal_cluster_high_confidence_many():
    """5 renewals in window → high confidence."""
    ctx = _ctx(renewals=[_renewal(days=i * 5) for i in range(1, 6)])
    results = RenewalClusterBottleneckRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].confidence >= Decimal("65")


# ─── SeatInflationRule (session 3a) ──────────────────────────────────────────

def test_seat_inflation_no_emit_no_seats():
    """Subscription with no seat data → no emit."""
    ctx = _ctx(utilisation=[_util(seats=None, active=None)])
    assert SeatInflationRule().evaluate(ctx) == []


def test_seat_inflation_no_emit_below_ratio():
    """1.5× inflation → below 2× threshold → no emit."""
    ctx = _ctx(utilisation=[_util(seats=15, active=10, util_pct=67)])
    assert SeatInflationRule().evaluate(ctx) == []


def test_seat_inflation_emits_at_2x():
    """Exactly 2× inflation → emits."""
    ctx = _ctx(utilisation=[_util(seats=20, active=10, util_pct=50)])
    results = SeatInflationRule().evaluate(ctx)
    assert len(results) == 1
    r = results[0]
    assert r.rule_code == "PRICING_SEAT_INFLATION"
    assert r.metric_json["unused_seats"] == 10
    assert r.confidence >= Decimal("30")


def test_seat_inflation_high_confidence_4x():
    """4× inflation → high confidence."""
    ctx = _ctx(utilisation=[_util(seats=40, active=10, util_pct=25)])
    results = SeatInflationRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].confidence >= Decimal("70")


def test_seat_inflation_no_emit_dormant():
    """0 active seats → handled by DormantSubscriptionRule, not emitted here."""
    ctx = _ctx(utilisation=[_util(seats=20, active=0, util_pct=0)])
    assert SeatInflationRule().evaluate(ctx) == []


# ─── EmbeddedHighRiskDoubleJeopardyRule (session 3a) ─────────────────────────

def test_double_jeopardy_no_emit_low_risk():
    """Highly embedded but LOW risk vendor → no emit."""
    vid = uuid4()
    ctx = _ctx(
        risk_scores=[_risk_score(vendor_id=vid, risk_level="LOW")],
        embeddedness=[_embed(vendor_id=vid, embed_score=9)],
    )
    assert EmbeddedHighRiskDoubleJeopardyRule().evaluate(ctx) == []


def test_double_jeopardy_no_emit_low_embed():
    """HIGH risk but low embed score → no emit."""
    vid = uuid4()
    ctx = _ctx(
        risk_scores=[_risk_score(vendor_id=vid, risk_level="HIGH")],
        embeddedness=[_embed(vendor_id=vid, embed_score=5)],
    )
    assert EmbeddedHighRiskDoubleJeopardyRule().evaluate(ctx) == []


def test_double_jeopardy_emits_high_risk_high_embed():
    """HIGH risk + embed_score >= 7 → emits."""
    vid = uuid4()
    ctx = _ctx(
        risk_scores=[_risk_score(vendor_id=vid, risk_level="HIGH", final_score=80)],
        embeddedness=[_embed(vendor_id=vid, embed_score=9, switch_diff=80)],
    )
    results = EmbeddedHighRiskDoubleJeopardyRule().evaluate(ctx)
    assert len(results) == 1
    r = results[0]
    assert r.rule_code == "EMBED_HIGH_RISK_DOUBLE_JEOPARDY"
    assert r.metric_json["risk_level"] == "HIGH"
    assert r.confidence >= Decimal("50")


def test_double_jeopardy_severity_high():
    """Max embed score + HIGH risk → HIGH severity."""
    vid = uuid4()
    ctx = _ctx(
        risk_scores=[_risk_score(vendor_id=vid, risk_level="HIGH", final_score=90)],
        embeddedness=[_embed(vendor_id=vid, embed_score=12)],
    )
    results = EmbeddedHighRiskDoubleJeopardyRule().evaluate(ctx)
    assert results[0].severity == "HIGH"


# ─── MajorityContractsUnownedRule (session 3a) ───────────────────────────────

def test_majority_unowned_no_emit_all_owned():
    """All contracts have owners → no emit."""
    ctx = _ctx(renewals=[
        _renewal(days=30, has_owner=True),
        _renewal(days=60, has_owner=True),
        _renewal(days=90, has_owner=True),
    ])
    assert MajorityContractsUnownedRule().evaluate(ctx) == []


def test_majority_unowned_no_emit_below_half():
    """Fewer than 50% unowned → no emit."""
    ctx = _ctx(renewals=[
        _renewal(days=30, has_owner=True),
        _renewal(days=60, has_owner=True),
        _renewal(days=90, has_owner=False),
    ])
    assert MajorityContractsUnownedRule().evaluate(ctx) == []


def test_majority_unowned_emits_when_majority_unowned():
    """3 of 4 contracts unowned → emits."""
    ctx = _ctx(renewals=[
        _renewal(days=30, has_owner=False),
        _renewal(days=60, has_owner=False),
        _renewal(days=90, has_owner=False),
        _renewal(days=120, has_owner=True),
    ])
    results = MajorityContractsUnownedRule().evaluate(ctx)
    assert len(results) == 1
    r = results[0]
    assert r.rule_code == "GOVERNANCE_MAJORITY_UNOWNED"
    assert r.metric_json["unowned_count"] == 3
    assert r.metric_json["total_in_horizon"] == 4
    assert r.confidence >= Decimal("30")


def test_majority_unowned_all_unowned_high_confidence():
    """All contracts unowned → maximum fraction → highest confidence band."""
    ctx = _ctx(renewals=[_renewal(days=d, has_owner=False) for d in [30, 60, 90, 120]])
    results = MajorityContractsUnownedRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].confidence >= Decimal("70")


# ─── CrossSegmentOverlapSprawlRule (session 3a) ───────────────────────────────

def test_cross_segment_no_emit_segment_match():
    """segment_match=True pairs are handled by other rules → no emit here."""
    ctx = _ctx(overlaps=[_overlap(score=80, segment_match=True)])
    assert CrossSegmentOverlapSprawlRule().evaluate(ctx) == []


def test_cross_segment_no_emit_low_overlap():
    """Cross-segment pair below threshold → no emit."""
    ctx = _ctx(overlaps=[_overlap(score=30, segment_match=False)])
    assert CrossSegmentOverlapSprawlRule().evaluate(ctx) == []


def test_cross_segment_emits_above_threshold():
    """Cross-segment overlap above 45% → emits."""
    ctx = _ctx(overlaps=[_overlap(score=60, segment_match=False, segment=None)])
    results = CrossSegmentOverlapSprawlRule().evaluate(ctx)
    assert len(results) == 1
    r = results[0]
    assert r.rule_code == "OVERLAP_CROSS_SEGMENT_SPRAWL"
    assert r.metric_json["cross_segment_pair_count"] == 1
    assert r.confidence >= Decimal("30")


def test_cross_segment_multiple_pairs_aggregate():
    """Multiple cross-segment pairs → aggregates vendor_ids."""
    ctx = _ctx(overlaps=[
        _overlap(score=50, segment_match=False, segment=None),
        _overlap(score=70, segment_match=False, segment=None),
    ])
    results = CrossSegmentOverlapSprawlRule().evaluate(ctx)
    assert len(results) == 1
    assert results[0].metric_json["cross_segment_pair_count"] == 2
    assert len(results[0].vendor_ids) <= 4  # 2 pairs × 2 vendors; may overlap


# ─── Rule count invariant ─────────────────────────────────────────────────────

def test_all_rules_count_is_25():
    """Registry must have exactly 25 rules (§19.1 3a done-when condition)."""
    assert len(_ALL_RULES) == 25


def test_all_rules_unique_codes():
    """Every rule in the registry has a unique code."""
    codes = [r.code for r in _ALL_RULES]
    assert len(codes) == len(set(codes))
