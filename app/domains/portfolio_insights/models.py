"""Portfolio Insights — ORM models.

Tables:
  Platform-scope:
    - ScoringPreset, ProductEmbeddednessProfile, ProductEmbeddednessRating
  Tenant-scope (RLS):
    - TenantScoringConfig, TenantScoringConfigHistory,
      TenantSubscriptionEmbeddedness, TenantEmbeddednessSubscriptionOverride,
      TenantEmbeddednessWeightOverride, TenantCriticalityWeightOverride,
      VendorRiskScore, ActionableInsight,
      SubscriptionSwitchingScore, ProductSwitchingScore
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid, utcnow

if TYPE_CHECKING:
    from app.domains.vendors.models import VendorProduct
    from app.domains.contracts.models import Subscription


# ─── Platform-scope: ScoringPreset ────────────────────────────────────────────

class ScoringPreset(TimestampMixin, Base):
    __tablename__ = "scoring_presets"
    __table_args__ = (
        CheckConstraint(
            "w_renewal + w_concentration + w_overlap + w_pricing + w_usage + w_governance = 1.000",
            name="ck_scoring_presets_weights_sum",
        ),
        CheckConstraint(
            "ew_cost + ew_seat_count + ew_criticality = 1.000",
            name="ck_scoring_presets_embed_weights_sum",
        ),
        CheckConstraint(
            "insight_cooldown_days BETWEEN 1 AND 90",
            name="ck_scoring_presets_cooldown",
        ),
        CheckConstraint(
            "concentration_overlap_threshold BETWEEN 0 AND 100",
            name="ck_scoring_presets_overlap_threshold",
        ),
        CheckConstraint(
            "concentration_grey_util_threshold BETWEEN 0 AND 100",
            name="ck_scoring_presets_grey_util_threshold",
        ),
        CheckConstraint(
            "embed_high_band BETWEEN 0 AND 12",
            name="ck_scoring_presets_embed_high_band",
        ),
        CheckConstraint(
            "embed_medium_band BETWEEN 0 AND 12",
            name="ck_scoring_presets_embed_medium_band",
        ),
        CheckConstraint(
            "embed_high_band > embed_medium_band",
            name="ck_scoring_presets_embed_band_order",
        ),
        CheckConstraint(
            "sw_weight_embed + sw_weight_time + sw_weight_cost "
            "+ sw_weight_no_alternative + sw_weight_regulatory = 1.000",
            name="ck_scoring_presets_sw_weights_sum",
        ),
        CheckConstraint(
            "sw_time_normaliser_days BETWEEN 30 AND 730",
            name="ck_scoring_presets_sw_normaliser",
        ),
    )

    preset_code: Mapped[str] = mapped_column(String(50), primary_key=True)
    preset_label: Mapped[str] = mapped_column(String(100), nullable=False)
    preset_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    w_renewal: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_concentration: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_overlap: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_pricing: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_usage: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_governance: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    threshold_high: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    threshold_moderate: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    criticality_cutoff: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    switching_cutoff: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    ew_cost: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    ew_seat_count: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    ew_criticality: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    insight_cooldown_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    concentration_overlap_threshold: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False, default=Decimal("40.0"))
    concentration_grey_util_threshold: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False, default=Decimal("30.0"))
    embed_high_band: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False, default=Decimal("9.0"))
    embed_medium_band: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False, default=Decimal("6.0"))
    insight_rule_params: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    sw_weight_embed: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("0.450"))
    sw_weight_time: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("0.200"))
    sw_weight_cost: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("0.200"))
    sw_weight_no_alternative: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("0.100"))
    sw_weight_regulatory: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False, default=Decimal("0.050"))
    sw_time_normaliser_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


# ─── Tenant-scope: TenantScoringConfig ────────────────────────────────────────

class TenantScoringConfig(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "tenant_scoring_configs"
    __table_args__ = (
        CheckConstraint(
            "w_renewal + w_concentration + w_overlap + w_pricing + w_usage + w_governance = 1.000",
            name="ck_tenant_scoring_weights_sum",
        ),
        CheckConstraint(
            "ew_cost + ew_seat_count + ew_criticality = 1.000",
            name="ck_tenant_scoring_embed_weights_sum",
        ),
        CheckConstraint(
            "insight_cooldown_days BETWEEN 1 AND 90",
            name="ck_tenant_scoring_cooldown",
        ),
        CheckConstraint(
            "concentration_overlap_threshold BETWEEN 0 AND 100",
            name="ck_tenant_scoring_overlap_threshold",
        ),
        CheckConstraint(
            "concentration_grey_util_threshold BETWEEN 0 AND 100",
            name="ck_tenant_scoring_grey_util_threshold",
        ),
        CheckConstraint(
            "embed_high_band BETWEEN 0 AND 12",
            name="ck_tenant_scoring_embed_high_band",
        ),
        CheckConstraint(
            "embed_medium_band BETWEEN 0 AND 12",
            name="ck_tenant_scoring_embed_medium_band",
        ),
        CheckConstraint(
            "embed_high_band > embed_medium_band",
            name="ck_tenant_scoring_embed_band_order",
        ),
        CheckConstraint(
            "sw_weight_embed + sw_weight_time + sw_weight_cost "
            "+ sw_weight_no_alternative + sw_weight_regulatory = 1.000",
            name="ck_tenant_scoring_sw_weights_sum",
        ),
        CheckConstraint(
            "sw_time_normaliser_days BETWEEN 30 AND 730",
            name="ck_tenant_scoring_sw_normaliser",
        ),
    )

    # Override mixin: tenant_id is the PK (one config row per tenant)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("tenants.tenant_id"), primary_key=True,
    )
    preset_code: Mapped[str] = mapped_column(
        String(50), ForeignKey("scoring_presets.preset_code", ondelete="RESTRICT"), nullable=False,
    )
    w_renewal: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_concentration: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_overlap: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_pricing: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_usage: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    w_governance: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    threshold_high: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    threshold_moderate: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    criticality_cutoff: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    switching_cutoff: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    ew_cost: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    ew_seat_count: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    ew_criticality: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    insight_cooldown_days: Mapped[int] = mapped_column(Integer, nullable=False)
    concentration_overlap_threshold: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False)
    concentration_grey_util_threshold: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False)
    embed_high_band: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    embed_medium_band: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    insight_rule_params: Mapped[dict] = mapped_column(JSONB, nullable=False)
    sw_weight_embed: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    sw_weight_time: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    sw_weight_cost: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    sw_weight_no_alternative: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    sw_weight_regulatory: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    sw_time_normaliser_days: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )


# ─── Tenant-scope: TenantScoringConfigHistory ─────────────────────────────────

class TenantScoringConfigHistory(TenantScopedMixin, Base):
    __tablename__ = "tenant_scoring_config_history"

    history_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    changed_by: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=False,
    )
    previous_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    new_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


# ─── Tenant-scope: TenantSubscriptionEmbeddedness ─────────────────────────────

class TenantSubscriptionEmbeddedness(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "tenant_subscription_embeddedness"
    __table_args__ = (
        CheckConstraint(
            "embeddedness_label IN ('HIGH', 'MEDIUM', 'LOW')", name="ck_tse_label",
        ),
    )

    embeddedness_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    usage_context: Mapped[str] = mapped_column(
        String(100), ForeignKey("taxonomy_usage_contexts.code", ondelete="RESTRICT"), nullable=False,
    )
    embeddedness_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    embeddedness_label: Mapped[str] = mapped_column(String(20), nullable=False)
    last_reviewed_at: Mapped[date] = mapped_column(Date, nullable=False)
    last_reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    subscription: Mapped["Subscription"] = relationship(lazy="selectin")


# ─── Tenant-scope: VendorRiskScore ────────────────────────────────────────────

class VendorRiskScore(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "vendor_risk_scores"
    __table_args__ = (
        CheckConstraint(
            "risk_level IN ('HIGH', 'MODERATE', 'LOW')", name="ck_vrs_risk_level",
        ),
        CheckConstraint(
            "quadrant IN ('STRATEGIC_LOCKIN', 'REPLACEABLE_CRITICAL', 'LOW_PRIORITY', 'NON_CRITICAL')",
            name="ck_vrs_quadrant",
        ),
    )

    score_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id", ondelete="CASCADE"), nullable=False, index=True,
    )
    vendor_name: Mapped[str] = mapped_column(String(255), nullable=False)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    renewal_factor: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    concentration_factor: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    overlap_factor: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    pricing_factor: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    usage_factor: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    governance_factor: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    final_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    business_criticality: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    switching_difficulty: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    switching_difficulty_max: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    embeddedness_rollup: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    quadrant: Mapped[str] = mapped_column(String(40), nullable=False)
    tenant_spend: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    spend_share_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    rationale_json: Mapped[dict] = mapped_column(JSONB, nullable=False)



# ─── Platform-scope: ProductEmbeddednessRating ────────────────────────────────

class ProductEmbeddednessRating(TimestampMixin, SoftDeleteMixin, Base):
    """Platform-scope: one H/M/L rating per product per embeddedness indicator.
    Junction table replacing fixed columns on product_embeddedness_profiles.
    Old table stays alive during Phase 2 transition.
    """
    __tablename__ = "product_embeddedness_ratings"
    __table_args__ = (
        Index(
            "uq_product_embeddedness_rating",
            "product_id", "indicator_code",
            unique=True,
            postgresql_where="deleted_at IS NULL",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id", ondelete="CASCADE"), nullable=False, index=True,
    )
    indicator_code: Mapped[str] = mapped_column(
        String(100), ForeignKey("taxonomy_embeddedness_indicators.code", ondelete="RESTRICT"), nullable=False,
    )
    rating_code: Mapped[str] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )


# ─── Tenant-scope: TenantEmbeddednessSubscriptionOverride (Phase 2c) ──────────

class TenantEmbeddednessSubscriptionOverride(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    """One tenant-override rating per (subscription, indicator).

    Replaces the 4 fixed override columns on TenantSubscriptionEmbeddedness.
    Old columns stay alive until Phase 5 drops them.
    """
    __tablename__ = "tenant_embeddedness_subscription_overrides"
    __table_args__ = (
        Index(
            "uq_teso_subscription_indicator",
            "tenant_id", "subscription_id", "indicator_code",
            unique=True,
            postgresql_where="deleted_at IS NULL",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    # tenant_id from TenantScopedMixin
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id", ondelete="CASCADE"), nullable=False, index=True,
    )
    indicator_code: Mapped[str] = mapped_column(
        String(100), ForeignKey("taxonomy_embeddedness_indicators.code", ondelete="RESTRICT"), nullable=False,
    )
    rating_override: Mapped[str] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )


# ─── Tenant-scope: TenantEmbeddednessWeightOverride ───────────────────────────

class TenantEmbeddednessWeightOverride(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Sparse tenant-level overrides for embeddedness indicator scoring weights.

    Only rows that deliberately differ from the platform default
    (taxonomy_embeddedness_indicators.numeric_value) are stored here.
    Missing row = use platform default. Same two-tier pattern as criticalities.
    """
    __tablename__ = "tenant_embeddedness_weight_overrides"
    __table_args__ = (
        CheckConstraint(
            "numeric_value >= 0 AND numeric_value <= 100",
            name="ck_tenant_embed_weight_range",
        ),
        Index(
            "uq_tenant_embeddedness_weight_active",
            "tenant_id", "indicator_code",
            unique=True,
            postgresql_where="deleted_at IS NULL",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    # tenant_id from TenantScopedMixin
    indicator_code: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("taxonomy_embeddedness_indicators.code", ondelete="RESTRICT"),
        nullable=False,
    )
    numeric_value: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )


