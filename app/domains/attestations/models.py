"""AttestationCampaign and AttestationResponse models (Phase 9A).

Vendor Scoping Decision (Phase 4 — Vendors Consumer Enhancement):
    Adding vendor_id to attestation models was considered and REJECTED.
    Attestations are subscription-centric: campaigns target specific subscriptions
    (via target_subscriptions UUID array), and responses are keyed by subscription_id.
    Vendor context is already reachable via subscription → product → vendor, and the
    AttestationResponse.subscription_product_name hybrid property already surfaces
    product-level detail. A vendor_id FK here would be redundant denormalization with
    no clear query benefit — campaigns never target "all subscriptions for vendor X",
    they target explicit subscription lists.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import (
    AccessFrequency,
    AttestationCampaignStatus,
    AttestationCampaignType,
    CriticalityAssessment,
    RenewalRecommendation,
)
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid, utcnow


class AttestationCampaign(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """A campaign asking business users to attest their subscription usage.

    Campaigns collect structured feedback from users about how much they use
    specific subscriptions, enabling data-driven renewal and rationalisation decisions.
    target_subscriptions and target_business_units are stored as JSONB-backed
    UUID arrays for portability.
    """
    __tablename__ = "attestation_campaigns"

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    campaign_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    campaign_type: Mapped[AttestationCampaignType] = mapped_column(
        nullable=False,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    target_subscriptions: Mapped[list[str]] = mapped_column(
        ARRAY(String(36)), nullable=False, default=list,
    )
    target_business_units: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(36)), nullable=True,
    )
    due_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    status: Mapped[AttestationCampaignStatus] = mapped_column(
        nullable=False, default=AttestationCampaignStatus.DRAFT,
    )
    response_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    total_recipients: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0,
    )
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # Phase 3: timestamp set when campaign transitions DRAFT → ACTIVE
    # Used as period_start for usage records created on campaign close.
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    # p19: audit field (created_by already present; add updated_by only)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    creator: Mapped["UserAccount"] = relationship(  # noqa: F821
        foreign_keys=[created_by], lazy="selectin",
    )
    responses: Mapped[list["AttestationResponse"]] = relationship(
        back_populates="campaign", lazy="selectin",
    )

    @hybrid_property
    def creator_name(self) -> str | None:
        """Denormalized creator full name."""
        return self.creator.full_name if self.creator else None

    @hybrid_property
    def response_rate_pct(self) -> float | None:
        """Response rate as a percentage."""
        if self.total_recipients and self.total_recipients > 0:
            return round((self.response_count / self.total_recipients) * 100, 1)
        return None


class AttestationResponse(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """A single business user's attestation for a subscription in a campaign."""
    __tablename__ = "attestation_responses"

    response_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("attestation_campaigns.campaign_id"), nullable=False, index=True,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=False, index=True,
    )
    respondent_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    usage_frequency: Mapped[AccessFrequency] = mapped_column(
        nullable=False,
    )
    criticality_assessment: Mapped[CriticalityAssessment] = mapped_column(
        nullable=False,
    )
    renewal_recommendation: Mapped[RenewalRecommendation | None] = mapped_column(
        nullable=True,
    )
    comments: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    responded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    # Phase 4: overlap/substitution signals
    alternative_product_ids: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(36)), nullable=True,
    )
    would_notice_if_removed: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    campaign: Mapped["AttestationCampaign"] = relationship(
        back_populates="responses", lazy="selectin",
    )
    respondent: Mapped["UserAccount"] = relationship(  # noqa: F821
        foreign_keys=[respondent_id], lazy="selectin",
    )
    subscription: Mapped["Subscription"] = relationship(lazy="selectin")  # noqa: F821

    @hybrid_property
    def respondent_name(self) -> str | None:
        """Denormalized respondent full name."""
        return self.respondent.full_name if self.respondent else None

    @hybrid_property
    def subscription_product_name(self) -> str | None:
        """Denormalized product name via subscription."""
        if self.subscription and self.subscription.product:
            return self.subscription.product.product_name
        return None


class AttestationCampaignRecipient(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """Tracks exactly who was invited to a campaign, whether emailed, and whether responded.

    Enables "who hasn't responded yet?" queries and provides a complete audit trail
    of campaign participation.
    """
    __tablename__ = "attestation_campaign_recipients"

    recipient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("attestation_campaigns.campaign_id"), nullable=False, index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscription_user_assignments.assignment_id"), nullable=False,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=False,
    )
    email_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    campaign: Mapped["AttestationCampaign"] = relationship(
        foreign_keys=[campaign_id], lazy="selectin",
    )
    user: Mapped["UserAccount"] = relationship(  # noqa: F821
        foreign_keys=[user_id], lazy="selectin",
    )
    subscription: Mapped["Subscription"] = relationship(lazy="selectin")  # noqa: F821
