"""Pydantic v2 schemas for AttestationCampaign and AttestationResponse (Phase 9A)."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.shared.schemas import ApiResponseModel, ReadBaseModel
from app.shared.enums import (
    AccessFrequency,
    AttestationCampaignStatus,
    AttestationCampaignType,
    CriticalityAssessment,
)


# ─── AttestationCampaign ─────────────────────────────────────────────────────


class AttestationCampaignCreate(BaseModel):
    campaign_name: str = Field(..., min_length=1, max_length=255)
    campaign_type: AttestationCampaignType
    target_subscriptions: list[UUID] = Field(
        default_factory=list,
        description="Subscription IDs to include in this campaign",
    )
    target_business_units: list[UUID] | None = Field(
        None,
        description="BU IDs to survey; null = all BUs",
    )
    due_date: date
    total_recipients: int = Field(0, ge=0)
    notes: str | None = None


class AttestationCampaignUpdate(BaseModel):
    campaign_name: str | None = Field(None, min_length=1, max_length=255)
    status: AttestationCampaignStatus | None = None
    due_date: date | None = None
    notes: str | None = None


class AttestationCampaignRead(ReadBaseModel):
    campaign_id: UUID
    tenant_id: UUID
    campaign_name: str
    campaign_type: AttestationCampaignType
    created_by: UUID
    creator_name: str | None
    target_subscriptions: list[str]  # UUID strings from ARRAY column
    target_business_units: list[str] | None
    due_date: date
    status: AttestationCampaignStatus
    response_count: int
    total_recipients: int
    response_rate_pct: float | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── AttestationResponse ─────────────────────────────────────────────────────


class AttestationResponseCreate(BaseModel):
    subscription_id: UUID
    usage_frequency: AccessFrequency
    criticality_assessment: CriticalityAssessment
    would_recommend_renewal: bool | None = None
    comments: str | None = None


class AttestationResponseRead(ReadBaseModel):
    response_id: UUID
    campaign_id: UUID
    tenant_id: UUID
    subscription_id: UUID
    subscription_product_name: str | None
    respondent_id: UUID
    respondent_name: str | None
    usage_frequency: AccessFrequency
    criticality_assessment: CriticalityAssessment
    would_recommend_renewal: bool | None
    comments: str | None
    responded_at: datetime


# ─── Campaign Summary ─────────────────────────────────────────────────────────


class AttestationFrequencyBreakdown(ApiResponseModel):
    """Count of responses per usage frequency value."""
    daily: int = 0
    weekly: int = 0
    monthly: int = 0
    rarely: int = 0
    never: int = 0


class AttestationCriticalityBreakdown(ApiResponseModel):
    """Count of responses per criticality assessment."""
    yes_no_alternative: int = 0
    partially_have_alternatives: int = 0
    no_could_do_without: int = 0


class AttestationCampaignSummaryRead(ApiResponseModel):
    """Aggregated summary of a campaign's responses."""
    campaign_id: UUID
    campaign_name: str
    campaign_type: str
    status: str
    due_date: date
    response_count: int
    total_recipients: int
    response_rate_pct: float | None
    recommend_renewal_pct: float | None  # % who would recommend renewal
    usage_frequency_breakdown: AttestationFrequencyBreakdown
    criticality_breakdown: AttestationCriticalityBreakdown
    responses: list[AttestationResponseRead]


# ─── Attestation Signal ───────────────────────────────────────────────────────


class AttestationSignalRead(ApiResponseModel):
    """Latest attestation signal for a subscription."""
    subscription_id: UUID
    latest_campaign_id: UUID | None
    latest_campaign_name: str | None
    responded_at: datetime | None
    usage_frequency: str | None
    is_critical: str | None
    would_recommend_renewal: bool | None
    response_count_total: int  # across all campaigns
