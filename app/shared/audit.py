"""Audit log write-through helper — called by every service mutation.

ISSUE 14: Uses contextvars to capture ip_address and user_agent from the
request without coupling service-layer code to the HTTP framework.

ISSUE 17: Also provides ``model_to_dict`` as the single canonical
implementation (previously duplicated across three service files).
"""

from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ingestion.models import AuditLog

# ---------------------------------------------------------------------------
# Request-scoped context — set once per request by middleware in main.py,
# read automatically by write_audit_log.  No service-layer code needs to
# know about HTTP requests.
# ---------------------------------------------------------------------------

audit_ip_ctx: ContextVar[str | None] = ContextVar("audit_ip", default=None)
audit_ua_ctx: ContextVar[str | None] = ContextVar("audit_ua", default=None)


# ---------------------------------------------------------------------------
# Canonical model → dict serialiser (ISSUE 17: single source of truth)
# ---------------------------------------------------------------------------


def model_to_dict(obj, exclude: set[str] | None = None) -> dict:
    """Convert an ORM object to a JSON-serialisable dict for audit logs."""
    exclude = exclude or set()
    result = {}
    for col in obj.__table__.columns:
        if col.name in exclude:
            continue
        val = getattr(obj, col.name)
        if isinstance(val, datetime):
            val = val.isoformat()
        elif isinstance(val, date):
            val = val.isoformat()
        elif isinstance(val, Decimal):
            val = str(val)
        elif isinstance(val, UUID):
            val = str(val)
        elif isinstance(val, list):
            val = [str(v) if isinstance(v, UUID) else v for v in val]
        elif hasattr(val, "value"):  # enums
            val = val.value
        result[col.name] = val
    return result


# ---------------------------------------------------------------------------
# Audit log writer
# ---------------------------------------------------------------------------


async def write_audit_log(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    action: str,
    entity_type: str,
    entity_id: UUID,
    old_values: dict | None = None,
    new_values: dict | None = None,
) -> AuditLog:
    """Insert an immutable audit log entry.

    Called by service-layer methods on every create/update/delete operation.
    ``ip_address`` and ``user_agent`` are read from the request-scoped
    context vars set by the middleware — no explicit parameter needed.
    """
    entry = AuditLog(
        tenant_id=tenant_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_values=old_values,
        new_values=new_values,
        ip_address=audit_ip_ctx.get(),
        user_agent=audit_ua_ctx.get(),
    )
    session.add(entry)
    return entry
