"""UsageRecord model."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import ConfidenceLevel, DataSource, UsageType
from app.shared.models import TenantScopedMixin, new_uuid, utcnow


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
    notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )

    subscription: Mapped["Subscription"] = relationship(  # noqa: F821
        back_populates="usage_records",
        lazy="selectin",
    )
