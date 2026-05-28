"""Pydantic v2 schemas for Overlap Analysis."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.shared.schemas import ApiResponseModel, ReadBaseModel

from app.shared.enums import DepthComparison, OverlapDimension, OverlapExclusionReason, OverlapSeverity


# ─── Read Schemas ──────────────────────────────────────────────────────────


class OverlapRead(ReadBaseModel):
    overlap_id: UUID
    tenant_id: UUID
    product_a_id: UUID
    product_a_name: str | None = None
    vendor_a_name: str | None = None
    vendor_a_id: UUID | None = None
    product_b_id: UUID
    product_b_name: str | None = None
    vendor_b_name: str | None = None
    vendor_b_id: UUID | None = None
    subscription_a_id: UUID
    subscription_b_id: UUID
    commodity_overlap_pct: Decimal
    market_overlap_pct: Decimal
    datatype_overlap_pct: Decimal
    composite_overlap_score: Decimal
    overlap_severity: OverlapSeverity
    combined_annual_cost: Decimal
    subscription_a_annual_cost: Decimal | None = None
    subscription_b_annual_cost: Decimal | None = None
    currency_code: str
    potential_savings_low: Decimal | None
    potential_savings_high: Decimal | None
    score_delta: Decimal | None = None
    is_excluded: bool
    exclusion_reason: str | None
    exclusion_reason_type: OverlapExclusionReason | None
    last_computed_at: datetime
    created_at: datetime
    pricing_model_match: bool | None = None
    license_structure_match: bool | None = None


class CoverageBreakdown(BaseModel):
    """Coverage items shared between two overlapping products."""

    shared_commodity_ids: list[UUID] = []
    shared_geographic_market_codes: list[str] = []
    shared_datatype_ids: list[UUID] = []
    product_a_commodity_count: int = 0
    product_a_market_count: int = 0
    product_a_datatype_count: int = 0
    product_b_commodity_count: int = 0
    product_b_market_count: int = 0
    product_b_datatype_count: int = 0


class OverlapDetailRead(OverlapRead):
    """Extended overlap with product/vendor names and coverage breakdown."""

    product_a_name: str | None = None
    product_b_name: str | None = None
    vendor_a_name: str | None = None
    vendor_b_name: str | None = None
    # Flat shared coverage arrays (frontend compatibility - names not IDs)
    shared_commodities: list[str] = []
    shared_markets: list[str] = []
    shared_data_types: list[str] = []
    # Detailed breakdown (backend native format - includes IDs and counts)
    coverage_breakdown: CoverageBreakdown | None = None
    # Previous computation ID for diff analysis (None when this is the first record)
    previous_overlap_id: UUID | None = None
    # Phase 2B: Product criticality and embeddedness context
    product_a_criticality: str | None = None
    product_b_criticality: str | None = None
    product_a_embeddedness: list[str] | None = None
    product_b_embeddedness: list[str] | None = None
    # Phase 2B: Capability parity comparison between overlapping products
    capabilities_comparison: dict | None = None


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


class OverlapSummaryRead(ApiResponseModel):
    """Aggregate overlap statistics for the tenant dashboard.

    Savings are FX-normalised to the tenant's reporting_currency (R-CST-01).
    """

    total_overlaps: int
    excluded_count: int
    severity_counts: dict[str, int]
    total_potential_savings_low: Decimal
    total_potential_savings_high: Decimal
    average_composite_score: Decimal
    reporting_currency: str


# ─── Phase 4: Overlap Coverage Detail ──────────────────────────────────────


class OverlapCoverageDetailRead(ReadBaseModel):
    """Granular overlap detail by dimension with depth comparison."""

    detail_id: UUID
    overlap_id: UUID
    dimension: OverlapDimension
    item_id: UUID
    item_name: str
    depth_product_a: str | None
    depth_product_b: str | None
    depth_comparison: DepthComparison
    created_at: datetime
    updated_at: datetime


# ─── Phase 4: Overlap Cluster ──────────────────────────────────────────────


class OverlapClusterCreate(BaseModel):
    """Create a new overlap cluster."""

    cluster_name: str | None = None
    cluster_commodity_ids: list[UUID] = []
    subscription_ids: list[UUID] = []


class NucleusCoverage(BaseModel):
    """Human-readable shared coverage nucleus for a cluster."""
    commodities: list[str] = []
    markets: list[str] = []
    datatypes: list[str] = []
    pricing_models: list[str] = []
    license_structures: list[str] = []


class OverlapClusterRead(ReadBaseModel):
    """Multi-product overlap cluster."""

    cluster_id: UUID
    tenant_id: UUID
    cluster_name: str | None
    cluster_commodity_ids: list[UUID]
    cluster_market_ids: list[str]
    cluster_datatype_ids: list[UUID]
    nucleus_coverage: NucleusCoverage
    subscription_ids: list[UUID]
    subscription_names: dict[str, str]
    unique_coverage_by_subscription: dict
    full_redundancy_pct: Decimal
    partial_redundancy_pct: Decimal
    total_combined_cost: Decimal
    currency_code: str
    minimum_cost_to_maintain_coverage: Decimal | None
    computed_at: datetime
    created_at: datetime
    updated_at: datetime


class OverlapTrendPoint(BaseModel):
    """Historical overlap score at a point in time."""

    computed_at: datetime
    composite_overlap_score: Decimal
    commodity_overlap_pct: Decimal
    market_overlap_pct: Decimal
    datatype_overlap_pct: Decimal


class OverlapTrendRead(ApiResponseModel):
    """Historical overlap trend for a product pair."""

    product_a_id: UUID
    product_b_id: UUID
    product_a_name: str | None
    product_b_name: str | None
    trend_points: list[OverlapTrendPoint] = []


class OverlapDiffItem(BaseModel):
    """Item added or removed in overlap."""

    dimension: OverlapDimension
    item_id: UUID
    item_name: str
    change_type: str  # "ADDED" or "REMOVED"


class OverlapDiffRead(ApiResponseModel):
    """Differential analysis between two overlap computations."""

    overlap_id: UUID
    previous_overlap_id: UUID
    items_added: list[OverlapDiffItem] = []
    items_removed: list[OverlapDiffItem] = []
    score_change: Decimal


# ─── Phase 4: Coverage Impact & Alternative Products ────────────────────────


class CoverageImpactItem(BaseModel):
    """Individual coverage item impacted by cancellation."""

    dimension: OverlapDimension
    item_id: UUID | str  # UUID for commodity/datatype; str code for geographic market
    item_name: str
    current_depth: str | None
    covered_elsewhere: bool
    alternative_depth: str | None
    status: str  # "COVERED", "DEGRADED", "LOST"
    is_mission_critical: bool = False


class CancellationImpactRead(ApiResponseModel):
    """What-if analysis for subscription cancellation."""

    subscription_id: UUID
    product_name: str | None
    vendor_name: str | None
    vendor_id: UUID | None = None
    coverage_items_lost: list[CoverageImpactItem] = []
    coverage_items_degraded: list[CoverageImpactItem] = []
    coverage_items_maintained: list[CoverageImpactItem] = []
    mission_critical_dependencies: list[dict] = []
    total_items_affected: int
    coverage_loss_percentage: Decimal

    # ── Computed aggregate fields (populated by model_validator) ──────────────
    # Combined list for frontend rendering (all items with their status field)
    coverage_items: list[CoverageImpactItem] = []
    # Total counts
    maintained_count: int = 0
    degraded_count: int = 0
    lost_count: int = 0
    # mission_critical_lost: True when at least one MC item has status LOST
    mission_critical_lost: bool = False
    # Per-status MC counts for accurate missionCriticalPct computation
    mc_maintained_count: int = 0
    mc_degraded_count: int = 0
    mc_lost_count: int = 0

    @model_validator(mode="after")
    def _compute_aggregates(self) -> "CancellationImpactRead":
        """Derive aggregate fields from the per-status item lists."""
        self.coverage_items = (
            self.coverage_items_maintained
            + self.coverage_items_degraded
            + self.coverage_items_lost
        )
        self.maintained_count = len(self.coverage_items_maintained)
        self.degraded_count = len(self.coverage_items_degraded)
        self.lost_count = len(self.coverage_items_lost)
        self.mission_critical_lost = any(
            item.is_mission_critical for item in self.coverage_items_lost
        )
        self.mc_maintained_count = sum(
            1 for item in self.coverage_items_maintained if item.is_mission_critical
        )
        self.mc_degraded_count = sum(
            1 for item in self.coverage_items_degraded if item.is_mission_critical
        )
        self.mc_lost_count = sum(
            1 for item in self.coverage_items_lost if item.is_mission_critical
        )
        return self


class AlternativeProduct(BaseModel):
    """Alternative product suggestion for replacement."""

    product_id: UUID
    product_name: str
    vendor_id: UUID
    vendor_name: str
    coverage_match_pct: Decimal
    coverage_gap_pct: Decimal
    estimated_annual_cost: Decimal | None
    currency_code: str | None = None
    capabilities_comparison: dict = {}
    # Phase 2B: Enrichment fields for recommendation context
    typical_discount_range_low: Decimal | None = None
    typical_discount_range_high: Decimal | None = None
    relationship_score: int | None = None
    # Phase 5: Attestation-validated user signals
    user_validated: bool = False        # True if users mentioned this product as an alternative
    user_mention_count: int = 0         # number of times users cited this as an alternative
    # Phase 2B switching friction: switching_difficulty of the vendor being exited (source vendor)
    source_vendor_switching_difficulty: Decimal | None = None


class AlternativeProductsRead(ApiResponseModel):
    """Ranked alternative product suggestions."""

    subscription_id: UUID
    current_product_name: str | None
    alternatives: list[AlternativeProduct] = []
    min_coverage_threshold: Decimal


# ─── Expanded Row Context (single round-trip for all 4 panels) ──────────────


class SubscriptionUsageContext(BaseModel):
    """Usage and seat data for a single subscription in the expanded row."""

    licensed_seats: int | None = None
    actual_users: int | None = None
    utilisation_pct: Decimal | None = None
    last_access_date: date | None = None
    avg_sessions_per_week: Decimal | None = None


class OverlapExpandedContextRead(ApiResponseModel):
    """All data required by the 4-panel expanded row — single API round-trip.

    Aggregates contract details, delivery format, usage data, and preferred
    vendor recommendation so the frontend avoids N+4 sequential fetches.
    """

    overlap_id: UUID
    # Contract Details panel
    contract_a_end_date: date | None = None
    contract_a_notice_period_days: int | None = None
    contract_b_end_date: date | None = None
    contract_b_notice_period_days: int | None = None
    vendor_name_a: str | None = None
    vendor_name_b: str | None = None
    preferred_retain_subscription_id: UUID | None = None
    preferred_retain_reason: str | None = None   # "LOWER_COST" | "HARDER_TO_REPLACE"
    # Overlap Breakdown panel: shared delivery formats and pricing/license terms
    shared_delivery_methods: list[str] = []
    pricing_model_a: str | None = None
    pricing_model_b: str | None = None
    license_structure_a: str | None = None
    license_structure_b: str | None = None
    # Usage Comparison panel
    subscription_a: SubscriptionUsageContext
    subscription_b: SubscriptionUsageContext


# ─── Capability Comparison (Venn diagram) ────────────────────────────────────


class OverlapCapabilityComparisonRead(ApiResponseModel):
    """Three-set capability breakdown for the Venn diagram in the expanded row."""

    overlap_id: UUID
    product_a_id: UUID
    product_b_id: UUID
    vendor_name_a: str | None = None
    vendor_name_b: str | None = None
    composite_overlap_score: Decimal | None = None
    product_a_only: list[str] = []
    shared: list[str] = []
    product_b_only: list[str] = []
    recommendation_text: str | None = None


# ─── Top Alert (contextual banner) ───────────────────────────────────────────


class OverlapTopAlertRead(ApiResponseModel):
    """Highest-priority overlap for the contextual alert banner.

    Priority = composite_overlap_score × urgency_multiplier where
    urgency is higher when the notice deadline is approaching.
    """

    overlap_id: UUID
    product_a_name: str | None = None
    product_b_name: str | None = None
    vendor_a_name: str | None = None
    composite_overlap_score: Decimal
    combined_annual_cost: Decimal
    potential_savings_high: Decimal | None = None
    currency_code: str
    urgent_vendor_name: str | None = None
    days_to_notice_deadline: int | None = None
    plan_consolidation_url: str = ""  # /scenarios/new?overlap_id={id}
