"""Portfolio Insights — Pydantic v2 schemas.

Convention: Create/Update → BaseModel; Read → ReadBaseModel (ORM); aggregations → ApiResponseModel.
Per taxonomy/CLAUDE.md: every aggregation returns typed ApiResponseModel, never list[dict].
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── Rating levels (enum-like literal derived from taxonomy) ──────────────────

# Validated at runtime against taxonomy_rating_levels.code via taxonomy_service (L2).
# DB column is String(20) + FK to taxonomy_rating_levels — fully extensible by PLATFORM_ADMIN
# without a code change. See taxonomy/CLAUDE.md §Pattern Rules.
RatingLevel = str
RiskLevel = Literal["HIGH", "MODERATE", "LOW"]
Quadrant = Literal["STRATEGIC_LOCKIN", "REPLACEABLE_CRITICAL", "LOW_PRIORITY", "NON_CRITICAL"]


# ─── Insight rule thresholds (stored in tenant_scoring_configs.insight_rule_params) ───

class InsightRuleParams(BaseModel):
    model_config = ConfigDict(json_encoders={Decimal: float})

    overlap_high_same_segment_threshold: Decimal = Decimal("60")
    overlap_benchmark_duplication_threshold: Decimal = Decimal("50")
    overlap_consolidation_threshold: Decimal = Decimal("40")
    renewal_imminent_days: int = 45
    renewal_critical_days: int = 90
    renewal_strategic_lockin_days: int = 90
    renewal_cluster_window_days: int = 30
    renewal_no_exit_switch_difficulty: int = 75   # switching_difficulty floor for no-easy-exit rule
    renewal_no_exit_notice_days: int = 60         # notice/expiry days ceiling for the rule to fire
    concentration_single_vendor_pct: Decimal = Decimal("30")
    concentration_segment_threshold: Decimal = Decimal("55")
    pricing_above_market_pct: Decimal = Decimal("10")
    pricing_discount_below_pct: Decimal = Decimal("10")
    usage_underutil_threshold: Decimal = Decimal("50")
    usage_low_embed_util_threshold: Decimal = Decimal("40")
    usage_low_embed_score_threshold: Decimal = Decimal("7")
    governance_attestation_threshold: Decimal = Decimal("50")
    governance_unowned_days: int = 180
    governance_majority_horizon_days: int = 365
    embed_lock_in_score: Decimal = Decimal("8")
    embed_lock_in_switch_difficulty: Decimal = Decimal("65")
    embed_double_jeopardy_score: Decimal = Decimal("7")
    seat_inflation_ratio: Decimal = Decimal("2.0")
    overlap_cross_segment_threshold: Decimal = Decimal("45")
    license_risk_notice_days: int = 60
    tiered_overcommit_util_threshold: Decimal = Decimal("40")


# ─── VendorRiskScoreRead — shared cross-domain read type ─────────────────────
# Used by renewals, scenarios, and negotiation domains to surface vendor risk
# context without importing portfolio_insights ORM models.

class VendorRiskScoreRead(ReadBaseModel):
    """Snapshot of a vendor's computed risk position for one tenant."""
    score_id: UUID
    vendor_id: UUID
    vendor_name: str
    computed_at: datetime
    renewal_factor: Decimal
    concentration_factor: Decimal
    overlap_factor: Decimal
    pricing_factor: Decimal
    usage_factor: Decimal
    governance_factor: Decimal
    final_score: Decimal           # 0–100 composite
    risk_level: RiskLevel          # HIGH | MODERATE | LOW
    business_criticality: Decimal  # 0–100 from taxonomy_criticalities.numeric_value
    switching_difficulty: Decimal  # 0–100 spend-weighted avg across products (primary metric)
    switching_difficulty_max: Decimal  # 0–100 worst single product (compliance gate)
    embeddedness_rollup: Decimal   # 0–12 weighted product embeddedness
    quadrant: Quadrant             # STRATEGIC_LOCKIN | REPLACEABLE_CRITICAL | etc.
    tenant_spend: Decimal
    currency_code: str
    spend_share_pct: Decimal       # % of tenant total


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

