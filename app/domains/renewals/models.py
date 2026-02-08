"""RenewalMilestone model."""

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.shared.enums import AlertStatus, MilestoneType
from app.shared.models import TenantScopedMixin, new_uuid, utcnow


class RenewalMilestone(TenantScopedMixin, Base):
    __tablename__ = "renewal_milestones"

    milestone_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    contract_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("contracts.contract_id"), nullable=False, index=True,
    )
    milestone_type: Mapped[MilestoneType] = mapped_column(
        nullable=False,
    )
    milestone_date: Mapped[date] = mapped_column(
        Date, nullable=False,
    )
    alert_status: Mapped[AlertStatus] = mapped_column(
        nullable=False, default=AlertStatus.PENDING,
    )
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    action_notes: Mapped[str | None] = mapped_column(
        Text, nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )

    contract: Mapped["Contract"] = relationship(  # noqa: F821
        back_populates="renewal_milestones",
    )
