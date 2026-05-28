"""OverlapAnalysis model."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import DepthComparison, OverlapDimension, OverlapExclusionReason, OverlapSeverity
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid, utcnow


class OverlapAnalysis(SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "overlap_analyses"

    overlap_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    product_a_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    product_b_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendor_products.product_id"), nullable=False, index=True,
    )
    subscription_a_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=False,
    )
    subscription_b_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("subscriptions.subscription_id"), nullable=False,
    )
    commodity_overlap_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False,
    )
    market_overlap_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False,
    )
    datatype_overlap_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False,
    )
    composite_overlap_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False,
    )
    overlap_severity: Mapped[OverlapSeverity] = mapped_column(
        nullable=False,
    )
    combined_annual_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    potential_savings_low: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    potential_savings_high: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    is_excluded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
    )
    exclusion_reason: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    exclusion_reason_type: Mapped[OverlapExclusionReason | None] = mapped_column(
        nullable=True,
    )
    score_delta: Mapped[Decimal | None] = mapped_column(
        Numeric(6, 2), nullable=True,
    )
    last_computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    # p20: ERM §1.1 — every mutable entity carries updated_at
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow,
    )
    # p17: ERM §1.1 — monetary values must carry explicit currency_code
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False, server_default="USD",
    )
    # pricing/license match flags — True when both subscriptions share the same
    # non-null value; False when they differ; NULL when either value is unknown
    pricing_model_match: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True,
    )
    license_structure_match: Mapped[bool | None] = mapped_column(
        Boolean, nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )



# ─── OverlapCoverageDetail (Phase 4) ──────────────────────────────────────────


class OverlapCoverageDetail(SoftDeleteMixin, TimestampMixin, Base):
    """Granular overlap details by dimension.

    Stores detailed overlap information for each shared item (commodity,
    pricing market, or datatype) in an overlap analysis. Enables depth comparison
    and historical trending.

    History retention: NOT cascade-deleted when new overlaps are computed.
    Old detail records are retained to enable historical trend analysis.
    """
    __tablename__ = "overlap_coverage_details"

    detail_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    overlap_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("overlap_analyses.overlap_id"), nullable=False, index=True,
    )
    dimension: Mapped[OverlapDimension] = mapped_column(
        nullable=False,
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, nullable=False, index=True,
    )
    item_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    depth_product_a: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
    )
    depth_product_b: Mapped[str | None] = mapped_column(
        String(50), nullable=True,
    )
    depth_comparison: Mapped[DepthComparison] = mapped_column(
        nullable=False, default=DepthComparison.NOT_COMPARABLE,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    overlap: Mapped["OverlapAnalysis"] = relationship(lazy="selectin")


# ─── OverlapCluster (Phase 4) ─────────────────────────────────────────────────


class OverlapCluster(SoftDeleteMixin, TenantScopedMixin, TimestampMixin, Base):
    """Multi-product overlap clusters for 3+ subscriptions.

    Groups subscriptions that share commodity coverage, computing unique vs.
    shared coverage, redundancy percentages, and minimum cost to maintain
    full coverage.
    """
    __tablename__ = "overlap_clusters"

    cluster_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    cluster_name: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    cluster_commodity_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), nullable=False, default=list,
    )
    cluster_market_ids: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), nullable=False, default=list,
    )
    cluster_datatype_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), nullable=False, default=list,
    )
    subscription_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(Uuid), nullable=False, default=list,
    )
    unique_coverage_by_subscription: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict,
    )
    nucleus_coverage: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict,
    )
    full_redundancy_pct: Mapped[float] = mapped_column(
        Numeric(5, 2), nullable=False, default=0,
    )
    partial_redundancy_pct: Mapped[float] = mapped_column(
        Numeric(5, 2), nullable=False, default=0,
    )
    total_combined_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, default=0,
    )
    minimum_cost_to_maintain_coverage: Mapped[float | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    # p17: ERM §1.1 — monetary values must carry explicit currency_code
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False, server_default="USD",
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    pairs: Mapped[list["OverlapClusterPair"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan",
    )


# ─── OverlapClusterPair (Phase 5) ─────────────────────────────────────────────


class OverlapClusterPair(TenantScopedMixin, Base):
    """Join table linking a cluster to its constituent pairwise overlap analyses.

    Enables traceability: given a cluster, which specific subscription pairs
    define its overlap graph edges?  Rows are hard-deleted via delete_all_clusters
    before each recomputation.
    """
    __tablename__ = "overlap_cluster_pairs"
    __table_args__ = (
        UniqueConstraint("cluster_id", "overlap_id", name="uq_cluster_pair"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    cluster_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("overlap_clusters.cluster_id", ondelete="CASCADE"), nullable=False, index=True,
    )
    overlap_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("overlap_analyses.overlap_id"), nullable=False, index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
