"""Portfolio Insights — Pydantic v2 schemas.

Convention: Create/Update → BaseModel; Read → ReadBaseModel (ORM); aggregations → ApiResponseModel.
Per taxonomy/CLAUDE.md: every aggregation returns typed ApiResponseModel, never list[dict].
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── Rating levels (enum-like literal derived from taxonomy) ──────────────────

# Validated at runtime against taxonomy_rating_levels.code via taxonomy_service (L2).
# DB column is String(20) + FK to taxonomy_rating_levels — fully extensible by PLATFORM_ADMIN
# without a code change. See taxonomy/CLAUDE.md §Pattern Rules.
RatingLevel = str
RiskLevel = Literal["HIGH", "MODERATE", "LOW"]
Quadrant = Literal["STRATEGIC_LOCKIN", "REPLACEABLE_CRITICAL", "LOW_PRIORITY", "NON_CRITICAL"]


# ─── Component 1: Top Vendor Concentration ────────────────────────────────────

class VendorConcentrationItem(ApiResponseModel):
    vendor_id: UUID
    vendor_name: str
    total_spend: Decimal
    total_pct: Decimal           # % of tenant total (0-100)
    core_spend: Decimal          # Blue
    core_pct: Decimal
    overlap_spend: Decimal       # Yellow
    overlap_pct: Decimal
    grey_spend: Decimal          # Grey
    grey_pct: Decimal
    quadrant: Quadrant

class ConcentrationResponse(ApiResponseModel):
    items: list[VendorConcentrationItem]
    tenant_total_spend: Decimal
    currency_code: str
    as_of: datetime


# ─── Component 2: Risk Distribution ───────────────────────────────────────────

class RiskBandCount(ApiResponseModel):
    risk_level: RiskLevel
    vendor_count: int
    share_pct: Decimal

class RiskDistributionResponse(ApiResponseModel):
    bands: list[RiskBandCount]
    total_vendors: int
    as_of: datetime

class RiskFactorBreakdown(ApiResponseModel):
    vendor_id: UUID
    vendor_name: str
    renewal_factor: Decimal
    concentration_factor: Decimal
    overlap_factor: Decimal
    pricing_factor: Decimal
    usage_factor: Decimal
    governance_factor: Decimal
    final_score: Decimal
    risk_level: RiskLevel
    rationale: dict  # parsed rationale_json

class RiskDistributionDetailResponse(ApiResponseModel):
    weights: dict                    # current tenant weights
    thresholds: dict                 # current tenant bands
    vendor_breakdowns: list[RiskFactorBreakdown]


# ─── Component 3: Embeddedness ────────────────────────────────────────────────

class ProductEmbeddednessProfileCreate(BaseModel):
    product_id: UUID
    usage_context: str | None = None
    api_integrated: RatingLevel
    used_in_model: RatingLevel
    benchmark_dependency: RatingLevel
    reporting_dependency: RatingLevel
    last_reviewed_at: date
    notes: str | None = None

class ProductEmbeddednessProfileUpdate(BaseModel):
    api_integrated: RatingLevel | None = None
    used_in_model: RatingLevel | None = None
    benchmark_dependency: RatingLevel | None = None
    reporting_dependency: RatingLevel | None = None
    last_reviewed_at: date | None = None
    notes: str | None = None

class ProductEmbeddednessProfileRead(ReadBaseModel):
    profile_id: UUID
    product_id: UUID
    product_name: str
    usage_context: str | None
    api_integrated: RatingLevel
    used_in_model: RatingLevel
    benchmark_dependency: RatingLevel
    reporting_dependency: RatingLevel
    last_reviewed_at: date
    notes: str | None


class SubscriptionEmbeddednessCreate(BaseModel):
    subscription_id: UUID
    usage_context: str
    api_integrated_override: RatingLevel | None = None
    used_in_model_override: RatingLevel | None = None
    benchmark_dependency_override: RatingLevel | None = None
    reporting_dependency_override: RatingLevel | None = None
    last_reviewed_at: date
    notes: str | None = None

class SubscriptionEmbeddednessUpdate(BaseModel):
    usage_context: str | None = None
    api_integrated_override: RatingLevel | None = None
    used_in_model_override: RatingLevel | None = None
    benchmark_dependency_override: RatingLevel | None = None
    reporting_dependency_override: RatingLevel | None = None
    last_reviewed_at: date | None = None
    notes: str | None = None

class SubscriptionEmbeddednessRead(ReadBaseModel):
    embeddedness_id: UUID
    subscription_id: UUID
    usage_context: str
    resolved_api_integrated: RatingLevel
    resolved_used_in_model: RatingLevel
    resolved_benchmark_dependency: RatingLevel
    resolved_reporting_dependency: RatingLevel
    embeddedness_score: Decimal  # 0-12
    embeddedness_label: RatingLevel
    last_reviewed_at: date
    notes: str | None

class ProductEmbeddednessDriver(ApiResponseModel):
    product_id: UUID
    product_name: str
    embeddedness_label: RatingLevel
    weighted_contribution: Decimal

class VendorEmbeddednessRollup(ApiResponseModel):
    vendor_id: UUID
    vendor_name: str
    rollup_score: Decimal
    rollup_label: RatingLevel
    drivers: list[ProductEmbeddednessDriver]


# ─── Component 4: Dependency Matrix ───────────────────────────────────────────

class DependencyMatrixBubble(ApiResponseModel):
    vendor_id: UUID
    vendor_name: str
    x_switching_difficulty: Decimal  # 0-100
    y_business_criticality: Decimal  # 0-100
    spend: Decimal                   # bubble size
    risk_score: Decimal              # bubble color
    risk_level: RiskLevel
    quadrant: Quadrant

class DependencyMatrixResponse(ApiResponseModel):
    bubbles: list[DependencyMatrixBubble]
    criticality_cutoff: Decimal  # mid-axis from tenant config
    switching_cutoff: Decimal
    currency_code: str


# ─── Component 5: Cluster Analysis ────────────────────────────────────────────

OpportunityPotential = Literal["CONSOLIDATE", "RATIONALIZE", "HIGH_SAVINGS", "DIFFERENTIATED"]

class ClusterRow(ApiResponseModel):
    group_key: str            # "Oil" or "Price Reporting"
    vendors: list[str]        # names for display
    vendor_ids: list[UUID]
    overlap_pct: Decimal      # 0-100
    combined_spend: Decimal
    opportunity_potential: OpportunityPotential

class ClusterAnalysisResponse(ApiResponseModel):
    grouping: Literal["segment", "market_sector"]
    rows: list[ClusterRow]
    currency_code: str


# ─── Component 6: Portfolio Overview (extends vendors/portfolio) ──────────────

class PortfolioOverviewItem(ApiResponseModel):
    vendor_id: UUID
    vendor_name: str
    category: str             # renamed from vendor_type
    primary_segment: str
    sector_served: str | None # vendors.market_sector
    tenant_spend: Decimal
    spend_share_pct: Decimal  # NEW: % of total
    contract_count: int       # NEW
    currency_code: str


# ─── Component 7: Actionable Insights ─────────────────────────────────────────

InsightType = Literal[
    "MARKET_PRICING", "OVERLAP_ALERT", "HIGH_RISK_RENEWAL",
    "EMBEDDEDNESS_ALERT", "CONCENTRATION_RISK", "GOVERNANCE_GAP", "USAGE_WASTE"
]

class ActionableInsightRead(ReadBaseModel):
    insight_id: UUID
    rule_code: str
    insight_type: InsightType
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    vendor_ids: list[UUID]
    subscription_ids: list[UUID]
    message: str
    suggested_action: str | None
    metric_json: dict
    confidence_score: Decimal
    generated_at: datetime
    expires_at: datetime | None
    acknowledged_at: datetime | None
    dismissed_at: datetime | None

class InsightDismissRequest(BaseModel):
    reason: str | None = None


# ─── Tenant Scoring Configuration ─────────────────────────────────────────────

class ScoringPresetRead(ReadBaseModel):
    preset_code: str
    preset_label: str
    preset_description: str | None
    w_renewal: Decimal
    w_concentration: Decimal
    w_overlap: Decimal
    w_pricing: Decimal
    w_usage: Decimal
    w_governance: Decimal
    threshold_high: Decimal
    threshold_moderate: Decimal
    criticality_cutoff: Decimal
    switching_cutoff: Decimal
    ew_cost: Decimal
    ew_seat_count: Decimal
    ew_criticality: Decimal
    insight_cooldown_days: int

class TenantScoringConfigUpdate(BaseModel):
    preset_code: str | None = None
    w_renewal: Decimal | None = None
    w_concentration: Decimal | None = None
    w_overlap: Decimal | None = None
    w_pricing: Decimal | None = None
    w_usage: Decimal | None = None
    w_governance: Decimal | None = None
    threshold_high: Decimal | None = None
    threshold_moderate: Decimal | None = None
    criticality_cutoff: Decimal | None = None
    switching_cutoff: Decimal | None = None
    ew_cost: Decimal | None = None
    ew_seat_count: Decimal | None = None
    ew_criticality: Decimal | None = None
    insight_cooldown_days: int | None = Field(default=None, ge=1, le=90)
    change_reason: str | None = None

    @field_validator(
        "w_renewal", "w_concentration", "w_overlap", "w_pricing", "w_usage",
        "w_governance", "ew_cost", "ew_seat_count", "ew_criticality",
    )
    @classmethod
    def _range(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and (v < 0 or v > 1):
            raise ValueError("weight must be in [0.0, 1.0]")
        return v

class TenantScoringConfigRead(ReadBaseModel):
    tenant_id: UUID
    preset_code: str
    w_renewal: Decimal
    w_concentration: Decimal
    w_overlap: Decimal
    w_pricing: Decimal
    w_usage: Decimal
    w_governance: Decimal
    threshold_high: Decimal
    threshold_moderate: Decimal
    criticality_cutoff: Decimal
    switching_cutoff: Decimal
    ew_cost: Decimal
    ew_seat_count: Decimal
    ew_criticality: Decimal
    insight_cooldown_days: int
    updated_at: datetime


# ─── B2: Portfolio Embeddedness Summary ─────────────────────────────────────

class EmbeddednessDimensionBar(ApiResponseModel):
    dimension: str            # "api_integrated" | "used_in_model" | "benchmark_dependency" | "reporting_dependency"
    label: str                # human-readable: "API Integrated", etc.
    aggregate_label: str      # "HIGH" | "MEDIUM" | "LOW" — dominant across portfolio
    high_count: int
    medium_count: int
    low_count: int
    total_count: int
    bar_pct: Decimal          # 0–100, (high_count*100 + medium_count*50) / total*100 — weighted prominence

class PortfolioEmbednessSummaryResponse(ApiResponseModel):
    dimensions: list[EmbeddednessDimensionBar]
    high_embed_vendor_count: int    # vendors with rollup_label = 'HIGH' in vendor_risk_scores
    total_scored_vendors: int


# ─── B3+B6: Procurement Risk Panel ──────────────────────────────────────────

class RiskPanelAlert(ApiResponseModel):
    alert_type: str   # "EMBEDDED_IN_TRADING" | "REGULATORY_REPORTING" | "CRITICAL_RENEWAL"
    count: int
    label: str

class RiskPanelResponse(ApiResponseModel):
    alerts: list[RiskPanelAlert]
    key_narrative: str | None     # compound auto-generated sentence; None if insufficient data
