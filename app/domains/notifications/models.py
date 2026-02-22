"""Notification model — R-NOT-01 through R-NOT-03."""

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.shared.enums import AlertChannel, AlertPriority, DigestSchedule, NotificationStatus, NotificationType
from app.shared.models import TenantScopedMixin, new_uuid, utcnow


class Notification(TenantScopedMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        # BUG-3 fix: use partial unique indexes that EXCLUDE DISMISSED rows,
        # so a dismissed notification no longer permanently blocks re-creation
        # of the same alert for the same entity.
        #
        # 1) For rows WITH a dedup_key and NOT DISMISSED — standard 4-column uniqueness
        Index(
            "uq_notification_dedup_active",
            "tenant_id", "notification_type", "entity_id", "dedup_key",
            unique=True,
            postgresql_where="status != 'DISMISSED' AND dedup_key IS NOT NULL",
        ),
        # 2) For rows WITHOUT a dedup_key and NOT DISMISSED — prevent duplicates on (tenant, type, entity)
        Index(
            "uq_notification_dedup_null_key",
            "tenant_id", "notification_type", "entity_id",
            unique=True,
            postgresql_where="status != 'DISMISSED' AND dedup_key IS NULL",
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
    digest_schedule: Mapped[DigestSchedule] = mapped_column(
        nullable=False, default=DigestSchedule.NONE,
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
    # p19: audit fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
