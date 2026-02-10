"""Routers for the Notification system."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.notifications import service
from app.domains.notifications.schemas import (
    NotificationAcknowledge,
    NotificationProcessResponse,
    NotificationRead,
    NotificationSnooze,
    UnreadCountRead,
)
from app.shared.schemas import PaginatedResponse

notification_router = APIRouter(prefix="/notifications", tags=["notifications"])


# ─── GET /notifications ──────────────────────────────────────────────────────


@notification_router.get("", response_model=PaginatedResponse[NotificationRead])
async def list_notifications(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    status: str | None = None,
    priority: str | None = None,
    entity_type: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = Query("asc", pattern="^(asc|desc)$"),
):
    """List notifications for the current user, unread first.

    BUG-10 fix: Also includes notifications with assigned_to=NULL so that
    unassigned notifications are visible (not orphaned).
    """
    items, total = await service.list_notifications(
        session,
        limit=limit,
        offset=offset,
        status=status,
        priority=priority,
        entity_type=entity_type,
        assigned_to=current_user.user_id,
        include_unassigned=True,
        sort_by=sort_by,
        sort_dir=sort_dir,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


# ─── GET /notifications/unread-count ─────────────────────────────────────────


@notification_router.get("/unread-count", response_model=UnreadCountRead)
async def get_unread_count(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Badge count of unread notifications for the current user."""
    count = await service.get_unread_count(session, current_user)
    return UnreadCountRead(count=count)


# ─── PATCH /notifications/{id}/acknowledge ───────────────────────────────────


@notification_router.patch(
    "/{notification_id}/acknowledge",
    response_model=NotificationRead,
)
async def acknowledge_notification(
    notification_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Mark a notification as acknowledged."""
    notification = await service.acknowledge_notification(
        session, notification_id, current_user
    )
    await session.commit()
    return notification


# ─── PATCH /notifications/{id}/snooze ────────────────────────────────────────


@notification_router.patch(
    "/{notification_id}/snooze",
    response_model=NotificationRead,
)
async def snooze_notification(
    notification_id: UUID,
    body: NotificationSnooze,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Snooze a notification. Valid durations: 7, 14, 30 days, or until next milestone."""
    notification = await service.snooze_notification(
        session,
        notification_id,
        current_user,
        snooze_days=body.snooze_days,
        until_next_milestone=body.until_next_milestone,
    )
    await session.commit()
    return notification


# ─── POST /notifications/process ─────────────────────────────────────────────


@notification_router.post(
    "/process",
    response_model=NotificationProcessResponse,
)
async def process_notifications(
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Trigger notification processing.

    Idempotent — safe to call multiple times. Checks milestones,
    dormant subscriptions, and runs escalation.
    TENANT_ADMIN or higher required.
    """
    result = await service.process_notifications(session, current_user)
    await session.commit()
    return result
