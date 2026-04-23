"""6-factor vendor risk scorer — pure functions, no DB access.

Factor scores are each 0–100.  The final score is a weighted sum of the six factors,
clamped to [0, 100].  Risk level bands are caller-injected (threshold_high / threshold_moderate)
so tenant-configured values are respected.

Factor design rationale (all thresholds tunable via tenant weights):
  renewal      — urgency of expiry + missing owner + missed auto-renewal notice
  concentration — vendor spend as % of tenant total
  overlap       — composite overlap score + same-segment match penalty
  pricing       — above-benchmark delta; discounted below typical lowers risk
  usage         — low utilisation signals waste; unknown → moderate uncertainty score
  governance    — count of missing attestations
"""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class RiskInputs:
    # Renewal
    days_to_expiry: int | None
    has_owner: bool
    auto_renewal: bool
    notice_deadline_days: int | None
    # Concentration
    vendor_spend: Decimal
    tenant_total_spend: Decimal
    # Overlap
    composite_overlap_score: Decimal    # from overlap_analyses, 0–100
    overlap_segment_match: bool         # same-segment overlap present?
    # Pricing
    benchmark_delta_pct: Decimal | None  # positive = above benchmark
    discount_vs_typical_pct: Decimal | None
    # Usage
    avg_utilisation_pct: Decimal | None
    # Governance
    missing_attestations_count: int


@dataclass(frozen=True)
class RiskWeights:
    w_renewal: Decimal
    w_concentration: Decimal
    w_overlap: Decimal
    w_pricing: Decimal
    w_usage: Decimal
    w_governance: Decimal


@dataclass(frozen=True)
class RiskResult:
    final_score: Decimal
    risk_level: str           # HIGH / MODERATE / LOW
    renewal_factor: Decimal
    concentration_factor: Decimal
    overlap_factor: Decimal
    pricing_factor: Decimal
    usage_factor: Decimal
    governance_factor: Decimal
    rationale: dict


# ─── Individual factor functions ───────────────────────────────────────────────

def _renewal_factor(inputs: RiskInputs) -> tuple[Decimal, dict]:
    """Score 0–100 representing renewal urgency.

    Contributions:
    - days_to_expiry:  <=14→80, <=30→60, <=60→40, <=90→20, >90→5, None→0
    - no owner:        +20
    - missed notice:   auto_renewal True AND notice_deadline_days<=0 → +15
    """
    score = Decimal("0")
    detail: dict = {}

    if inputs.days_to_expiry is not None:
        d = inputs.days_to_expiry
        if d <= 14:
            expiry_pts = Decimal("80")
        elif d <= 30:
            expiry_pts = Decimal("60")
        elif d <= 60:
            expiry_pts = Decimal("40")
        elif d <= 90:
            expiry_pts = Decimal("20")
        else:
            expiry_pts = Decimal("5")
        detail["days_to_expiry"] = d
        detail["expiry_pts"] = float(expiry_pts)
    else:
        expiry_pts = Decimal("0")
        detail["days_to_expiry"] = None
        detail["expiry_pts"] = 0

    score += expiry_pts

    if not inputs.has_owner:
        score += Decimal("20")
        detail["no_owner_pts"] = 20

    if (
        inputs.auto_renewal
        and inputs.notice_deadline_days is not None
        and inputs.notice_deadline_days <= 0
    ):
        score += Decimal("15")
        detail["missed_notice_pts"] = 15

    final = min(Decimal("100"), score)
    detail["factor_score"] = float(final)
    return final, detail


def _concentration_factor(inputs: RiskInputs) -> tuple[Decimal, dict]:
    """Score 0–100 based on vendor spend as % of tenant total."""
    if inputs.tenant_total_spend <= 0:
        return Decimal("0"), {"concentration_pct": 0, "factor_score": 0}

    pct = (inputs.vendor_spend / inputs.tenant_total_spend) * Decimal("100")

    if pct >= Decimal("40"):
        pts = Decimal("90")
    elif pct >= Decimal("25"):
        pts = Decimal("70")
    elif pct >= Decimal("15"):
        pts = Decimal("50")
    elif pct >= Decimal("10"):
        pts = Decimal("30")
    else:
        pts = Decimal("10")

    final = min(Decimal("100"), pts)
    return final, {"concentration_pct": float(pct), "factor_score": float(final)}


def _overlap_factor(inputs: RiskInputs) -> tuple[Decimal, dict]:
    """Score 0–100 based on overlap score + same-segment bonus."""
    score = inputs.composite_overlap_score
    detail: dict = {"composite_overlap_score": float(score)}

    if inputs.overlap_segment_match:
        score = min(Decimal("100"), score + Decimal("15"))
        detail["segment_match_bonus"] = 15

    final = min(Decimal("100"), score)
    detail["factor_score"] = float(final)
    return final, detail


