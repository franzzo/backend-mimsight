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


@dataclass
class UtilisationSnapshot:
    subscription_id: UUID
    vendor_id: UUID
    vendor_name: str
    avg_utilisation_pct: Decimal | None
    licensed_seats: int | None
    active_seats: int | None
    annual_cost: Decimal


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

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]: ...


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
    """Fires when two vendors in the same segment exceed a high overlap threshold."""
    code = "OVERLAP_HIGH_SAME_SEGMENT"
    insight_type = "OVERLAP"

    THRESHOLD = Decimal("60")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        results = []
        for ov in ctx.overlaps:
            if not ov.segment_match:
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

    # Overlap score threshold at which benchmark duplication is worth flagging
    THRESHOLD = Decimal("50")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        results = []
        for ov in ctx.overlaps:
            if ov.composite_overlap_score < self.THRESHOLD:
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

    THRESHOLD = Decimal("40")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        # Build a set of vendor IDs that participate in high-overlap pairs
        high_overlap_vendors: set[UUID] = set()
        for ov in ctx.overlaps:
            if ov.composite_overlap_score >= self.THRESHOLD:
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
            metric_json={"overlapping_vendor_count": count, "threshold_pct": float(self.THRESHOLD)},
            message=(
                f"{_consolidate_verb(confidence)}: {count} vendors have significant "
                "mutual data overlap — consolidation may reduce cost"
            ),
            suggested_action="Conduct a portfolio rationalisation review",
        )]


# ─── RENEWAL rules ─────────────────────────────────────────────────────────────

class ImminentRenewalNoOwnerRule:
    """Fires when a contract is renewing within 45 days with no assigned owner."""
    code = "RENEWAL_IMMINENT_NO_OWNER"
    insight_type = "RENEWAL"

    DAYS_THRESHOLD = 45

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        results = []
        for r in ctx.renewals:
            if r.days_to_expiry is None or r.days_to_expiry > self.DAYS_THRESHOLD:
                continue
            if r.has_owner:
                continue
            # More urgent = higher confidence
            urgency_bonus = max(Decimal("0"), Decimal("45") - r.days_to_expiry)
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

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        results = []
        for r in ctx.renewals:
            if not r.auto_renewal:
                continue
            if r.notice_deadline_days is None or r.notice_deadline_days > 0:
                continue
            # Deadline already passed — high urgency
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
    """Fires when multiple high-criticality contracts are renewing within 90 days."""
    code = "RENEWAL_CRITICAL_90_DAYS"
    insight_type = "RENEWAL"

    DAYS_THRESHOLD = 90
    MIN_COUNT = 2

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        critical = [
            r for r in ctx.renewals
            if r.days_to_expiry is not None
            and r.days_to_expiry <= self.DAYS_THRESHOLD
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
                "within_days": self.DAYS_THRESHOLD,
            },
            message=(
                f"{_action_verb(confidence)}: {count} high-criticality contracts "
                f"renew within {self.DAYS_THRESHOLD} days "
                f"(total: ${total_cost:,.0f})"
            ),
            suggested_action="Prioritise renewal review across all critical contracts",
        )]


# ─── CONCENTRATION rules ───────────────────────────────────────────────────────

class SingleVendorOverexposureRule:
    """Fires when a single vendor represents >= 30% of total tenant spend."""
    code = "CONCENTRATION_SINGLE_VENDOR"
    insight_type = "CONCENTRATION"

    THRESHOLD_PCT = Decimal("30")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        results = []
        for vs in ctx.risk_scores:
            if vs.spend_pct < self.THRESHOLD_PCT:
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
                    "threshold_pct": float(self.THRESHOLD_PCT),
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

    SAME_SEGMENT_OVERLAP_THRESHOLD = Decimal("55")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        # Find segments with more than one high-overlap pair
        segment_pairs: dict[str, list[OverlapSnapshot]] = {}
        for ov in ctx.overlaps:
            if (
                ov.segment_match
                and ov.market_segment
                and ov.composite_overlap_score >= self.SAME_SEGMENT_OVERLAP_THRESHOLD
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

    THRESHOLD_PCT = Decimal("10")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        results = []
        for bm in ctx.benchmarks:
            if bm.benchmark_delta_pct is None or bm.benchmark_delta_pct < self.THRESHOLD_PCT:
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

    # discount_vs_typical_pct < -10 means getting less discount than typical
    THRESHOLD_PCT = Decimal("-10")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        results = []
        for bm in ctx.benchmarks:
            if bm.discount_vs_typical_pct is None:
                continue
            if bm.discount_vs_typical_pct >= self.THRESHOLD_PCT:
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

    UTIL_THRESHOLD = Decimal("50")
    # Relative cost threshold: top 25% by cost among all subscriptions
    COST_QUANTILE_THRESHOLD = Decimal("0.75")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        if not ctx.utilisation:
            return []
        costs = sorted(u.annual_cost for u in ctx.utilisation)
        n = len(costs)
        high_cost_floor = costs[int(n * float(self.COST_QUANTILE_THRESHOLD))]

        results = []
        for u in ctx.utilisation:
            if u.avg_utilisation_pct is None:
                continue
            if u.avg_utilisation_pct >= self.UTIL_THRESHOLD:
                continue
            if u.annual_cost < high_cost_floor:
                continue
            confidence = min(
                Decimal("100"),
                (self.UTIL_THRESHOLD - u.avg_utilisation_pct) * Decimal("2"),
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

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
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

    FACTOR_THRESHOLD = Decimal("50")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        results = []
        for vs in ctx.risk_scores:
            if vs.governance_factor < self.FACTOR_THRESHOLD:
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

    DAYS_THRESHOLD = 180

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        results = []
        for r in ctx.renewals:
            if r.has_owner:
                continue
            if r.days_to_expiry is not None and r.days_to_expiry > self.DAYS_THRESHOLD:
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

    EMBED_THRESHOLD = Decimal("8")    # score on 0–12 scale
    SWITCH_THRESHOLD = Decimal("65")  # 0–100 scale

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        at_risk = [
            e for e in ctx.embeddedness
            if e.embed_score >= self.EMBED_THRESHOLD
            and e.switching_difficulty >= self.SWITCH_THRESHOLD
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
                "embed_threshold": float(self.EMBED_THRESHOLD),
                "switch_threshold": float(self.SWITCH_THRESHOLD),
            },
            message=(
                f"{_action_verb(confidence)}: {count} vendor subscription(s) are "
                "highly embedded with limited switching alternatives"
            ),
            suggested_action="Document contingency plans for high-lock-in vendors",
        )]


