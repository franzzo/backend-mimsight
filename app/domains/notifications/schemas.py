"""Pydantic v2 schemas for notifications."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.shared.enums import AlertChannel, AlertPriority, DigestSchedule, NotificationStatus, NotificationType
from app.shared.schemas import ApiResponseModel, ReadBaseModel


VALID_SNOOZE_DAYS = {7, 14, 30}
UNTIL_NEXT_MILESTONE = "until_next_milestone"


class NotificationRead(ReadBaseModel):

    notification_id: UUID
    tenant_id: UUID
    notification_type: NotificationType
    priority: AlertPriority
    entity_type: str
    entity_id: UUID
    title: str
    message: str
    assigned_to: UUID | None
    status: NotificationStatus
    channel: AlertChannel
    digest_schedule: DigestSchedule
    dedup_key: str | None
    snoozed_until: date | None
    is_escalated: bool
    escalated_at: datetime | None
    escalated_to: UUID | None
    email_sent_at: datetime | None
    created_at: datetime
    read_at: datetime | None
    acknowledged_at: datetime | None
    acknowledged_by: UUID | None


class NotificationSnooze(BaseModel):
    snooze_days: int | None = Field(
        default=None,
        description="Snooze duration in days. Valid: 7, 14, 30.",
    )
    until_next_milestone: bool = Field(
        default=False,
        description="Snooze until the next renewal milestone for the entity.",
    )

    @model_validator(mode="after")
    def _validate_snooze_option(self):
        if self.until_next_milestone:
            return self
        if self.snooze_days is None:
            raise ValueError(
                "Either snooze_days or until_next_milestone must be provided"
            )
        if self.snooze_days not in VALID_SNOOZE_DAYS:
            raise ValueError(
                f"snooze_days must be one of {sorted(VALID_SNOOZE_DAYS)}, "
                f"got {self.snooze_days}"
            )
        return self


class NotificationAcknowledge(BaseModel):
    action_notes: str | None = None


class UnreadCountRead(ApiResponseModel):
    count: int


class NotificationProcessResponse(ApiResponseModel):
    notifications_created: int
    escalations_triggered: int
