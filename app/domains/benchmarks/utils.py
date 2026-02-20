"""Pure-math helpers for the Benchmark Pricing Network domain.

Kept separate from repository.py (which owns all SQL) and service.py
(which orchestrates business logic) because these functions have no DB
or business-rule concern — they are stateless numeric utilities.
"""

from decimal import Decimal


def _percentile(values: list[Decimal], pct: float) -> Decimal | None:
    """Compute a percentile from a list of Decimal values.

    Uses linear interpolation between adjacent sorted values (the same
    method used by numpy.percentile with interpolation='linear').

    Returns None for empty lists.
    """
    if not values:
        return None
    sorted_vals = sorted(values)
    n = len(sorted_vals)
    idx = (pct / 100) * (n - 1)
    lo = int(idx)
    hi = lo + 1
    if hi >= n:
        return sorted_vals[lo]
    frac = Decimal(str(idx - lo))
    return (sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac).quantize(
        Decimal("0.01")
    )


def _estimate_percentile(
    tenant_cost: Decimal,
    p25: Decimal,
    median: Decimal,
    p75: Decimal,
) -> int:
    """Estimate a tenant's percentile position from stored aggregate quartiles.

    Uses linear interpolation within each quartile band:
      [0, 25]  — tenant_cost ≤ p25
      [25, 50] — p25 < tenant_cost ≤ median
      [50, 75] — median < tenant_cost ≤ p75
      [75, 100]— tenant_cost > p75 (extrapolated, capped at 100)

    This replaces the O(N) live-contribution sort in get_tenant_position.
    Accuracy is sufficient for the "below / at / above market" 33/66-percentile
    thresholds. The aggregate is kept fresh by:
      • Immediate recompute on opt-out (BUG-1 fix)
      • Immediate recompute on single-subscription contribution
      • Scheduled batch recompute via POST /admin/recompute
    """
    if tenant_cost <= p25:
        if p25 <= 0:
            return 0
        return min(25, round(float(25 * tenant_cost / p25)))

    if tenant_cost <= median:
        span = median - p25
        if span <= 0:
            return 25
        return round(float(25 + 25 * (tenant_cost - p25) / span))

    if tenant_cost <= p75:
        span = p75 - median
        if span <= 0:
            return 50
        return round(float(50 + 25 * (tenant_cost - median) / span))

    # Extrapolate above p75 using the full IQR (p75 − p25) as the span.
    #
    # Using the IQR rather than just the upper-quartile half (p75 − median)
    # produces a more stable extrapolation for right-skewed cost distributions,
    # which are common in enterprise subscription pricing where a handful of
    # tenants pay significantly above-market rates.  With the narrower
    # (p75 − median) span, a tenant at roughly the 80th percentile was often
    # mapped to p90+ simply because the upper IQR half happened to be tight.
    # Using the full IQR doubles the effective span, making extrapolation
    # proportional to the overall distribution width rather than half of it.
    span = p75 - p25
    if span <= 0:
        return 75
    return min(100, round(float(75 + 25 * (tenant_cost - p75) / span)))
