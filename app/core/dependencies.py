"""Shared FastAPI dependencies combining auth + database concerns."""

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session, get_tenant_session
from app.core.security import CurrentUser, get_current_user


async def get_current_tenant_session(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
) -> AsyncSession:
    """FastAPI dependency that returns a tenant-scoped database session.

    After authenticating the request and extracting tenant_id from the JWT,
    this sets ``SET LOCAL app.current_tenant_id`` so that PostgreSQL RLS
    policies automatically filter all queries to the user's tenant.

    PLATFORM_ADMIN users can override the tenant via a query-parameter in
    future endpoints; for now they operate on their own JWT tenant_id.
    """
    await get_tenant_session(current_user.tenant_id, session)
    return session
