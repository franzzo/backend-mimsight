"""Portfolio Insights — ORM models.

Tables:
  Platform-scope:
    - ScoringPreset, ProductEmbeddednessProfile
  Tenant-scope (RLS):
    - TenantScoringConfig, TenantScoringConfigHistory,
      TenantSubscriptionEmbeddedness, VendorRiskScore, ActionableInsight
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
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid, utcnow

if TYPE_CHECKING:
    from app.domains.vendors.models import Vendor, VendorProduct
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
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


# ─── Platform-scope: ProductEmbeddednessProfile ───────────────────────────────

class ProductEmbeddednessProfile(TimestampMixin, SoftDeleteMixin, Base):
    """Platform analyst-curated embeddedness baseline per (product, usage_context).

    usage_context is nullable — NULL row is the product's default baseline.
    Resolution priority at tenant rating time: exact (product, context) match,
    falling back to (product, NULL).
    """
    __tablename__ = "product_embeddedness_profiles"

    profile_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    # nullable FK to taxonomy_usage_contexts — NULL = product's default baseline
    usage_context: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("taxonomy_usage_contexts.code", ondelete="RESTRICT"),
        nullable=True,
    )
    api_integrated: Mapped[str] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False,
    )
    used_in_model: Mapped[str] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False,
    )
    benchmark_dependency: Mapped[str] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False,
    )
    reporting_dependency: Mapped[str] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=False,
    )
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

    product: Mapped["VendorProduct"] = relationship(lazy="selectin")

    @hybrid_property
    def product_name(self) -> str:
        return self.product.product_name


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
    # Optional overrides (NULL = inherit from platform baseline)
    api_integrated_override: Mapped[str | None] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=True,
    )
    used_in_model_override: Mapped[str | None] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=True,
    )
    benchmark_dependency_override: Mapped[str | None] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=True,
    )
    reporting_dependency_override: Mapped[str | None] = mapped_column(
        String(20), ForeignKey("taxonomy_rating_levels.code", ondelete="RESTRICT"), nullable=True,
    )
    # Resolved cached values (computed at write time for dashboard read performance)
    resolved_api_integrated: Mapped[str] = mapped_column(String(20), nullable=False)
    resolved_used_in_model: Mapped[str] = mapped_column(String(20), nullable=False)
    resolved_benchmark_dependency: Mapped[str] = mapped_column(String(20), nullable=False)
    resolved_reporting_dependency: Mapped[str] = mapped_column(String(20), nullable=False)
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
    embeddedness_rollup: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    quadrant: Mapped[str] = mapped_column(String(40), nullable=False)
    tenant_spend: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    spend_share_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    rationale_json: Mapped[dict] = mapped_column(JSONB, nullable=False)

    vendor: Mapped["Vendor"] = relationship(lazy="selectin")

    @hybrid_property
    def vendor_name(self) -> str:
        return self.vendor.vendor_name


# ─── Tenant-scope: ActionableInsight ──────────────────────────────────────────

class ActionableInsight(TenantScopedMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "actionable_insights"
    __table_args__ = (
        CheckConstraint("severity IN ('HIGH', 'MEDIUM', 'LOW')", name="ck_ai_severity"),
        CheckConstraint(
            "insight_type IN ('MARKET_PRICING','OVERLAP_ALERT','HIGH_RISK_RENEWAL',"
            "'EMBEDDEDNESS_ALERT','CONCENTRATION_RISK','GOVERNANCE_GAP','USAGE_WASTE')",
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
