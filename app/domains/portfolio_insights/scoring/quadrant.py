"""Dependency matrix quadrant classifier — pure function, no DB access."""

from decimal import Decimal


def classify_quadrant(
    business_criticality: Decimal,
    switching_difficulty: Decimal,
    criticality_cutoff: Decimal,
    switching_cutoff: Decimal,
) -> str:
    """
    Classify a vendor into one of four dependency quadrants.

    Y axis: business_criticality (0–100)
    X axis: switching_difficulty  (0–100)

    High-Y, High-X  → STRATEGIC_LOCKIN
    High-Y, Low-X   → REPLACEABLE_CRITICAL
    Low-Y,  High-X  → LOW_PRIORITY
    Low-Y,  Low-X   → NON_CRITICAL
    """
    high_criticality = business_criticality >= criticality_cutoff
    high_switching = switching_difficulty >= switching_cutoff

    if high_criticality and high_switching:
        return "STRATEGIC_LOCKIN"
    if high_criticality and not high_switching:
        return "REPLACEABLE_CRITICAL"
    if not high_criticality and high_switching:
        return "LOW_PRIORITY"
    return "NON_CRITICAL"
