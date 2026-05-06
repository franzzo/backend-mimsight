"""Blue/Yellow/Grey spend segmentation — pure function, no DB access.

§16 Q1 committed defaults (easy post-launch product tuning):
  CORE_OVERLAP_THRESHOLD   = 40  (% overlap score above which a sub is Yellow)
  GREY_UTIL_THRESHOLD      = 30  (% utilisation at or below which a sub is Grey)
  CORE_UTIL_THRESHOLD      = 50  (% utilisation above which a sub qualifies as Blue)

Priority order for bucket assignment (exactly ONE bucket per subscription):
  1. Grey  — utilisation <= GREY_UTIL_THRESHOLD  (or utilisation is None)
  2. Yellow — composite_overlap_score >= CORE_OVERLAP_THRESHOLD
  3. Blue (core) — everything else
"""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

# ─── §16 Q1 committed defaults ────────────────────────────────────────────────
CORE_OVERLAP_THRESHOLD: Decimal = Decimal("40")   # %
GREY_UTIL_THRESHOLD: Decimal = Decimal("30")      # %
CORE_UTIL_THRESHOLD: Decimal = Decimal("50")      # %  (reserved for future rule refinement)


@dataclass(frozen=True)
class SubscriptionConcentrationInput:
    subscription_id: UUID
    vendor_id: UUID
    annual_cost: Decimal
    composite_overlap_score: Decimal   # 0–100, max overlap this sub has with any other
    utilisation_pct: Decimal | None


@dataclass(frozen=True)
class VendorConcentrationResult:
    vendor_id: UUID
    total_spend: Decimal
    core_spend: Decimal      # Blue
    overlap_spend: Decimal   # Yellow
    grey_spend: Decimal      # Grey


def classify_concentration(
    subs: list[SubscriptionConcentrationInput],
    overlap_threshold: Decimal = CORE_OVERLAP_THRESHOLD,
    grey_util_threshold: Decimal = GREY_UTIL_THRESHOLD,
) -> list[VendorConcentrationResult]:
    """Classify each subscription into exactly one spend bucket and aggregate per vendor.

    overlap_threshold and grey_util_threshold default to the module constants but
    callers should pass tenant-resolved values from tenant_scoring_configs.

    Returns one VendorConcentrationResult per distinct vendor_id present in subs.
    Returns an empty list when subs is empty.
    """
    vendor_buckets: dict[UUID, dict[str, Decimal]] = {}

    for sub in subs:
        vid = sub.vendor_id
        if vid not in vendor_buckets:
            vendor_buckets[vid] = {
                "total": Decimal("0"),
                "core": Decimal("0"),
                "overlap": Decimal("0"),
                "grey": Decimal("0"),
            }

        b = vendor_buckets[vid]
        b["total"] += sub.annual_cost

        # Priority: grey → overlap → core
        util = sub.utilisation_pct
        if util is None or util <= grey_util_threshold:
            b["grey"] += sub.annual_cost
        elif sub.composite_overlap_score >= overlap_threshold:
            b["overlap"] += sub.annual_cost
        else:
            b["core"] += sub.annual_cost

    return [
        VendorConcentrationResult(
            vendor_id=vid,
            total_spend=b["total"],
            core_spend=b["core"],
            overlap_spend=b["overlap"],
            grey_spend=b["grey"],
        )
        for vid, b in vendor_buckets.items()
    ]