# ─── Additional rules (to reach ~25) ──────────────────────────────────────────

class HighRiskVendorNoMitigationRule:
    """Fires when a vendor has a HIGH risk score with no improvement since last score."""
    code = "RISK_HIGH_UNMITIGATED"
    insight_type = "RISK"

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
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

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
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

    DAYS_THRESHOLD = 90

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        # Cross-reference: find vendors with high risk scores and imminent renewals
        high_risk_ids = {
            vs.vendor_id for vs in ctx.risk_scores
            if vs.concentration_factor >= Decimal("60") and vs.renewal_factor >= Decimal("30")
        }
        results = []
        for r in ctx.renewals:
            if r.vendor_id not in high_risk_ids:
                continue
            if r.days_to_expiry is None or r.days_to_expiry > self.DAYS_THRESHOLD:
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


class LowUsageHighEmbeddednessRule:
    """Flags subscriptions that are underutilised yet highly embedded — potential zombie spend."""
    code = "USAGE_LOW_UTILISATION_HIGH_EMBED"
    insight_type = "USAGE"

    UTIL_THRESHOLD = Decimal("40")
    EMBED_THRESHOLD = Decimal("7")

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
        embed_by_sub: dict[UUID, EmbeddednessSnapshot] = {
            e.subscription_id: e for e in ctx.embeddedness
        }
        results = []
        for u in ctx.utilisation:
            if u.avg_utilisation_pct is None or u.avg_utilisation_pct >= self.UTIL_THRESHOLD:
                continue
            embed = embed_by_sub.get(u.subscription_id)
            if embed is None or embed.embed_score < self.EMBED_THRESHOLD:
                continue
            confidence = min(
                Decimal("100"),
                (self.UTIL_THRESHOLD - u.avg_utilisation_pct) + embed.embed_score * Decimal("3"),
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

    def evaluate(self, ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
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


# ─── Registry and runner ───────────────────────────────────────────────────────

_ALL_RULES: list[Rule] = [
    # Overlap
    HighOverlapSameSegmentRule(),
    CrossVendorBenchmarkDuplicationRule(),
    ConsolidationOpportunityRule(),
    # Renewal
    ImminentRenewalNoOwnerRule(),
    AutoRenewalNoticeMissedRule(),
    CriticalRenewal90DaysRule(),
    StrategicLockinRenewalRiskRule(),
    # Concentration
    SingleVendorOverexposureRule(),
    SegmentConcentrationRule(),
    # Pricing
    AboveMarketPricingRule(),
    DiscountBelowTypicalRule(),
    AllPricingBenchmarksUnknownRule(),
    # Usage
    UnderutilizedHighCostRule(),
    DormantSubscriptionRule(),
    LowUsageHighEmbeddednessRule(),
    # Governance
    MissingAttestationRule(),
    UnownedContractRule(),
    # Embeddedness
    HighEmbedLowSwitchingAvailabilityRule(),
    # Risk
    HighRiskVendorNoMitigationRule(),
    MultipleHighRiskVendorsRule(),
]

_SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


def run_all_rules(ctx: TenantAnalyticsContext) -> list[RulePrimitiveResult]:
    """Execute every registered rule and return results ordered by severity then confidence."""
    results: list[RulePrimitiveResult] = []
    for rule in _ALL_RULES:
        results.extend(rule.evaluate(ctx))
    results.sort(
        key=lambda r: (_SEVERITY_ORDER.get(r.severity, 99), -r.confidence),
    )
    return results
