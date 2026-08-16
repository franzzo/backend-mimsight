"""Pydantic v2 schemas for OptimisationScenario and ScenarioAction."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.shared.schemas import ApiResponseModel, ReadBaseModel

from app.shared.enums import (
    ActionStatus,
    ImplementationRisk,
    SavingsConfidence,
    ScenarioActionType,
    ScenarioStatus,
    ScenarioType,
)


# ─── Scenario ──────────────────────────────────────────────────────────────


class ScenarioCreate(BaseModel):
    scenario_name: str = Field(..., min_length=1, max_length=255)
    scenario_type: ScenarioType
    scenario_description: str | None = None
    savings_confidence: SavingsConfidence = SavingsConfidence.INDICATIVE
    implementation_risk: ImplementationRisk | None = None
    implementation_notes: str | None = None


class ScenarioUpdate(BaseModel):
    scenario_name: str | None = Field(None, min_length=1, max_length=255)
    scenario_description: str | None = None
    savings_confidence: SavingsConfidence | None = None
    implementation_risk: ImplementationRisk | None = None
    implementation_notes: str | None = None


class ScenarioStatusUpdate(BaseModel):
    new_status: ScenarioStatus


class SubmitForReviewRequest(BaseModel):
    notes: str | None = None


class SubmitForReviewRead(BaseModel):
    """Response from the atomic submit-for-review endpoint."""
    scenario_id: UUID
    scenario_status: ScenarioStatus
    approval_request_id: UUID


class ScenarioRead(ReadBaseModel):
    scenario_id: UUID
    tenant_id: UUID
    scenario_name: str
    scenario_description: str | None
    scenario_status: ScenarioStatus
    scenario_type: ScenarioType
    created_by: UUID
    created_by_name: str | None
    current_annual_cost: Decimal
    projected_annual_cost: Decimal
    estimated_annual_savings: Decimal
    year1_switching_cost_estimate: Decimal | None = Field(
        None,
        description="One-time switching cost estimate for SUBSTITUTE actions (sum across vendors)",
    )
    year1_net_savings_estimate: Decimal | None = Field(
        None,
        description="Year 1 net = estimated_annual_savings - year1_switching_cost_estimate",
    )
    # currency_code is the reporting_currency these monetary totals are denominated in.
    # Populated by _recompute_scenario_totals; null for scenarios with no actions yet.
    currency_code: str | None
    savings_confidence: SavingsConfidence
    implementation_risk: ImplementationRisk | None
    implementation_notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── ScenarioAction ────────────────────────────────────────────────────────


class ScenarioActionCreate(BaseModel):
    action_type: ScenarioActionType
    subscription_id: UUID
    current_cost: Decimal = Field(..., ge=Decimal("0"))
    proposed_cost: Decimal = Field(..., ge=Decimal("0"))
    currency_code: str | None = None
    current_seats: int | None = Field(None, ge=0)
    proposed_seats: int | None = Field(None, ge=0)
    substitute_product_id: UUID | None = None
    coverage_gap_notes: str | None = None
    affected_users_count: int | None = Field(None, ge=0)
    affected_business_unit_id: UUID | None = None
    action_notes: str | None = None
    # Session 02: CONSOLIDATE_VENDOR target
    target_vendor_id: UUID | None = None
    target_subscription_id: UUID | None = None
    # p132: negotiation target for RENEGOTIATE_PRICE actions (not user-supplied for snapshots)
    proposed_pricing_model: str | None = None
    proposed_license_structure: str | None = None

    @model_validator(mode="after")
    def consolidate_vendor_requires_target(self) -> "ScenarioActionCreate":
        if (
            self.action_type == ScenarioActionType.CONSOLIDATE_VENDOR
            and self.target_vendor_id is None
        ):
            raise ValueError(
                "target_vendor_id is required for CONSOLIDATE_VENDOR actions"
            )
        return self


class ScenarioActionUpdate(BaseModel):
    action_type: ScenarioActionType | None = None
    current_cost: Decimal | None = Field(None, ge=Decimal("0"))
    proposed_cost: Decimal | None = Field(None, ge=Decimal("0"))
    current_seats: int | None = Field(None, ge=0)
    proposed_seats: int | None = Field(None, ge=0)
    substitute_product_id: UUID | None = None
    coverage_gap_notes: str | None = None
    affected_users_count: int | None = Field(None, ge=0)
    affected_business_unit_id: UUID | None = None
    action_notes: str | None = None
    # Session 02: CONSOLIDATE_VENDOR target
    target_vendor_id: UUID | None = None
    target_subscription_id: UUID | None = None
    # Phase 9A: implementation tracking
    action_status: ActionStatus | None = None
    implemented_date: date | None = None
    implemented_by: UUID | None = None
    # p132: negotiation target for RENEGOTIATE_PRICE actions
    proposed_pricing_model: str | None = None
    proposed_license_structure: str | None = None


class ScenarioActionRead(ReadBaseModel):
    action_id: UUID
    scenario_id: UUID
    tenant_id: UUID
    action_type: ScenarioActionType
    subscription_id: UUID
    contract_id: UUID
    product_name: str
    vendor_name: str
    vendor_id: UUID
    current_cost: Decimal
    proposed_cost: Decimal
    savings_amount: Decimal
    current_seats: int | None
    proposed_seats: int | None
    substitute_product_id: UUID | None
    coverage_gap_notes: str | None
    affected_users_count: int | None
    affected_business_unit_id: UUID | None
    action_notes: str | None
    created_at: datetime
    updated_at: datetime
    # Session 02: CONSOLIDATE_VENDOR target
    target_vendor_id: UUID | None
    target_vendor_name: str | None
    target_subscription_id: UUID | None
    # Phase 9A: implementation tracking & ROI
    action_status: ActionStatus
    implemented_date: date | None
    implemented_by: UUID | None
    implementer_name: str | None
    actual_savings: Decimal | None
    variance_notes: str | None
    # p132: snapshot + proposal fields
    pricing_model: str | None = None
    license_structure: str | None = None
    proposed_pricing_model: str | None = None
    proposed_license_structure: str | None = None


# ─── Phase 9A: Actual Savings Update ───────────────────────────────────────


class ActualSavingsUpdate(BaseModel):
    """Record post-implementation actual savings for a scenario action."""
    actual_savings: Decimal = Field(..., description="Actual savings achieved (negative = cost increase)")
    variance_notes: str | None = Field(None, description="Explanation if actual differs from estimated")
    action_status: ActionStatus = Field(ActionStatus.COMPLETED, description="Updated action status")
    implemented_date: date | None = None
    implemented_by: UUID | None = None


# ─── Phase 9A: ROI Dashboard & Savings Variance ────────────────────────────


class ActionROISummary(ApiResponseModel):
    """ROI summary for a single action within the dashboard."""
    action_id: UUID
    scenario_id: UUID
    scenario_name: str
    action_type: str
    subscription_id: UUID
    estimated_savings: Decimal
    actual_savings: Decimal | None
    variance: Decimal | None  # actual - estimated
    variance_pct: Decimal | None  # (actual - estimated) / estimated * 100
    action_status: str
    implemented_date: date | None
    variance_notes: str | None


class ROISavingsMonth(ApiResponseModel):
    """Aggregated savings for a single calendar month."""
    month: str  # ISO format: "YYYY-MM"
    estimated_savings: Decimal
    actual_savings: Decimal
    cumulative_estimated: Decimal
    cumulative_actual: Decimal
    is_projection: bool = False


class ROITopScenario(ApiResponseModel):
    """Savings summary for a single scenario, for the Top Performers list."""
    scenario_id: UUID
    scenario_name: str
    estimated_annual_savings: Decimal
    actual_savings_total: Decimal
    actions_implemented: int
    actions_total: int


class ROIHighVarianceEntry(ApiResponseModel):
    """A single action where actual vs. estimated savings diverge significantly."""
    action_id: UUID
    scenario_id: UUID
    scenario_name: str
    action_type: str
    product_name: str
    estimated_savings: Decimal
    actual_savings: Decimal
    variance: Decimal
    variance_pct: Decimal
    variance_notes: str | None


class SavingsPipelineStage(ApiResponseModel):
    """One stage of the 5-stage savings pipeline funnel."""
    stage: str      # "identified" | "modelled" | "under_review" | "approved" | "realised"
    label: str      # human-readable label
    amount: Decimal
    count: int


class RealisedByType(ApiResponseModel):
    """Actual savings breakdown by scenario_type."""
    scenario_type: str
    label: str
    amount: Decimal


class QuarterlyProjection(ApiResponseModel):
    """Projected savings per calendar quarter from APPROVED / UNDER_REVIEW scenarios."""
    quarter: str        # e.g. "Q1 2026"
    estimated_savings: Decimal
    scenario_count: int


class ActionsNeededItem(ApiResponseModel):
    """Scenario surfaced in the 'Actions needed' panel."""
    scenario_id: UUID
    scenario_name: str
    scenario_status: str
    estimated_annual_savings: Decimal
    prompt: str         # short human-readable action text


class ROIDashboardRead(ApiResponseModel):
    """Estimated vs. actual savings across all implemented scenarios."""
    reporting_currency: str
    total_estimated_savings: Decimal
    total_actual_savings: Decimal
    overall_variance_pct: Decimal | None
    forecast_accuracy_pct: Decimal | None
    scenarios_implemented_count: int
    active_scenarios_count: int
    total_scenarios_count: int
    actions_completed_count: int
    savings_by_month: list[ROISavingsMonth]
    top_performing_scenarios: list[ROITopScenario]
    high_variance_entries: list[ROIHighVarianceEntry]
    # Pipeline funnel
    pipeline_funnel: list[SavingsPipelineStage]
    # Savings goal progress (goal = total identified opportunity)
    savings_goal_target: Decimal
    savings_goal_pct: Decimal | None
    # Realised-by-type breakdown
    realised_by_type: list[RealisedByType]
    # Quarterly projection
    quarterly_projection: list[QuarterlyProjection]
    # Actions needed
    actions_needed: list[ActionsNeededItem]
    # Amber callout threshold
    pending_approval_total: Decimal


class SavingsVarianceRead(ApiResponseModel):
    """Per-action savings variance report for a single scenario."""
    reporting_currency: str
    scenario_id: UUID
    scenario_name: str
    estimated_annual_savings: Decimal
    actual_annual_savings: Decimal | None
    variance: Decimal | None
    actions: list[ActionROISummary]


# ─── Scenarios Dashboard KPI Summary ───────────────────────────────────────


class ScenarioKPISummary(ApiResponseModel):
    """Aggregated KPI totals for the scenarios dashboard header cards.

    Computed server-side via a single SQL aggregation query.
    All monetary fields are in reporting_currency.
    Never derived from a paginated list — no limit/offset involved.
    """
    reporting_currency: str
    is_mixed_currency: bool
    active_count: int
    total_savings: Decimal
    approved_savings: Decimal
    implemented_savings: Decimal
    under_review_savings: Decimal


# ─── Vendor Risk Context ────────────────────────────────────────────────────


class VendorRiskContext(ReadBaseModel):
    vendor_id: UUID
    vendor_name: str
    switching_difficulty: Decimal
    business_criticality: Decimal
    embeddedness_rollup: Decimal
    quadrant: str
    risk_level: str


# ─── Detail Schema ─────────────────────────────────────────────────────────


class ScenarioDetailRead(ScenarioRead):
    """Scenario with embedded actions."""

    actions: list[ScenarioActionRead] = []
    total_action_count: int | None = None
    visible_action_count: int | None = None
    totals_scope: str = "full"
    vendor_risk_context: list[VendorRiskContext] = []


# ─── Suggestions & Opportunity ─────────────────────────────────────────────


class ScenarioSuggestion(ApiResponseModel):
    action_type: ScenarioActionType
    subscription_id: UUID
    product_name: str
    vendor_name: str
    vendor_id: UUID | None = None
    # Optional: may be None when the underlying subscription's fee isn't itemized.
    annual_cost: Decimal | None
    estimated_savings: Decimal
    reason: str
    coverage_gap_risk: str | None = None
    savings_confidence: str | None = None
    # Session 02: pre-populated for CONSOLIDATE_VENDOR suggestions from overlap engine
    target_vendor_id: UUID | None = None
    target_vendor_name: str | None = None


# ─── Phase 4: TCO Analysis ──────────────────────────────────────────────────


class TCOYearBreakdown(BaseModel):
    """TCO breakdown for a single year."""

    year: int
    subscription_cost_savings: Decimal
    switchover_costs: Decimal
    parallel_running_costs: Decimal
    retraining_costs: Decimal
    switching_cost_component: Decimal = Decimal("0")
    vendor_uplift_cost: Decimal = Decimal("0")
    discount_adjustment: Decimal = Decimal("0")
    net_savings: Decimal


class TCOTransitionRisk(BaseModel):
    """Transition risk assessment for a scenario action."""

    action_id: UUID
    action_type: str
    product_criticality: str | None = None
    risk_level: str = "LOW"
    risk_notes: str | None = None


class TCOVendorIntel(BaseModel):
    """Vendor procurement intel surfaced in TCO output."""

    vendor_id: UUID | None = None
    vendor_name: str | None = None
    relationship_score: int | None = None
    typical_discount_range_low: Decimal | None = None
    typical_discount_range_high: Decimal | None = None
    typical_annual_uplift_low: Decimal | None = None
    typical_annual_uplift_high: Decimal | None = None
    # Vendor risk score context (Phase 4)
    vendor_quadrant: str | None = None
    business_criticality: Decimal | None = None
    embeddedness_rollup: Decimal | None = None
    vendor_risk_score: Decimal | None = None


class TCOHeuristicRates(BaseModel):
    """Estimation methodology rates used in TCO calculations.

    Exposed so the frontend can display a footnote disclosing that cost
    estimates are heuristic-based, not exact quotes.
    """

    retraining_pct: Decimal
    """Retraining cost as a fraction of total switchover cost (e.g. 0.10 = 10%)."""

    expansion_premium_pct: Decimal
    """Expansion cost premium as a fraction of target subscription annual cost (e.g. 0.15 = 15%)."""



class ScenarioTCORead(ApiResponseModel):
    """Total Cost of Ownership analysis for a scenario."""

    reporting_currency: str
    scenario_id: UUID
    scenario_name: str
    year_breakdowns: list[TCOYearBreakdown] = []
    breakeven_month: int | None
    total_3year_savings: Decimal
    total_switchover_costs: Decimal
    total_switching_cost_component: Decimal = Decimal("0")
    transition_risks: list[TCOTransitionRisk] = []
    target_vendor_intel: TCOVendorIntel | None = None
    heuristic_rates: TCOHeuristicRates | None = None
