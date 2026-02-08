"""OverlapAnalysis model."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.enums import OverlapSeverity
from app.shared.models import TenantScopedMixin, new_uuid, utcnow


class OverlapAnalysis(TenantScopedMixin, Base):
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
    geography_overlap_pct: Mapped[Decimal] = mapped_column(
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
    last_computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
