"""Notification model — R-NOT-01 through R-NOT-03."""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.enums import AlertChannel, AlertPriority, NotificationStatus, NotificationType
from app.shared.models import TenantScopedMixin, new_uuid, utcnow


class Notification(TenantScopedMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "notification_type", "entity_id", "dedup_key",
            name="uq_notification_dedup",
        ),
    )

    notification_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    notification_type: Mapped[NotificationType] = mapped_column(
        nullable=False,
    )
    priority: Mapped[AlertPriority] = mapped_column(
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(
        String(60), nullable=False,
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, nullable=False,
    )
    title: Mapped[str] = mapped_column(
        String(500), nullable=False,
    )
    message: Mapped[str] = mapped_column(
        Text, nullable=False,
    )
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    status: Mapped[NotificationStatus] = mapped_column(
        nullable=False, default=NotificationStatus.UNREAD,
    )
    channel: Mapped[AlertChannel] = mapped_column(
        nullable=False, default=AlertChannel.IN_APP,
    )
    dedup_key: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    snoozed_until: Mapped[date | None] = mapped_column(
        Date, nullable=True,
    )
    is_escalated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False,
    )
    escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    escalated_to: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    email_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