class SubscriptionEmbeddednessCreate(BaseModel):
    subscription_id: UUID
    usage_context: str
    last_reviewed_at: date
    notes: str | None = None

class SubscriptionEmbeddednessUpdate(BaseModel):
    usage_context: str | None = None
    last_reviewed_at: date | None = None
    notes: str | None = None

class SubscriptionEmbeddednessRead(ReadBaseModel):
    embeddedness_id: UUID
    subscription_id: UUID
    usage_context: str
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
    x_switching_difficulty: Decimal      # 0-100 spend-weighted avg (primary axis)
    x_switching_difficulty_max: Decimal  # 0-100 worst product (compliance flag)
    y_business_criticality: Decimal      # 0-100
    spend: Decimal                       # bubble size
    risk_score: Decimal                  # bubble color
    risk_level: RiskLevel
    quadrant: Quadrant

class DependencyMatrixResponse(ApiResponseModel):
    bubbles: list[DependencyMatrixBubble]
    criticality_cutoff: Decimal  # mid-axis from tenant config
    switching_cutoff: Decimal
    currency_code: str


# ─── Component 4b: Switching Difficulty Breakdown (3-level drilldown) ─────────

class SubscriptionSwitchingScoreRead(ReadBaseModel):
    """Per-contract switching difficulty score — raw OCC/FFIEC activity-level record."""
    score_id: UUID
    subscription_id: UUID
    switching_difficulty: Decimal
    embed_score: Decimal       # 0–12 embeddedness input
    product_spend: Decimal
    max_days: int              # longest switchover dependency
    total_cost: Decimal        # sum of switchover cost estimates
    no_alt_count: int          # dependencies with no alternative subscription
    total_deps: int
    has_regulatory: bool
    pricing_model: str | None
    license_structure: str | None
    computed_at: datetime

class ProductSwitchingScoreRead(ApiResponseModel):
    """Per-product switching difficulty — spend-weighted avg + worst-case max."""
    product_id: UUID
    vendor_id: UUID
    product_name: str
    switching_difficulty_avg: Decimal  # spend-weighted avg of subscriptions (primary)
    switching_difficulty_max: Decimal  # worst subscription (compliance gate)
    subscription_count: int
    total_spend: Decimal
    dominant_pricing_model: str | None
    dominant_license_structure: str | None
    computed_at: datetime
    subscriptions: list[SubscriptionSwitchingScoreRead]

class VendorSwitchingBreakdownResponse(ApiResponseModel):
    """Full switching difficulty breakdown for one vendor across all 3 levels."""
    vendor_id: UUID
    vendor_name: str
    switching_difficulty_avg: Decimal  # = vendor_risk_scores.switching_difficulty
    switching_difficulty_max: Decimal  # = vendor_risk_scores.switching_difficulty_max
    products: list[ProductSwitchingScoreRead]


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
    dominant_pricing_model: str | None = None
    dominant_license_structure: str | None = None


# ─── Component 7: Actionable Insights ─────────────────────────────────────────

