"""Pydantic v2 schemas for AttestationCampaign and AttestationResponse (Phase 9A)."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.shared.schemas import ApiResponseModel, ReadBaseModel
from app.shared.enums import (
    AccessFrequency,
    AttestationCampaignStatus,
    AttestationCampaignType,
    CriticalityAssessment,
    RenewalRecommendation,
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
    creator_name: str
    target_subscriptions: list[str]  # UUID strings from ARRAY column
    target_business_units: list[str] | None
    due_date: date
    status: AttestationCampaignStatus
    response_count: int
    total_recipients: int
    response_rate_pct: float | None
    divergence_alert_count: int
    notes: str | None
    created_at: datetime
    updated_at: datetime


# ─── AttestationResponse ─────────────────────────────────────────────────────


class AttestationResponseCreate(BaseModel):
    subscription_id: UUID
    usage_frequency: AccessFrequency
    criticality_assessment: CriticalityAssessment
    renewal_recommendation: RenewalRecommendation | None = None
    comments: str | None = None
    alternative_product_ids: list[UUID] | None = None
    would_notice_if_removed: bool | None = None


class AttestationResponseRead(ReadBaseModel):
    response_id: UUID
    campaign_id: UUID
    tenant_id: UUID
    subscription_id: UUID
    subscription_product_name: str
    respondent_id: UUID
    respondent_name: str
    usage_frequency: AccessFrequency
    criticality_assessment: CriticalityAssessment
    renewal_recommendation: RenewalRecommendation | None
    comments: str | None
    alternative_product_ids: list[str] | None
    would_notice_if_removed: bool | None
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
    mission_critical: int = 0
    important: int = 0
    nice_to_have: int = 0
    not_needed: int = 0


class AttestationRecommendationBreakdown(ApiResponseModel):
    """Count of responses per renewal recommendation."""
    renew: int = 0
    renegotiate: int = 0
    cancel: int = 0
    unsure: int = 0


class CriticalityDivergenceAlert(ApiResponseModel):
    """Single subscription where user-attested criticality contradicts portfolio_insights business_criticality."""
    subscription_id: UUID
    vendor_id: UUID
    product_name: str | None = None
    vendor_name: str | None = None
    user_dominant_criticality: str
    platform_business_criticality: float
    platform_quadrant: str | None
    divergence_points: float
    divergence_severity: str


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
    usage_frequency_breakdown: AttestationFrequencyBreakdown
    criticality_breakdown: AttestationCriticalityBreakdown
    recommendation_breakdown: AttestationRecommendationBreakdown
    criticality_divergence_alerts: list[CriticalityDivergenceAlert] = Field(default_factory=list)
    responses: list[AttestationResponseRead]


# ─── Attestation Signal ───────────────────────────────────────────────────────


class AttestationSignalRead(ApiResponseModel):
    """Latest attestation signal for a subscription."""
    subscription_id: UUID
    latest_campaign_id: UUID | None
    latest_campaign_name: str | None
    last_updated: datetime | None
    dominant_usage_frequency: str | None
    dominant_criticality: str | None
    dominant_recommendation: str | None
    response_count: int  # across all campaigns


# ─── Alternative Product Signals (Phase 4) ───────────────────────────────────


class AlternativeProductSignal(ApiResponseModel):
    """A product substitutability signal derived from attestation responses."""
    product_id: UUID
    product_name: str | None
    alternative_product_id: UUID
    alternative_product_name: str | None
    mention_count: int
    respondent_count: int
    mention_pct: Decimal


# ─── Campaign Recipients (Phase 1) ───────────────────────────────────────────


class CampaignRecipient(BaseModel):
    """One resolved recipient: a (user, subscription) pair from SubscriptionUserAssignment."""
    user_email: str
    user_name: str | None = None
    user_identifier: str
    assignment_id: UUID
    subscription_id: UUID
    subscription_product_name: str | None = None
    business_unit_id: UUID | None = None


class ProvisioningResult(ApiResponseModel):
    """Result of auto-provisioning DATA_USER accounts during campaign activation."""
    created_count: int
    linked_count: int
    already_active_count: int
    total: int
    provisioned_user_ids: list[UUID]


class CampaignRecipientsRead(ApiResponseModel):
    """Resolved recipients for a campaign (preview or post-activation)."""
    campaign_id: UUID
    total_recipients: int
    recipients: list[CampaignRecipient]


# ─── My Surveys (Phase 2) ─────────────────────────────────────────────────────


class MySurveySubscription(ApiResponseModel):
    """Per-subscription progress item within a survey."""
    subscription_id: UUID
    product_name: str | None
    vendor_name: str | None
    responded: bool
    responded_at: datetime | None


class MySurveyRead(ApiResponseModel):
    """A survey campaign as seen by the DATA_USER recipient."""
    campaign_id: UUID
    campaign_name: str
    campaign_type: str
    due_date: date
    status: str
    subscriptions: list[MySurveySubscription]
    total_subscriptions: int
    completed_subscriptions: int


# ─── Recipient Tracking (Phase 2) ─────────────────────────────────────────────


class RecipientTrackingEntry(ApiResponseModel):
    """Per-recipient status row for campaign management tracking."""
    recipient_id: UUID
    user_id: UUID
    user_name: str | None
    user_email: str | None
    subscription_id: UUID
    subscription_product_name: str | None
    email_sent_at: datetime | None
    responded_at: datetime | None


class RecipientTrackingRead(ApiResponseModel):
    """Full recipient tracking summary for a campaign."""
    campaign_id: UUID
    total_recipients: int
    responded_count: int
    response_rate_pct: Decimal | None
    recipients: list[RecipientTrackingEntry]


# ─── Response Update (Phase 4) ────────────────────────────────────────────────


class AttestationResponseUpdate(BaseModel):
    """Partial update for an existing AttestationResponse (original respondent only)."""
    usage_frequency: AccessFrequency | None = None
    criticality_assessment: CriticalityAssessment | None = None
    renewal_recommendation: RenewalRecommendation | None = None
    comments: str | None = None
    alternative_product_ids: list[UUID] | None = None
    would_notice_if_removed: bool | None = None


# ─── Cancel Signals (Phase 5) ────────────────────────────────────────────────


class CancelSignal(ApiResponseModel):
    """A subscription where ≥70% of attestation respondents recommend cancellation."""
    subscription_id: UUID
    product_name: str | None
    vendor_name: str | None
    vendor_id: UUID | None
    annual_cost: Decimal | None
    cancel_count: int
    total_responses: int
    cancel_pct: Decimal
    dominant_criticality: str
