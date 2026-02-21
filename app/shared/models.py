"""Base model class and reusable mixins for audit, soft-delete, and tenant scoping."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


class AuditMixin:
    """Adds created_at, updated_at, created_by, updated_by to any model."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("user_accounts.user_id"),
        nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("user_accounts.user_id"),
        nullable=True,
    )


class TimestampMixin:
    """Lighter mixin — created_at and updated_at only, no user tracking."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )


class SoftDeleteMixin:
    """Adds deleted_at for soft-delete support."""

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )


class TenantScopedMixin:
    """Adds tenant_id FK — every tenant-scoped entity inherits this.

    SECURITY CONTRACT — RLS is mandatory for every table that uses this mixin.
    ──────────────────────────────────────────────────────────────────────────
    Application-level filtering (WHERE tenant_id = X) is the first layer.
    PostgreSQL Row Level Security (RLS) is the required second layer.  A bug
    or omission in the service layer must not silently expose one tenant's
    data to another.

    Every migration that creates a table using this mixin MUST include, in the
    same migration file:

        op.execute("ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE <table> FORCE ROW LEVEL SECURITY;")
        op.execute(\"\"\"
            CREATE POLICY tenant_isolation_policy ON <table>
                USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
                WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
        \"\"\")
        op.execute(\"\"\"
            CREATE POLICY superuser_bypass_policy ON <table>
                FOR ALL TO mktintel
                USING (true) WITH CHECK (true);
        \"\"\")

    See migrations/README.md for the rationale and a copy-paste helper.
    See migrations/versions/p12a1b2c3d4e5_rls_phase9_plus_tables.py for the
    canonical implementation applied across all Phase 9+ tables.
    """

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("tenants.tenant_id"),
        nullable=False,
        index=True,
    )
