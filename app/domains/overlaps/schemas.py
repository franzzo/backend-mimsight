"""Pydantic v2 schemas for Overlap Analysis."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.shared.enums import OverlapExclusionReason, OverlapSeverity


# ─── Read Schemas ──────────────────────────────────────────────────────────


class OverlapRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    overlap_id: UUID
    tenant_id: UUID
    product_a_id: UUID
    product_b_id: UUID
    subscription_a_id: UUID
    subscription_b_id: UUID
    commodity_overlap_pct: Decimal
    geography_overlap_pct: Decimal
    datatype_overlap_pct: Decimal
    composite_overlap_score: Decimal
    overlap_severity: OverlapSeverity
    combined_annual_cost: Decimal
    potential_savings_low: Decimal | None
    potential_savings_high: Decimal | None
    is_excluded: bool
    exclusion_reason: str | None
    last_computed_at: datetime
    created_at: datetime


class OverlapDetailRead(OverlapRead):
    """Extended overlap with additional context for detail view."""

    pass


# ─── Write Schemas ─────────────────────────────────────────────────────────


class OverlapExcludeRequest(BaseModel):
    """Request body for excluding an overlap pair. R-OVL-04."""

    reason: OverlapExclusionReason
    justification: str = Field(
        ...,
        min_length=20,
        description="Mandatory justification for excluding this overlap (min 20 characters)",
    )


# ─── Result Schemas ────────────────────────────────────────────────────────


class OverlapComputeResult(BaseModel):
    """Response from the overlap computation endpoint."""

    total_subscriptions_analysed: int
    total_pairs_computed: int
    overlaps_created: int
    excluded_pairs_skipped: int


class OverlapSummaryRead(BaseModel):
    """Aggregate overlap statistics for the tenant dashboard."""

    total_overlaps: int
    excluded_count: int
    severity_counts: dict[str, int]
    total_potential_savings_low: Decimal
    total_potential_savings_high: Decimal
    average_composite_score: Decimal