# ─── Tenant-scope: TenantCriticalityWeightOverride ────────────────────────────

class TenantCriticalityWeightOverride(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Sparse tenant-level overrides for criticality scoring weights.

    Only rows that deliberately differ from the platform default
    (taxonomy_criticalities.numeric_value) are stored here.
    Missing row = use platform default. Same two-tier pattern as embeddedness weights.
    """
    __tablename__ = "tenant_criticality_weight_overrides"
    __table_args__ = (
        CheckConstraint(
            "numeric_value >= 0 AND numeric_value <= 100",
            name="ck_tenant_crit_weight_range",
        ),
        Index(
            "uq_tenant_criticality_weight_active",
            "tenant_id", "criticality_code",
            unique=True,
            postgresql_where="deleted_at IS NULL",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    # tenant_id from TenantScopedMixin
    criticality_code: Mapped[str] = mapped_column(
        String(100),
        ForeignKey("taxonomy_criticalities.code", ondelete="RESTRICT"),
        nullable=False,
    )
    numeric_value: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )


# ─── Tenant-scope: ActionableInsight ──────────────────────────────────────────

class ActionableInsight(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "actionable_insights"
    __table_args__ = (
        CheckConstraint("severity IN ('HIGH', 'MEDIUM', 'LOW')", name="ck_ai_severity"),
        CheckConstraint(
            "insight_type IN ('MARKET_PRICING','OVERLAP_ALERT','HIGH_RISK_RENEWAL',"
            "'EMBEDDEDNESS_ALERT','CONCENTRATION_RISK','GOVERNANCE_GAP','USAGE_WASTE',"
            "'LICENSE_RISK')",
            name="ck_ai_insight_type",
        ),
    )

    insight_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    rule_code: Mapped[str] = mapped_column(String(100), nullable=False)
    insight_type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    vendor_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uuid), nullable=False, default=list)
    subscription_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), nullable=False, default=list,
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    metric_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    dismissed_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


# ─── Tenant-scope: SubscriptionSwitchingScore ─────────────────────────────────

class SubscriptionSwitchingScore(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Per-contract switching difficulty score. Raw output of _score_one_product().

    Stored at subscription granularity so analysts can audit why a product or vendor
    scores high — satisfying OCC/FFIEC activity-level third-party risk requirements.
    """
    __tablename__ = "subscription_switching_scores"

    score_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    switching_difficulty: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    embed_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    product_spend: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    max_days: Mapped[int] = mapped_column(Integer, nullable=False)
    total_cost: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    no_alt_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_deps: Mapped[int] = mapped_column(Integer, nullable=False)
    has_regulatory: Mapped[bool] = mapped_column(Boolean, nullable=False)
    pricing_model: Mapped[str | None] = mapped_column(
        String(100),
        ForeignKey("taxonomy_pricing_models.code", ondelete="RESTRICT"),
        nullable=True,
    )
    license_structure: Mapped[str | None] = mapped_column(
        String(100),
        ForeignKey("taxonomy_license_structures.code", ondelete="RESTRICT"),
        nullable=True,
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )


# ─── Tenant-scope: ProductSwitchingScore ──────────────────────────────────────

class ProductSwitchingScore(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Per-product switching difficulty score (Kraljic Matrix product-level view).

    switching_difficulty_avg — spend-weighted avg across this product's subscriptions (primary metric)
    switching_difficulty_max — worst subscription score (compliance gate: any contract unexitable?)
    """
    __tablename__ = "product_switching_scores"

    score_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendors.vendor_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    switching_difficulty_avg: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    switching_difficulty_max: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    subscription_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_spend: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    dominant_pricing_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    dominant_license_structure: Mapped[str | None] = mapped_column(String(100), nullable=True)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
