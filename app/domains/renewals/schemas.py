"""Pydantic v2 schemas for Renewal Milestones, Risk Scores, Escalation Tracking."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.shared.schemas import ApiResponseModel, ReadBaseModel

from app.shared.enums import (
    AlertStatus,
    ContractStatus,
    EscalationFlag,
    MilestoneType,
    RenewalRiskLevel,
)


# ─── Milestone ──────────────────────────────────────────────────────────────


VALID_SNOOZE_DAYS = {7, 14, 30}


class MilestoneUpdate(BaseModel):
    alert_status: AlertStatus | None = None
    action_notes: str | None = None
    snooze_days: int | None = Field(
        None,
        description="Snooze duration in days. Valid: 7, 14, 30. Only used when alert_status=SNOOZED.",
    )

    @model_validator(mode="after")
    def _validate_snooze(self):
        if self.alert_status == AlertStatus.SNOOZED:
            if self.snooze_days is None:
                raise ValueError("snooze_days is required when alert_status is SNOOZED")
            if self.snooze_days not in VALID_SNOOZE_DAYS:
                raise ValueError(
                    f"snooze_days must be one of {sorted(VALID_SNOOZE_DAYS)}, got {self.snooze_days}"
                )
        return self


class MilestoneRead(ReadBaseModel):

    milestone_id: UUID
    tenant_id: UUID
    contract_id: UUID
    milestone_type: MilestoneType
    milestone_date: date
    window_days: int | None
    alert_status: AlertStatus
    assigned_to: UUID | None
    acknowledged_at: datetime | None
    acknowledged_by: UUID | None
    action_notes: str | None
    snooze_until: date | None
    created_at: datetime


class ContractSummaryRead(ReadBaseModel):
    """Lightweight contract summary embedded in milestone detail."""

    contract_id: UUID
    vendor_id: UUID
    contract_reference: str | None
    contract_status: ContractStatus
    contract_start_date: date
    contract_end_date: date
    annual_contract_value: Decimal
    currency_code: str
    auto_renewal: bool
    notice_period_days: int | None
    notice_deadline_date: date | None
    internal_owner_id: UUID | None


class MilestoneDetailRead(MilestoneRead):
    """Milestone with embedded contract summary."""

    contract: ContractSummaryRead


# ─── Risk Score ──────────────────────────────────────────────────────────────


class RiskScoreRead(ReadBaseModel):
    contract_id: UUID
    contract_reference: str | None
    vendor_id: UUID
    vendor_name: str
    vendor_logo_url: str | None = None
    contract_end_date: date
    annual_contract_value: Decimal
    currency_code: str
    days_remaining: int
    auto_renewal: bool
    notice_period_days: int | None
    notice_deadline_date: date | None

    # Score breakdown
    value_score: float = Field(description="Contract value factor (0-100)")
    urgency_score: float = Field(description="Days-to-expiry factor (0-100)")
    notice_score: float = Field(description="Auto-renewal notice proximity (0-100)")
    dependency_score: float = Field(description="Dependent users factor (0-100)")
    alternative_score: float = Field(description="Alternative availability (0-100)")
    composite_score: float = Field(description="Weighted composite (0-100)")

    risk_level: RenewalRiskLevel

    # Vendor procurement intelligence (populated from vendor cross-domain API)
    typical_discount_range_low: Decimal | None = None
    typical_discount_range_high: Decimal | None = None
    typical_annual_uplift_low: Decimal | None = None
    typical_annual_uplift_high: Decimal | None = None
    procurement_negotiation_leverage_notes: str | None = None
    discount_optimisation_flag: bool = Field(
        False, description="True when current contract discount is below vendor's typical range"
    )

    # Negotiation readiness flags (BE-2)
    has_negotiation_events: bool = Field(
        False, description="True when at least one negotiation event exists for this contract"
    )
    batna_strength: str | None = Field(
        None, description="BATNA strength category: STRONG, MODERATE, WEAK, or null if not computed"
    )

    # Product label: mid-dot joined subscription product names for executive display
    # e.g. "Bloomberg Terminal · Bloomberg Data License" or "Argus Crude Report"
    # None when contract has no active subscriptions (fall back to contract_reference)
    product_label: str | None = None

    # Vendor risk score context (Phase 4 — from vendor_risk_scores, null if not yet computed)
    vendor_quadrant: str | None = Field(
        None, description="Quadrant position: STRATEGIC_LOCKIN | REPLACEABLE_CRITICAL | LOW_PRIORITY | NON_CRITICAL"
    )
    vendor_business_criticality: Decimal | None = Field(
        None, description="0–100 weighted criticality score from taxonomy_criticalities"
    )
    vendor_embeddedness_rollup: Decimal | None = Field(
        None, description="0–12 weighted embeddedness score across tenant subscriptions"
    )
    vendor_final_risk_score: Decimal | None = Field(
        None, description="0–100 composite vendor risk score"
    )
    vendor_switching_difficulty: Decimal | None = Field(
        None, description="0–100 vendor switching difficulty (spend-weighted avg across products)"
    )
    no_easy_exit: bool = Field(
        False,
        description=(
            "True when (switching_difficulty_max ≥ 75 OR specialty license structure) "
            "AND auto-renewal active AND notice/expiry ≤ 60 days. "
            "Specialty licenses: REDISTRIBUTION_LICENSE, MACHINE_READABLE_LICENSE, BENCHMARK_LICENSE."
        ),
    )

    # Taxonomy context — subscription-level aggregates for this contract
    pricing_models: list[str] = Field(
        default_factory=list, description="Distinct subscription-level pricing model values"
    )
    license_structures: list[str] = Field(
        default_factory=list, description="Distinct subscription-level license structure values"
    )
    has_specialty_license: bool = Field(
        False, description="True when any subscription license structure is a specialty license"
    )


# ─── Upcoming Contracts ─────────────────────────────────────────────────────


class UpcomingContractRead(ReadBaseModel):
    contract_id: UUID
    contract_reference: str | None
    vendor_id: UUID
    vendor_name: str
    contract_status: ContractStatus
    contract_end_date: date
    days_remaining: int
    annual_contract_value: Decimal
    currency_code: str
    auto_renewal: bool
    notice_period_days: int | None
    notice_deadline_date: date | None
    internal_owner_id: UUID | None
    total_subscriptions: int
    total_users: int
    pricing_models: list[str] = Field(default_factory=list)
    license_structures: list[str] = Field(default_factory=list)


# ─── Calendar Contracts ─────────────────────────────────────────────────────


class CalendarContractRead(ReadBaseModel):
    contract_id: UUID
    contract_reference: str | None
    vendor_id: UUID
    vendor_name: str
    contract_status: ContractStatus
    contract_end_date: date
    days_remaining: int
    annual_contract_value: Decimal
    currency_code: str
    auto_renewal: bool
    notice_period_days: int | None
    notice_deadline_date: date | None
    total_subscriptions: int
    total_users: int
    risk_level: RenewalRiskLevel
    pricing_models: list[str] = Field(default_factory=list)
    license_structures: list[str] = Field(default_factory=list)


# ─── Escalation Tracking ────────────────────────────────────────────────────


class EscalationTrackingRead(ReadBaseModel):
    contract_id: UUID
    contract_reference: str | None
    vendor_id: UUID
    vendor_name: str
    annual_contract_value: Decimal
    currency_code: str
    contract_end_date: date
    renewal_count: int
    avg_escalation_pct: Decimal | None
    max_escalation_pct: Decimal | None
    escalation_flag: EscalationFlag
    pricing_model: str | None = None


# ─── Compute Response ───────────────────────────────────────────────────────


class ComputeResponse(ApiResponseModel):
    milestones_created: int
    contracts_processed: int