def _pricing_factor(inputs: RiskInputs) -> tuple[Decimal, dict]:
    """Score 0–100 based on how far above market benchmark the vendor is priced.

    Positive benchmark_delta_pct = paying above market → increases risk.
    Unusually high discount (discount_vs_typical_pct > 0) reduces risk slightly.
    Unknown pricing (both None) → neutral 50.
    """
    detail: dict = {}

    if inputs.benchmark_delta_pct is None and inputs.discount_vs_typical_pct is None:
        return Decimal("50"), {"factor_score": 50, "note": "no_benchmark_data"}

    score = Decimal("0")

    if inputs.benchmark_delta_pct is not None:
        delta = inputs.benchmark_delta_pct
        detail["benchmark_delta_pct"] = float(delta)
        if delta >= Decimal("25"):
            score += Decimal("90")
        elif delta >= Decimal("15"):
            score += Decimal("70")
        elif delta >= Decimal("5"):
            score += Decimal("45")
        elif delta > 0:
            score += Decimal("20")
        else:
            score += Decimal("5")

    if inputs.discount_vs_typical_pct is not None:
        discount = inputs.discount_vs_typical_pct
        detail["discount_vs_typical_pct"] = float(discount)
        # Below-typical discount (negative) raises risk
        if discount < Decimal("-10"):
            score += Decimal("20")
        elif discount < 0:
            score += Decimal("10")
        # Positive discount reduces risk slightly
        elif discount > Decimal("10"):
            score = max(Decimal("0"), score - Decimal("10"))

    final = min(Decimal("100"), score)
    detail["factor_score"] = float(final)
    return final, detail


def _usage_factor(inputs: RiskInputs) -> tuple[Decimal, dict]:
    """Score 0–100 where low utilisation = high waste risk.

    None → uncertain (50); very low util → high risk.
    """
    if inputs.avg_utilisation_pct is None:
        return Decimal("50"), {"factor_score": 50, "note": "no_usage_data"}

    util = inputs.avg_utilisation_pct

    if util <= Decimal("20"):
        pts = Decimal("85")
    elif util <= Decimal("40"):
        pts = Decimal("65")
    elif util <= Decimal("60"):
        pts = Decimal("40")
    elif util <= Decimal("80"):
        pts = Decimal("20")
    else:
        pts = Decimal("5")

    final = min(Decimal("100"), pts)
    return final, {"avg_utilisation_pct": float(util), "factor_score": float(final)}


def _governance_factor(inputs: RiskInputs) -> tuple[Decimal, dict]:
    """Score 0–100 based on missing attestation count."""
    count = inputs.missing_attestations_count

    if count == 0:
        pts = Decimal("0")
    elif count <= 2:
        pts = Decimal("30")
    elif count <= 5:
        pts = Decimal("60")
    else:
        pts = Decimal("90")

    final = min(Decimal("100"), pts)
    return final, {"missing_attestations_count": count, "factor_score": float(final)}


# ─── Aggregator ───────────────────────────────────────────────────────────────

def compute_risk(
    inputs: RiskInputs,
    weights: RiskWeights,
    threshold_high: Decimal,
    threshold_moderate: Decimal,
) -> RiskResult:
    """Compute the 6-factor vendor risk score and classify into a risk level.

    final_score = weighted sum of 6 factor scores, clamped to [0, 100].
    risk_level:
      >= threshold_high     → HIGH
      >= threshold_moderate → MODERATE
      else                  → LOW
    """
    renewal_f, renewal_d = _renewal_factor(inputs)
    concentration_f, concentration_d = _concentration_factor(inputs)
    overlap_f, overlap_d = _overlap_factor(inputs)
    pricing_f, pricing_d = _pricing_factor(inputs)
    usage_f, usage_d = _usage_factor(inputs)
    governance_f, governance_d = _governance_factor(inputs)

    raw = (
        weights.w_renewal * renewal_f
        + weights.w_concentration * concentration_f
        + weights.w_overlap * overlap_f
        + weights.w_pricing * pricing_f
        + weights.w_usage * usage_f
        + weights.w_governance * governance_f
    )
    final_score = min(Decimal("100"), max(Decimal("0"), raw))

    if final_score >= threshold_high:
        risk_level = "HIGH"
    elif final_score >= threshold_moderate:
        risk_level = "MODERATE"
    else:
        risk_level = "LOW"

    rationale = {
        "renewal": renewal_d,
        "concentration": concentration_d,
        "overlap": overlap_d,
        "pricing": pricing_d,
        "usage": usage_d,
        "governance": governance_d,
        "weights": {
            "w_renewal": float(weights.w_renewal),
            "w_concentration": float(weights.w_concentration),
            "w_overlap": float(weights.w_overlap),
            "w_pricing": float(weights.w_pricing),
            "w_usage": float(weights.w_usage),
            "w_governance": float(weights.w_governance),
        },
        "final_score": float(final_score),
        "risk_level": risk_level,
    }

    return RiskResult(
        final_score=final_score,
        risk_level=risk_level,
        renewal_factor=renewal_f,
        concentration_factor=concentration_f,
        overlap_factor=overlap_f,
        pricing_factor=pricing_f,
        usage_factor=usage_f,
        governance_factor=governance_f,
        rationale=rationale,
    )