InsightType = Literal[
    "MARKET_PRICING", "OVERLAP_ALERT", "HIGH_RISK_RENEWAL",
    "EMBEDDEDNESS_ALERT", "CONCENTRATION_RISK", "GOVERNANCE_GAP", "USAGE_WASTE",
    "LICENSE_RISK"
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
    concentration_overlap_threshold: Decimal
    concentration_grey_util_threshold: Decimal
    embed_high_band: Decimal
    embed_medium_band: Decimal
    insight_rule_params: InsightRuleParams
    sw_weight_embed: Decimal
    sw_weight_time: Decimal
    sw_weight_cost: Decimal
    sw_weight_no_alternative: Decimal
    sw_weight_regulatory: Decimal
    sw_time_normaliser_days: int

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
    concentration_overlap_threshold: Decimal | None = None
    concentration_grey_util_threshold: Decimal | None = None
    embed_high_band: Decimal | None = None
    embed_medium_band: Decimal | None = None
    insight_rule_params: InsightRuleParams | None = None
    sw_weight_embed: Decimal | None = None
    sw_weight_time: Decimal | None = None
    sw_weight_cost: Decimal | None = None
    sw_weight_no_alternative: Decimal | None = None
    sw_weight_regulatory: Decimal | None = None
    sw_time_normaliser_days: int | None = Field(default=None, ge=30, le=730)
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

    @field_validator("concentration_overlap_threshold", "concentration_grey_util_threshold")
    @classmethod
    def _pct_range(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and (v < 0 or v > 100):
            raise ValueError("must be in [0, 100]")
        return v

    @field_validator("embed_high_band", "embed_medium_band")
    @classmethod
    def _band_range(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and (v < 0 or v > 12):
            raise ValueError("must be in [0, 12]")
        return v

    @field_validator(
        "sw_weight_embed", "sw_weight_time", "sw_weight_cost",
        "sw_weight_no_alternative", "sw_weight_regulatory",
    )
    @classmethod
    def _sw_weight_range(cls, v: Decimal | None) -> Decimal | None:
        if v is not None and (v < 0 or v > 1):
            raise ValueError("switching difficulty weight must be in [0.0, 1.0]")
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
    concentration_overlap_threshold: Decimal
    concentration_grey_util_threshold: Decimal
    embed_high_band: Decimal
    embed_medium_band: Decimal
    insight_rule_params: InsightRuleParams
    sw_weight_embed: Decimal
    sw_weight_time: Decimal
    sw_weight_cost: Decimal
    sw_weight_no_alternative: Decimal
    sw_weight_regulatory: Decimal
    sw_time_normaliser_days: int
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


# ─── Product Embeddedness Ratings ────────────────────────────────────────────

class ProductEmbeddednessRatingCreate(BaseModel):
    product_id: UUID
    indicator_code: str = Field(..., min_length=1, max_length=100)
    rating_code: str = Field(..., min_length=1, max_length=20)


class ProductEmbeddednessRatingUpdate(BaseModel):
    rating_code: str = Field(..., min_length=1, max_length=20)


class ProductEmbeddednessRatingRead(ReadBaseModel):
    id: UUID
    product_id: UUID
    indicator_code: str
    rating_code: str
    created_by: UUID | None
    updated_by: UUID | None
    created_at: datetime
    updated_at: datetime


# ─── Tenant Criticality Weight Overrides ─────────────────────────────────────

class TenantCriticalityWeightOverrideCreate(BaseModel):
    criticality_code: str = Field(..., min_length=1, max_length=100)
    numeric_value: Decimal = Field(..., ge=0, le=100)


class TenantCriticalityWeightOverrideUpdate(BaseModel):
    numeric_value: Decimal | None = Field(None, ge=0, le=100)


class TenantCriticalityWeightOverrideRead(ReadBaseModel):
    id: UUID
    tenant_id: UUID
    criticality_code: str
    numeric_value: Decimal
    created_by: UUID | None
    updated_by: UUID | None
    created_at: datetime
    updated_at: datetime


# ─── Subscription Embeddedness Overrides (PROCUREMENT_MANAGER) ───────────────

class SubscriptionEmbeddednessOverrideCreate(BaseModel):
    indicator_code: str = Field(..., min_length=1, max_length=100)
    rating_override: str = Field(..., min_length=1, max_length=20)


class SubscriptionEmbeddednessOverrideRead(ReadBaseModel):
    id: UUID
    subscription_id: UUID
    indicator_code: str
    rating_override: str
    created_by: UUID | None
    updated_by: UUID | None
    created_at: datetime
    updated_at: datetime


# ─── Tenant Embeddedness Weight Overrides ────────────────────────────────────

class TenantEmbeddednessWeightOverrideCreate(BaseModel):
    indicator_code: str = Field(..., min_length=1, max_length=100)
    numeric_value: Decimal = Field(..., ge=0, le=100)


class TenantEmbeddednessWeightOverrideUpdate(BaseModel):
    numeric_value: Decimal | None = Field(None, ge=0, le=100)


class TenantEmbeddednessWeightOverrideRead(ReadBaseModel):
    id: UUID
    tenant_id: UUID
    indicator_code: str
    numeric_value: Decimal
    created_by: UUID | None
    updated_by: UUID | None
    created_at: datetime
    updated_at: datetime
