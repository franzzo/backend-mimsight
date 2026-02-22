"""UsageRecord and UsageMetric models."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import ConfidenceLevel, DataSource, PeriodType, UsageType
from app.shared.models import TenantScopedMixin, TimestampMixin, new_uuid, utcnow


class UsageRecord(TenantScopedMixin, Base):
    __tablename__ = "usage_records"

    usage_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("subscriptions.subscription_id"),
        nullable=False,
        index=True,
    )
    period_start: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    period_end: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    usage_type: Mapped[UsageType] = mapped_column(
        nullable=False,
    )
    usage_value: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    licensed_capacity: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True,
    )
    utilisation_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True,
    )
    data_source: Mapped[DataSource] = mapped_column(
        nullable=False,
    )
    confidence_level: Mapped[ConfidenceLevel] = mapped_column(
        nullable=False, default=ConfidenceLevel.MEDIUM,
    )
    confidence_reason: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    subscription: Mapped["Subscription"] = relationship(  # noqa: F821
        back_populates="usage_records",
        lazy="selectin",
    )


class UsageMetric(TenantScopedMixin, TimestampMixin, Base):
    """Granular usage tracking at daily/weekly/monthly resolution.

    Supplements UsageRecord with finer-grained metrics, optional user-level
    breakdown, and confidence tracking for data quality transparency.
    """
    __tablename__ = "usage_metrics"

    metric_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("subscriptions.subscription_id"),
        nullable=False,
        index=True,
    )
    user_assignment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("subscription_user_assignments.assignment_id"),
        nullable=True,
        index=True,
    )
    metric_type: Mapped[UsageType] = mapped_column(
        nullable=False,
    )
    period_type: Mapped[PeriodType] = mapped_column(
        nullable=False,
    )
    period_date: Mapped[date] = mapped_column(
        Date, nullable=False, index=True,
    )
    metric_value: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    breakdown_dimension: Mapped[str | None] = mapped_column(
        String(100), nullable=True,
    )
    breakdown_value: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    data_source: Mapped[DataSource] = mapped_column(
        nullable=False,
    )
    confidence_level: Mapped[ConfidenceLevel] = mapped_column(
        nullable=False, default=ConfidenceLevel.MEDIUM,
    )
    confidence_reason: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )

    subscription: Mapped["Subscription"] = relationship(lazy="selectin")  # noqa: F821
    user_assignment: Mapped["SubscriptionUserAssignment"] = relationship(  # noqa: F821
        lazy="selectin",
    )

    @hybrid_property
    def product_name(self) -> str | None:
        """Denormalized product name via subscription relationship."""
        if self.subscription and self.subscription.product:
            return self.subscription.product.product_name
        return None

    @hybrid_property
    def user_name(self) -> str | None:
        """Denormalized user name via user_assignment relationship."""
        return self.user_assignment.user_name if self.user_assignment else None
