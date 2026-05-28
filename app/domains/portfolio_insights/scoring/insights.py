"""Rule-based insight primitives and v1 playbook — pure functions, no DB access.

Scoring bands (§8.5):
  confidence >= 80 → HIGH   + "Consolidate" / "Act now"
  confidence 50–79 → MEDIUM + "Consider consolidating" / "Review"
  confidence 30–49 → LOW    + "Monitor"
  confidence  < 30 → rule does not emit

Cooldown: the cooldown window comes from tenant_scoring_configs.insight_cooldown_days
(resolved via weights.py::resolve_tenant_weights()).  It is NOT a module constant
(§16 Q3 resolution).  Callers are responsible for filtering duplicate active rows
before calling run_all_rules(); cooldown enforcement lives in the service/worker layer.

Rule thresholds: previously hardcoded class-level constants; now all sourced from
InsightRuleParams (tenant_scoring_configs.insight_rule_params) so Procurement Managers
can tune alert sensitivity per-tenant without a code deployment.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol
from uuid import UUID


# ─── Result type ──────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class RulePrimitiveResult:
    rule_code: str
    severity: str            # HIGH / MEDIUM / LOW
    confidence: Decimal      # 0–100
    vendor_ids: list[UUID]
    subscription_ids: list[UUID]
    metric_json: dict
    message: str
    suggested_action: str | None


# ─── Snapshot dataclasses (plain, no ORM) ─────────────────────────────────────

@dataclass
class VendorRiskScoreSnapshot:
    vendor_id: UUID
    vendor_name: str
    final_score: Decimal
    risk_level: str           # HIGH / MODERATE / LOW
    renewal_factor: Decimal
    concentration_factor: Decimal
    overlap_factor: Decimal
    pricing_factor: Decimal
    usage_factor: Decimal
    governance_factor: Decimal
    spend_pct: Decimal        # % of tenant total spend (0–100)
    switching_difficulty: Decimal = Decimal("0")      # 0–100 vendor-level spend-weighted avg
    switching_difficulty_max: Decimal = Decimal("0")  # 0–100 worst product (compliance gate)


@dataclass
class OverlapSnapshot:
    overlap_id: UUID
    vendor_a_id: UUID
    vendor_b_id: UUID
    vendor_a_name: str
    vendor_b_name: str
    composite_overlap_score: Decimal   # 0–100
    segment_match: bool
    market_segment: str | None


@dataclass
class RenewalSnapshot:
    subscription_id: UUID
    vendor_id: UUID
    vendor_name: str
    contract_id: UUID
    days_to_expiry: int | None
    has_owner: bool
    auto_renewal: bool
    notice_deadline_days: int | None
    criticality_value: Decimal
    annual_cost: Decimal
    pricing_model: str | None = None
    license_structure: str | None = None


@dataclass
class UtilisationSnapshot:
    subscription_id: UUID
    vendor_id: UUID
    vendor_name: str
    avg_utilisation_pct: Decimal | None
    licensed_seats: int | None
    active_seats: int | None
    annual_cost: Decimal
    pricing_model: str | None = None
    license_structure: str | None = None


@dataclass
class EmbeddednessSnapshot:
    subscription_id: UUID
    vendor_id: UUID
    vendor_name: str
    embed_score: Decimal       # 0–12
    embed_label: str           # HIGH / MEDIUM / LOW
    switching_difficulty: Decimal  # 0–100


@dataclass
class BenchmarkSnapshot:
    subscription_id: UUID
    vendor_id: UUID
    vendor_name: str
    product_id: UUID
    benchmark_delta_pct: Decimal | None
    discount_vs_typical_pct: Decimal | None
    pricing_model: str | None = None
    license_structure: str | None = None


# ─── Context ──────────────────────────────────────────────────────────────────

@dataclass
class TenantAnalyticsContext:
    """All data an insight rule might need, pre-loaded once per regeneration pass."""
    tenant_id: UUID
    risk_scores: list[VendorRiskScoreSnapshot] = field(default_factory=list)
    overlaps: list[OverlapSnapshot] = field(default_factory=list)
    renewals: list[RenewalSnapshot] = field(default_factory=list)
    utilisation: list[UtilisationSnapshot] = field(default_factory=list)
    embeddedness: list[EmbeddednessSnapshot] = field(default_factory=list)
    benchmarks: list[BenchmarkSnapshot] = field(default_factory=list)


# ─── Rule Protocol ────────────────────────────────────────────────────────────

class Rule(Protocol):
    code: str
    insight_type: str

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]: ...


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _severity(confidence: Decimal) -> str:
    if confidence >= 80:
        return "HIGH"
    if confidence >= 50:
        return "MEDIUM"
    return "LOW"


def _action_verb(confidence: Decimal) -> str:
    if confidence >= 80:
        return "Act now"
    if confidence >= 50:
        return "Review"
    return "Monitor"


def _consolidate_verb(confidence: Decimal) -> str:
    if confidence >= 80:
        return "Consolidate"
    if confidence >= 50:
        return "Consider consolidating"
    return "Monitor"


_MIN_CONFIDENCE = Decimal("30")


# ─── OVERLAP rules ─────────────────────────────────────────────────────────────

class HighOverlapSameSegmentRule:
    """Fires when two vendors in the same segment exceed the high-overlap threshold."""
    code = "OVERLAP_HIGH_SAME_SEGMENT"
    insight_type = "OVERLAP"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        threshold = params.overlap_high_same_segment_threshold
        results = []
        for ov in ctx.overlaps:
            if not ov.segment_match:
                continue
            if ov.composite_overlap_score < threshold:
                continue
            confidence = min(Decimal("100"), ov.composite_overlap_score)
            if confidence < _MIN_CONFIDENCE:
                continue
            verb = _consolidate_verb(confidence)
            segment = ov.market_segment or "same segment"
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[ov.vendor_a_id, ov.vendor_b_id],
                subscription_ids=[],
                metric_json={
                    "overlap_score": float(ov.composite_overlap_score),
                    "segment": segment,
                },
                message=(
                    f"{verb}: {ov.vendor_a_name} and {ov.vendor_b_name} have "
                    f"{ov.composite_overlap_score:.0f}% overlap in {segment}"
                ),
                suggested_action="Evaluate consolidation to reduce redundant spend",
            ))
        return results


class CrossVendorBenchmarkDuplicationRule:
    """Fires when two vendors both provide benchmark data for the same segment."""
    code = "OVERLAP_BENCHMARK_DUPLICATION"
    insight_type = "OVERLAP"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        threshold = params.overlap_benchmark_duplication_threshold
        results = []
        for ov in ctx.overlaps:
            if ov.composite_overlap_score < threshold:
                continue
            confidence = min(Decimal("100"), ov.composite_overlap_score * Decimal("0.85"))
            if confidence < _MIN_CONFIDENCE:
                continue
            verb = _consolidate_verb(confidence)
            segment = ov.market_segment or "overlapping segment"
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[ov.vendor_a_id, ov.vendor_b_id],
                subscription_ids=[],
                metric_json={
                    "overlap_score": float(ov.composite_overlap_score),
                    "segment": segment,
                },
                message=(
                    f"{verb}: {ov.vendor_a_name} and {ov.vendor_b_name} both cover "
                    f"{segment} with {ov.composite_overlap_score:.0f}% data overlap"
                ),
                suggested_action="Review whether both benchmark sources are required",
            ))
        return results


class ConsolidationOpportunityRule:
    """Fires when three or more vendors have mutual overlap above a threshold."""
    code = "OVERLAP_CONSOLIDATION_OPPORTUNITY"
    insight_type = "OVERLAP"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        threshold = params.overlap_consolidation_threshold
        high_overlap_vendors: set[UUID] = set()
        for ov in ctx.overlaps:
            if ov.composite_overlap_score >= threshold:
                high_overlap_vendors.add(ov.vendor_a_id)
                high_overlap_vendors.add(ov.vendor_b_id)

        if len(high_overlap_vendors) < 3:
            return []

        count = len(high_overlap_vendors)
        confidence = min(Decimal("100"), Decimal("40") + Decimal("10") * (count - 3))
        if confidence < _MIN_CONFIDENCE:
            return []

        return [RulePrimitiveResult(
            rule_code=self.code,
            severity=_severity(confidence),
            confidence=confidence,
            vendor_ids=list(high_overlap_vendors),
            subscription_ids=[],
            metric_json={"overlapping_vendor_count": count, "threshold_pct": float(threshold)},
            message=(
                f"{_consolidate_verb(confidence)}: {count} vendors have significant "
                "mutual data overlap — consolidation may reduce cost"
            ),
            suggested_action="Conduct a portfolio rationalisation review",
        )]


# ─── RENEWAL rules ─────────────────────────────────────────────────────────────

class ImminentRenewalNoOwnerRule:
    """Fires when a contract is renewing within the configured window with no assigned owner."""
    code = "RENEWAL_IMMINENT_NO_OWNER"
    insight_type = "RENEWAL"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        days_threshold = params.renewal_imminent_days
        results = []
        for r in ctx.renewals:
            if r.days_to_expiry is None or r.days_to_expiry > days_threshold:
                continue
            if r.has_owner:
                continue
            urgency_bonus = max(Decimal("0"), Decimal(days_threshold) - r.days_to_expiry)
            confidence = min(Decimal("100"), Decimal("55") + urgency_bonus)
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[r.vendor_id],
                subscription_ids=[r.subscription_id],
                metric_json={
                    "days_to_expiry": r.days_to_expiry,
                    "annual_cost": float(r.annual_cost),
                },
                message=(
                    f"{_action_verb(confidence)}: {r.vendor_name} renews in "
                    f"{r.days_to_expiry} days with no assigned owner"
                ),
                suggested_action="Assign a contract owner immediately to manage renewal",
            ))
        return results


class AutoRenewalNoticeMissedRule:
    """Fires when an auto-renewing contract has passed its notice/cancellation deadline."""
    code = "RENEWAL_AUTO_NOTICE_MISSED"
    insight_type = "RENEWAL"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        results = []
        for r in ctx.renewals:
            if not r.auto_renewal:
                continue
            if r.notice_deadline_days is None or r.notice_deadline_days > 0:
                continue
            days_overdue = abs(r.notice_deadline_days)
            confidence = min(Decimal("100"), Decimal("75") + Decimal(days_overdue))
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[r.vendor_id],
                subscription_ids=[r.subscription_id],
                metric_json={
                    "days_overdue": days_overdue,
                    "annual_cost": float(r.annual_cost),
                    "auto_renewal": True,
                },
                message=(
                    f"{_action_verb(confidence)}: {r.vendor_name} auto-renews but "
                    f"cancellation notice window closed {days_overdue} day(s) ago"
                ),
                suggested_action="Escalate to procurement — auto-renewal may lock in next term",
            ))
        return results


class CriticalRenewal90DaysRule:
    """Fires when multiple high-criticality contracts are renewing within the configured window."""
    code = "RENEWAL_CRITICAL_90_DAYS"
    insight_type = "RENEWAL"

    MIN_COUNT = 2

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        days_threshold = params.renewal_critical_days
        critical = [
            r for r in ctx.renewals
            if r.days_to_expiry is not None
            and r.days_to_expiry <= days_threshold
            and r.criticality_value >= Decimal("2")
        ]
        if len(critical) < self.MIN_COUNT:
            return []

        count = len(critical)
        total_cost = sum(r.annual_cost for r in critical)
        confidence = min(Decimal("100"), Decimal("50") + Decimal("10") * count)

        return [RulePrimitiveResult(
            rule_code=self.code,
            severity=_severity(confidence),
            confidence=confidence,
            vendor_ids=list({r.vendor_id for r in critical}),
            subscription_ids=[r.subscription_id for r in critical],
            metric_json={
                "renewal_count": count,
                "total_at_risk_cost": float(total_cost),
                "within_days": days_threshold,
            },
            message=(
                f"{_action_verb(confidence)}: {count} high-criticality contracts "
                f"renew within {days_threshold} days "
                f"(total: ${total_cost:,.0f})"
            ),
            suggested_action="Prioritise renewal review across all critical contracts",
        )]


# ─── CONCENTRATION rules ───────────────────────────────────────────────────────

class SingleVendorOverexposureRule:
    """Fires when a single vendor represents >= the configured % of total tenant spend."""
    code = "CONCENTRATION_SINGLE_VENDOR"
    insight_type = "CONCENTRATION"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        threshold = params.concentration_single_vendor_pct
        results = []
        for vs in ctx.risk_scores:
            if vs.spend_pct < threshold:
                continue
            confidence = min(Decimal("100"), Decimal("40") + vs.spend_pct)
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[vs.vendor_id],
                subscription_ids=[],
                metric_json={
                    "spend_pct": float(vs.spend_pct),
                    "threshold_pct": float(threshold),
                },
                message=(
                    f"{_action_verb(confidence)}: {vs.vendor_name} represents "
                    f"{vs.spend_pct:.1f}% of total portfolio spend"
                ),
                suggested_action="Assess dependency risk and explore diversification options",
            ))
        return results


class SegmentConcentrationRule:
    """Fires when multiple vendors in the same segment produce heavy overlap."""
    code = "CONCENTRATION_SEGMENT"
    insight_type = "CONCENTRATION"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        threshold = params.concentration_segment_threshold
        segment_pairs: dict[str, list[OverlapSnapshot]] = {}
        for ov in ctx.overlaps:
            if (
                ov.segment_match
                and ov.market_segment
                and ov.composite_overlap_score >= threshold
            ):
                segment_pairs.setdefault(ov.market_segment, []).append(ov)

        results = []
        for segment, pairs in segment_pairs.items():
            avg_overlap = sum(p.composite_overlap_score for p in pairs) / len(pairs)
            confidence = min(Decimal("100"), avg_overlap * Decimal("0.9"))
            if confidence < _MIN_CONFIDENCE:
                continue
            vendor_ids = list({vid for p in pairs for vid in (p.vendor_a_id, p.vendor_b_id)})
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=vendor_ids,
                subscription_ids=[],
                metric_json={
                    "segment": segment,
                    "pair_count": len(pairs),
                    "avg_overlap_pct": float(avg_overlap),
                },
                message=(
                    f"{_consolidate_verb(confidence)}: {len(vendor_ids)} vendors in "
                    f"{segment} have {avg_overlap:.0f}% average data overlap"
                ),
                suggested_action=f"Review {segment} vendor coverage for rationalisation",
            ))
        return results


# ─── PRICING rules ─────────────────────────────────────────────────────────────

class AboveMarketPricingRule:
    """Fires when a vendor is priced significantly above benchmark."""
    code = "PRICING_ABOVE_MARKET"
    insight_type = "PRICING"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        threshold = params.pricing_above_market_pct
        results = []
        for bm in ctx.benchmarks:
            if bm.benchmark_delta_pct is None or bm.benchmark_delta_pct < threshold:
                continue
            confidence = min(Decimal("100"), Decimal("40") + bm.benchmark_delta_pct * Decimal("2"))
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[bm.vendor_id],
                subscription_ids=[bm.subscription_id],
                metric_json={"benchmark_delta_pct": float(bm.benchmark_delta_pct)},
                message=(
                    f"{_action_verb(confidence)}: {bm.vendor_name} is priced "
                    f"{bm.benchmark_delta_pct:.1f}% above market benchmark"
                ),
                suggested_action="Initiate pricing renegotiation with benchmarking data",
            ))
        return results


class DiscountBelowTypicalRule:
    """Fires when a vendor discount is below the typical market discount."""
    code = "PRICING_DISCOUNT_BELOW_TYPICAL"
    insight_type = "PRICING"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        # pricing_discount_below_pct is stored as a positive number (e.g. 10)
        # meaning discount is more than 10% below typical → threshold = -10
        neg_threshold = Decimal("-1") * params.pricing_discount_below_pct
        results = []
        for bm in ctx.benchmarks:
            if bm.discount_vs_typical_pct is None:
                continue
            if bm.discount_vs_typical_pct >= neg_threshold:
                continue
            shortfall = abs(bm.discount_vs_typical_pct)
            confidence = min(Decimal("100"), Decimal("40") + shortfall * Decimal("2"))
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[bm.vendor_id],
                subscription_ids=[bm.subscription_id],
                metric_json={"discount_vs_typical_pct": float(bm.discount_vs_typical_pct)},
                message=(
                    f"{_action_verb(confidence)}: {bm.vendor_name} discount is "
                    f"{shortfall:.1f}% below typical market discount"
                ),
                suggested_action="Leverage benchmark data in next negotiation cycle",
            ))
        return results


# ─── USAGE rules ───────────────────────────────────────────────────────────────

class UnderutilizedHighCostRule:
    """Fires when a high-cost subscription has low utilisation."""
    code = "USAGE_UNDERUTILIZED_HIGH_COST"
    insight_type = "USAGE"

    COST_QUANTILE_THRESHOLD = Decimal("0.75")

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        util_threshold = params.usage_underutil_threshold
        if not ctx.utilisation:
            return []
        costs = sorted(u.annual_cost for u in ctx.utilisation)
        n = len(costs)
        high_cost_floor = costs[int(n * float(self.COST_QUANTILE_THRESHOLD))]

        results = []
        for u in ctx.utilisation:
            if u.avg_utilisation_pct is None:
                continue
            if u.avg_utilisation_pct >= util_threshold:
                continue
            if u.annual_cost < high_cost_floor:
                continue
            confidence = min(
                Decimal("100"),
                (util_threshold - u.avg_utilisation_pct) * Decimal("2"),
            )
            if confidence < _MIN_CONFIDENCE:
                continue
            seat_info = ""
            if u.licensed_seats and u.active_seats is not None:
                seat_info = f" ({u.active_seats}/{u.licensed_seats} seats active)"
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[u.vendor_id],
                subscription_ids=[u.subscription_id],
                metric_json={
                    "avg_utilisation_pct": float(u.avg_utilisation_pct),
                    "annual_cost": float(u.annual_cost),
                    "licensed_seats": u.licensed_seats,
                    "active_seats": u.active_seats,
                },
                message=(
                    f"{_action_verb(confidence)}: {u.vendor_name} is "
                    f"{u.avg_utilisation_pct:.0f}% utilised{seat_info} "
                    f"at ${u.annual_cost:,.0f}/yr"
                ),
                suggested_action="Review seat count and consider right-sizing or cancellation",
            ))
        return results


class DormantSubscriptionRule:
    """Fires when a subscription has no usage data or 0% utilisation."""
    code = "USAGE_DORMANT_SUBSCRIPTION"
    insight_type = "USAGE"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        results = []
        for u in ctx.utilisation:
            is_dormant = u.avg_utilisation_pct is None or u.avg_utilisation_pct == 0
            if not is_dormant:
                continue
            confidence = Decimal("70") if u.avg_utilisation_pct == 0 else Decimal("45")
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[u.vendor_id],
                subscription_ids=[u.subscription_id],
                metric_json={
                    "avg_utilisation_pct": float(u.avg_utilisation_pct) if u.avg_utilisation_pct is not None else None,
                    "annual_cost": float(u.annual_cost),
                },
                message=(
                    f"{_action_verb(confidence)}: {u.vendor_name} subscription "
                    f"appears dormant — ${u.annual_cost:,.0f}/yr with no active usage"
                ),
                suggested_action="Confirm with stakeholders before next renewal; consider cancellation",
            ))
        return results


# ─── GOVERNANCE rules ──────────────────────────────────────────────────────────

class MissingAttestationRule:
    """Fires when vendor risk scores contain high governance factor scores."""
    code = "GOVERNANCE_MISSING_ATTESTATION"
    insight_type = "GOVERNANCE"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        threshold = params.governance_attestation_threshold
        results = []
        for vs in ctx.risk_scores:
            if vs.governance_factor < threshold:
                continue
            confidence = min(Decimal("100"), vs.governance_factor)
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[vs.vendor_id],
                subscription_ids=[],
                metric_json={"governance_factor": float(vs.governance_factor)},
                message=(
                    f"{_action_verb(confidence)}: {vs.vendor_name} has outstanding "
                    "compliance attestations that require action"
                ),
                suggested_action="Complete vendor attestation review and update records",
            ))
        return results


class UnownedContractRule:
    """Fires when a contract approaching renewal has no assigned owner."""
    code = "GOVERNANCE_UNOWNED_CONTRACT"
    insight_type = "GOVERNANCE"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        days_threshold = params.governance_unowned_days
        results = []
        for r in ctx.renewals:
            if r.has_owner:
                continue
            if r.days_to_expiry is not None and r.days_to_expiry > days_threshold:
                continue
            confidence = Decimal("55")
            if r.days_to_expiry is not None and r.days_to_expiry <= 90:
                confidence = Decimal("75")
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[r.vendor_id],
                subscription_ids=[r.subscription_id],
                metric_json={
                    "days_to_expiry": r.days_to_expiry,
                    "annual_cost": float(r.annual_cost),
                },
                message=(
                    f"{_action_verb(confidence)}: {r.vendor_name} contract has no "
                    "assigned owner — renewal risk is unmanaged"
                ),
                suggested_action="Assign a contract owner in vendor management portal",
            ))
        return results


# ─── EMBEDDEDNESS rules ────────────────────────────────────────────────────────

class HighEmbedLowSwitchingAvailabilityRule:
    """Fires when multiple highly-embedded vendors also have high switching difficulty."""
    code = "EMBED_HIGH_LOCK_IN"
    insight_type = "EMBEDDEDNESS"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        embed_threshold = params.embed_lock_in_score
        switch_threshold = params.embed_lock_in_switch_difficulty
        at_risk = [
            e for e in ctx.embeddedness
            if e.embed_score >= embed_threshold
            and e.switching_difficulty >= switch_threshold
        ]
        if not at_risk:
            return []

        count = len(at_risk)
        confidence = min(Decimal("100"), Decimal("50") + Decimal("10") * count)
        if confidence < _MIN_CONFIDENCE:
            return []

        vendor_ids = list({e.vendor_id for e in at_risk})
        sub_ids = [e.subscription_id for e in at_risk]
        return [RulePrimitiveResult(
            rule_code=self.code,
            severity=_severity(confidence),
            confidence=confidence,
            vendor_ids=vendor_ids,
            subscription_ids=sub_ids,
            metric_json={
                "at_risk_count": count,
                "embed_threshold": float(embed_threshold),
                "switch_threshold": float(switch_threshold),
            },
            message=(
                f"{_action_verb(confidence)}: {count} vendor subscription(s) are "
                "highly embedded with limited switching alternatives"
            ),
            suggested_action="Document contingency plans for high-lock-in vendors",
        )]


# ─── Additional rules ──────────────────────────────────────────────────────────

class HighRiskVendorNoMitigationRule:
    """Fires when a vendor has a HIGH risk score."""
    code = "RISK_HIGH_UNMITIGATED"
    insight_type = "RISK"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        results = []
        for vs in ctx.risk_scores:
            if vs.risk_level != "HIGH":
                continue
            confidence = min(Decimal("100"), vs.final_score)
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity="HIGH",
                confidence=confidence,
                vendor_ids=[vs.vendor_id],
                subscription_ids=[],
                metric_json={
                    "final_score": float(vs.final_score),
                    "risk_level": vs.risk_level,
                },
                message=(
                    f"{_action_verb(confidence)}: {vs.vendor_name} has a HIGH risk score "
                    f"of {vs.final_score:.1f} — all risk factors require attention"
                ),
                suggested_action="Initiate vendor risk review meeting with stakeholders",
            ))
        return results


class MultipleHighRiskVendorsRule:
    """Fires when more than two vendors simultaneously hold HIGH risk status."""
    code = "RISK_PORTFOLIO_HIGH_CONCENTRATION"
    insight_type = "RISK"

    MIN_HIGH_VENDORS = 2

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        high_risk = [vs for vs in ctx.risk_scores if vs.risk_level == "HIGH"]
        if len(high_risk) <= self.MIN_HIGH_VENDORS:
            return []

        count = len(high_risk)
        confidence = min(Decimal("100"), Decimal("50") + Decimal("10") * (count - self.MIN_HIGH_VENDORS))
        if confidence < _MIN_CONFIDENCE:
            return []

        return [RulePrimitiveResult(
            rule_code=self.code,
            severity=_severity(confidence),
            confidence=confidence,
            vendor_ids=[vs.vendor_id for vs in high_risk],
            subscription_ids=[],
            metric_json={"high_risk_vendor_count": count},
            message=(
                f"{_action_verb(confidence)}: {count} vendors are simultaneously "
                "in HIGH risk status — portfolio-wide risk is elevated"
            ),
            suggested_action="Prioritise a portfolio risk reduction programme",
        )]


class StrategicLockinRenewalRiskRule:
    """Fires when a STRATEGIC_LOCKIN vendor has an imminent renewal."""
    code = "RENEWAL_STRATEGIC_LOCKIN"
    insight_type = "RENEWAL"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        days_threshold = params.renewal_strategic_lockin_days
        high_risk_ids = {
            vs.vendor_id for vs in ctx.risk_scores
            if vs.concentration_factor >= Decimal("60") and vs.renewal_factor >= Decimal("30")
        }
        results = []
        for r in ctx.renewals:
            if r.vendor_id not in high_risk_ids:
                continue
            if r.days_to_expiry is None or r.days_to_expiry > days_threshold:
                continue
            confidence = min(
                Decimal("100"),
                Decimal("60") + Decimal("30") - Decimal(r.days_to_expiry) / Decimal("3"),
            )
            confidence = max(_MIN_CONFIDENCE, confidence)
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[r.vendor_id],
                subscription_ids=[r.subscription_id],
                metric_json={
                    "days_to_expiry": r.days_to_expiry,
                    "annual_cost": float(r.annual_cost),
                },
                message=(
                    f"{_action_verb(confidence)}: Strategic/high-concentration vendor "
                    f"{r.vendor_name} renews in {r.days_to_expiry} days — leverage is limited"
                ),
                suggested_action="Engage legal and procurement now to assess negotiation position",
            ))
        return results


class NoEasyExitRenewalRule:
    """Fires when a vendor with high switching difficulty is auto-renewing imminently.

    The combination of auto-renewal + high switching difficulty + imminent deadline
    is the 'no-easy-exit trap': the contract locks in automatically and exit after
    renewal is structurally expensive. Procurement must act before notice deadline.
    """
    code = "RENEWAL_NO_EASY_EXIT"
    insight_type = "RENEWAL"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        notice_threshold = params.renewal_no_exit_notice_days
        sd_threshold = Decimal(str(params.renewal_no_exit_switch_difficulty))

        sw_map = {vs.vendor_id: vs.switching_difficulty_max for vs in ctx.risk_scores}

        results = []
        for r in ctx.renewals:
            if not r.auto_renewal:
                continue
            sw = sw_map.get(r.vendor_id, Decimal("0"))
            if sw < sd_threshold:
                continue
            days_ref = r.notice_deadline_days if r.notice_deadline_days is not None else r.days_to_expiry
            if days_ref is None or days_ref > notice_threshold:
                continue

            confidence = min(Decimal("100"), Decimal("50") + sw / Decimal("2"))
            if confidence < _MIN_CONFIDENCE:
                continue

            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[r.vendor_id],
                subscription_ids=[r.subscription_id],
                metric_json={
                    "switching_difficulty": float(sw),
                    "days_to_expiry": r.days_to_expiry,
                    "notice_deadline_days": r.notice_deadline_days,
                    "annual_cost": float(r.annual_cost),
                },
                message=(
                    f"Auto-renewal trap: {r.vendor_name} auto-renews in "
                    f"{days_ref} days — switching difficulty {sw:.0f}/100 means exit "
                    f"is structurally expensive after renewal."
                ),
                suggested_action=(
                    "Act before notice deadline: renegotiate terms, cap escalation, "
                    "or initiate exit planning. Do NOT let this renew on standard terms."
                ),
            ))
        return results


class LowUsageHighEmbeddednessRule:
    """Flags subscriptions that are underutilised yet highly embedded — potential zombie spend."""
    code = "USAGE_LOW_UTILISATION_HIGH_EMBED"
    insight_type = "USAGE"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        util_threshold = params.usage_low_embed_util_threshold
        embed_threshold = params.usage_low_embed_score_threshold
        embed_by_sub: dict[UUID, EmbeddednessSnapshot] = {
            e.subscription_id: e for e in ctx.embeddedness
        }
        results = []
        for u in ctx.utilisation:
            if u.avg_utilisation_pct is None or u.avg_utilisation_pct >= util_threshold:
                continue
            embed = embed_by_sub.get(u.subscription_id)
            if embed is None or embed.embed_score < embed_threshold:
                continue
            confidence = min(
                Decimal("100"),
                (util_threshold - u.avg_utilisation_pct) + embed.embed_score * Decimal("3"),
            )
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[u.vendor_id],
                subscription_ids=[u.subscription_id],
                metric_json={
                    "avg_utilisation_pct": float(u.avg_utilisation_pct),
                    "embed_score": float(embed.embed_score),
                    "annual_cost": float(u.annual_cost),
                },
                message=(
                    f"{_action_verb(confidence)}: {u.vendor_name} is {u.avg_utilisation_pct:.0f}% "
                    "utilised but highly embedded — review actual dependency before action"
                ),
                suggested_action="Audit actual usage patterns before considering cancellation",
            ))
        return results


class AllPricingBenchmarksUnknownRule:
    """Fires when no benchmark data is available across the portfolio — blind spot alert."""
    code = "PRICING_NO_BENCHMARK_DATA"
    insight_type = "PRICING"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        if not ctx.benchmarks:
            return []
        if all(bm.benchmark_delta_pct is None for bm in ctx.benchmarks):
            vendor_ids = list({bm.vendor_id for bm in ctx.benchmarks})
            return [RulePrimitiveResult(
                rule_code=self.code,
                severity="LOW",
                confidence=Decimal("40"),
                vendor_ids=vendor_ids,
                subscription_ids=[],
                metric_json={"uncovered_vendor_count": len(vendor_ids)},
                message=(
                    "Monitor: No benchmark pricing data available for portfolio vendors — "
                    "unable to assess market pricing fairness"
                ),
                suggested_action="Request benchmark data from procurement team or data provider",
            )]
        return []


# ─── Rules 21–25 ──────────────────────────────────────────────────────────────

class RenewalClusterBottleneckRule:
    """Fires when 3+ renewals fall within the same window — bandwidth risk."""
    code = "RENEWAL_CLUSTER_BOTTLENECK"
    insight_type = "RENEWAL"

    MIN_COUNT = 3

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        window_days = params.renewal_cluster_window_days
        upcoming = [
            r for r in ctx.renewals
            if r.days_to_expiry is not None and 0 <= r.days_to_expiry <= window_days
        ]
        if len(upcoming) < self.MIN_COUNT:
            return []

        count = len(upcoming)
        total_cost = sum(r.annual_cost for r in upcoming)
        confidence = min(Decimal("100"), Decimal("45") + Decimal("10") * (count - self.MIN_COUNT + 1))
        if confidence < _MIN_CONFIDENCE:
            return []

        return [RulePrimitiveResult(
            rule_code=self.code,
            severity=_severity(confidence),
            confidence=confidence,
            vendor_ids=list({r.vendor_id for r in upcoming}),
            subscription_ids=[r.subscription_id for r in upcoming],
            metric_json={
                "renewal_count": count,
                "window_days": window_days,
                "total_at_risk_cost": float(total_cost),
            },
            message=(
                f"{_action_verb(confidence)}: {count} contracts renew within "
                f"{window_days} days — procurement bandwidth may be insufficient"
            ),
            suggested_action="Stagger renewal timelines or assign dedicated resource for this cluster",
        )]


class SeatInflationRule:
    """Fires when licensed seats exceed the configured multiple of active seats."""
    code = "PRICING_SEAT_INFLATION"
    insight_type = "PRICING"

    MIN_SEAT_DIFF = 5

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        inflation_ratio = params.seat_inflation_ratio
        results = []
        for u in ctx.utilisation:
            if u.licensed_seats is None or u.active_seats is None:
                continue
            if u.licensed_seats < self.MIN_SEAT_DIFF:
                continue
            if u.active_seats == 0:
                continue
            ratio = Decimal(u.licensed_seats) / Decimal(u.active_seats)
            if ratio < inflation_ratio:
                continue
            unused = u.licensed_seats - u.active_seats
            confidence = min(Decimal("100"), Decimal("30") + (ratio - 1) * Decimal("20"))
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[u.vendor_id],
                subscription_ids=[u.subscription_id],
                metric_json={
                    "licensed_seats": u.licensed_seats,
                    "active_seats": u.active_seats,
                    "unused_seats": unused,
                    "inflation_ratio": float(ratio.quantize(Decimal("0.1"))),
                    "annual_cost": float(u.annual_cost),
                },
                message=(
                    f"{_action_verb(confidence)}: {u.vendor_name} has {u.licensed_seats} "
                    f"licensed seats but only {u.active_seats} active "
                    f"({unused} unused, {ratio:.1f}× inflation)"
                ),
                suggested_action="Right-size seat count at next renewal to recover unused capacity cost",
            ))
        return results


class EmbeddedHighRiskDoubleJeopardyRule:
    """Fires when a vendor is both highly embedded AND HIGH risk — compound exposure."""
    code = "EMBED_HIGH_RISK_DOUBLE_JEOPARDY"
    insight_type = "EMBEDDEDNESS"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        embed_threshold = params.embed_double_jeopardy_score
        high_risk_ids = {vs.vendor_id for vs in ctx.risk_scores if vs.risk_level == "HIGH"}
        high_embed_by_vendor: dict[UUID, list[EmbeddednessSnapshot]] = {}
        for e in ctx.embeddedness:
            if e.embed_score >= embed_threshold and e.vendor_id in high_risk_ids:
                high_embed_by_vendor.setdefault(e.vendor_id, []).append(e)

        results = []
        for vendor_id, entries in high_embed_by_vendor.items():
            max_score = max(e.embed_score for e in entries)
            confidence = min(Decimal("100"), Decimal("50") + max_score * Decimal("4"))
            if confidence < _MIN_CONFIDENCE:
                continue
            name = entries[0].vendor_name
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[vendor_id],
                subscription_ids=[e.subscription_id for e in entries],
                metric_json={
                    "embed_score": float(max_score),
                    "embed_threshold": float(embed_threshold),
                    "risk_level": "HIGH",
                },
                message=(
                    f"{_action_verb(confidence)}: {name} is both HIGH risk and highly "
                    f"embedded (score {max_score:.1f}) — switching and remediation are both difficult"
                ),
                suggested_action="Develop vendor contingency plan; prioritise risk reduction for this vendor",
            ))
        return results


class MajorityContractsUnownedRule:
    """Fires when more than half of upcoming contracts have no assigned owner."""
    code = "GOVERNANCE_MAJORITY_UNOWNED"
    insight_type = "GOVERNANCE"

    THRESHOLD_FRACTION = Decimal("0.5")

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        horizon_days = params.governance_majority_horizon_days
        in_horizon = [
            r for r in ctx.renewals
            if r.days_to_expiry is None or r.days_to_expiry <= horizon_days
        ]
        if not in_horizon:
            return []

        unowned = [r for r in in_horizon if not r.has_owner]
        fraction = Decimal(len(unowned)) / Decimal(len(in_horizon))
        if fraction <= self.THRESHOLD_FRACTION:
            return []

        confidence = min(Decimal("100"), Decimal("40") + fraction * Decimal("60"))
        if confidence < _MIN_CONFIDENCE:
            return []

        return [RulePrimitiveResult(
            rule_code=self.code,
            severity=_severity(confidence),
            confidence=confidence,
            vendor_ids=list({r.vendor_id for r in unowned}),
            subscription_ids=[r.subscription_id for r in unowned],
            metric_json={
                "unowned_count": len(unowned),
                "total_in_horizon": len(in_horizon),
                "unowned_fraction_pct": float((fraction * 100).quantize(Decimal("0.1"))),
            },
            message=(
                f"{_action_verb(confidence)}: {len(unowned)} of {len(in_horizon)} contracts "
                f"({fraction * 100:.0f}%) have no assigned owner — systemic governance gap"
            ),
            suggested_action="Assign contract owners in bulk via vendor management portal",
        )]


class CrossSegmentOverlapSprawlRule:
    """Fires when vendors have significant overlap despite being in different segments."""
    code = "OVERLAP_CROSS_SEGMENT_SPRAWL"
    insight_type = "OVERLAP"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        threshold = params.overlap_cross_segment_threshold
        cross_segment_pairs = [
            ov for ov in ctx.overlaps
            if not ov.segment_match and ov.composite_overlap_score >= threshold
        ]
        if not cross_segment_pairs:
            return []

        count = len(cross_segment_pairs)
        avg_overlap = sum(p.composite_overlap_score for p in cross_segment_pairs) / count
        confidence = min(Decimal("100"), Decimal("35") + avg_overlap * Decimal("0.5"))
        if confidence < _MIN_CONFIDENCE:
            return []

        vendor_ids = list({vid for p in cross_segment_pairs for vid in (p.vendor_a_id, p.vendor_b_id)})
        return [RulePrimitiveResult(
            rule_code=self.code,
            severity=_severity(confidence),
            confidence=confidence,
            vendor_ids=vendor_ids,
            subscription_ids=[],
            metric_json={
                "cross_segment_pair_count": count,
                "avg_overlap_pct": float(avg_overlap.quantize(Decimal("0.1"))),
                "threshold_pct": float(threshold),
            },
            message=(
                f"{_consolidate_verb(confidence)}: {count} cross-segment vendor pair(s) have "
                f"{avg_overlap:.0f}% average overlap — portfolio may have expanded beyond focus areas"
            ),
            suggested_action="Review cross-segment vendor coverage for rationalisation opportunities",
        )]


# ─── LICENSE_RISK and PRICING_MODEL rules (Fix 2) ─────────────────────────────

class LicenseRiskRedistributionAutoRenewRule:
    """Fires when a redistribution/machine-readable license is on auto-renewal within notice window.

    These license types create downstream API/system dependencies; auto-renewal without
    legal review locks in redistribution rights and downstream usage commitments.
    """
    code = "LICENSE_RISK_REDISTRIBUTION_AUTO_RENEW"
    insight_type = "LICENSE_RISK"

    _RISK_LICENSE_TYPES = frozenset({"REDISTRIBUTION_LICENSE", "MACHINE_READABLE_LICENSE"})

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        results = []
        for r in ctx.renewals:
            if r.license_structure not in self._RISK_LICENSE_TYPES:
                continue
            if not r.auto_renewal:
                continue
            if r.notice_deadline_days is None:
                continue
            if r.notice_deadline_days > params.license_risk_notice_days:
                continue
            if r.notice_deadline_days <= 0:
                confidence = min(
                    Decimal("100"),
                    Decimal("65") + Decimal(str(abs(r.notice_deadline_days))),
                )
            else:
                confidence = Decimal("55")
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[r.vendor_id],
                subscription_ids=[r.subscription_id],
                metric_json={
                    "license_structure": r.license_structure,
                    "notice_deadline_days": r.notice_deadline_days,
                    "annual_cost": float(r.annual_cost),
                },
                message=(
                    f"{_action_verb(confidence)}: {r.vendor_name} has a "
                    f"{r.license_structure} subscription on auto-renewal — "
                    f"downstream usage obligations will lock in without legal review "
                    f"(notice window: {r.notice_deadline_days} days)"
                ),
                suggested_action=(
                    "Engage legal before the notice deadline to review redistribution/"
                    "machine-readable terms before auto-renewal commits downstream usage"
                ),
            ))
        return results


class PricingModelTieredSeatOvercommitRule:
    """Fires when a TIERED+NAMED_USER or TIERED+CONCURRENT_USER sub is underutilised.

    Tiered pricing means the cost per unused capacity unit is higher than flat pricing —
    the organisation has committed to a tier it doesn't consume.
    """
    code = "PRICING_MODEL_TIERED_SEAT_OVERCOMMIT"
    insight_type = "USAGE"

    _SEAT_LICENSE_TYPES = frozenset({"NAMED_USER", "CONCURRENT_USER"})

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        threshold = params.tiered_overcommit_util_threshold
        results = []
        for u in ctx.utilisation:
            if u.pricing_model != "TIERED":
                continue
            if u.license_structure not in self._SEAT_LICENSE_TYPES:
                continue
            if u.avg_utilisation_pct is None:
                continue
            if u.avg_utilisation_pct >= threshold:
                continue
            confidence = min(
                Decimal("100"),
                (threshold - u.avg_utilisation_pct) * Decimal("2"),
            )
            if confidence < _MIN_CONFIDENCE:
                continue
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[u.vendor_id],
                subscription_ids=[u.subscription_id],
                metric_json={
                    "pricing_model": u.pricing_model,
                    "license_structure": u.license_structure,
                    "avg_utilisation_pct": float(u.avg_utilisation_pct),
                    "annual_cost": float(u.annual_cost),
                },
                message=(
                    f"{_action_verb(confidence)}: {u.vendor_name} is "
                    f"{u.avg_utilisation_pct:.0f}% utilised on a TIERED pricing model "
                    f"({u.license_structure}) — unused tier capacity costs more per unit "
                    f"than flat pricing"
                ),
                suggested_action=(
                    "Review tier commitment and right-size at next renewal to recover "
                    "unused tier cost"
                ),
            ))
        return results


class LicenseRiskBenchmarkNoPricingDataRule:
    """Fires when a BENCHMARK_LICENSING product has no benchmark aggregate data.

    Benchmark-licensed products are priced by an accreditation body (e.g. IOSCO-accredited PRA).
    Without benchmark aggregate data the pricing factor defaults to neutral 50 —
    no negotiation leverage can be assessed.
    """
    code = "LICENSE_RISK_BENCHMARK_NO_PRICING_DATA"
    insight_type = "LICENSE_RISK"

    def evaluate(
        self,
        ctx: TenantAnalyticsContext,
        params: "InsightRuleParams",
    ) -> list[RulePrimitiveResult]:
        results = []
        for bm in ctx.benchmarks:
            if bm.pricing_model != "BENCHMARK_LICENSING":
                continue
            if bm.benchmark_delta_pct is not None:
                continue
            confidence = Decimal("40")
            results.append(RulePrimitiveResult(
                rule_code=self.code,
                severity=_severity(confidence),
                confidence=confidence,
                vendor_ids=[bm.vendor_id],
                subscription_ids=[bm.subscription_id],
                metric_json={
                    "pricing_model": bm.pricing_model,
                },
                message=(
                    f"Monitor: {bm.vendor_name} uses BENCHMARK_LICENSING "
                    f"(accreditation-body-set pricing) but no benchmark aggregate data "
                    f"exists — pricing factor defaults to neutral 50, "
                    f"no negotiation leverage can be assessed"
                ),
                suggested_action=(
                    "Request benchmark aggregate data from procurement team or data "
                    "provider to enable pricing assessment"
                ),
            ))
        return results


# ─── Registry and runner ───────────────────────────────────────────────────────

_ALL_RULES: list[Rule] = [
    HighOverlapSameSegmentRule(),
    CrossVendorBenchmarkDuplicationRule(),
    ConsolidationOpportunityRule(),
    ImminentRenewalNoOwnerRule(),
    AutoRenewalNoticeMissedRule(),
    CriticalRenewal90DaysRule(),
    StrategicLockinRenewalRiskRule(),
    NoEasyExitRenewalRule(),
    SingleVendorOverexposureRule(),
    SegmentConcentrationRule(),
    AboveMarketPricingRule(),
    DiscountBelowTypicalRule(),
    AllPricingBenchmarksUnknownRule(),
    UnderutilizedHighCostRule(),
    DormantSubscriptionRule(),
    LowUsageHighEmbeddednessRule(),
    MissingAttestationRule(),
    UnownedContractRule(),
    HighEmbedLowSwitchingAvailabilityRule(),
    HighRiskVendorNoMitigationRule(),
    MultipleHighRiskVendorsRule(),
    EmbeddedHighRiskDoubleJeopardyRule(),
    RenewalClusterBottleneckRule(),
    SeatInflationRule(),
    MajorityContractsUnownedRule(),
    CrossSegmentOverlapSprawlRule(),
    LicenseRiskRedistributionAutoRenewRule(),
    PricingModelTieredSeatOvercommitRule(),
    LicenseRiskBenchmarkNoPricingDataRule(),
]

_SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


def run_all_rules(
    ctx: TenantAnalyticsContext,
    params: "InsightRuleParams | None" = None,
) -> list[RulePrimitiveResult]:
    """Execute every registered rule and return results ordered by severity then confidence.

    params defaults to InsightRuleParams() (all canonical defaults) when not supplied.
    Callers should pass tenant-resolved params from tenant_scoring_configs.insight_rule_params.
    """
    from app.domains.portfolio_insights.schemas import InsightRuleParams as _IRP
    resolved_params = params if params is not None else _IRP()

    results: list[RulePrimitiveResult] = []
    for rule in _ALL_RULES:
        results.extend(rule.evaluate(ctx, resolved_params))
    results.sort(
        key=lambda r: (_SEVERITY_ORDER.get(r.severity, 99), -r.confidence),
    )
    return results
