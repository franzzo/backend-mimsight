"""Routers for Tenant, BusinessUnit, and User management.

Thin layer: parse request, call service, return response.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.dependencies import get_current_tenant_session
from app.core.permissions import require_role
from app.core.security import CurrentUser, get_current_user
from app.domains.tenants import service
from app.domains.tenants.schemas import (
    BusinessUnitCostRollUp,
    BusinessUnitCreate,
    BusinessUnitRead,
    BusinessUnitTree,
    BusinessUnitUpdate,
    RoleRead,
    TenantAdminUpdate,
    TenantConfigurationRead,
    TenantConfigurationUpdate,
    TenantCreate,
    TenantRead,
    TenantUpdate,
    UserCreate,
    UserRead,
    UserUpdate,
)
from app.shared.schemas import MessageResponse, PaginatedResponse

# ─── Tenant Router (tenant-scoped) ──────────────────────────────────────────

tenant_router = APIRouter(prefix="/tenants", tags=["tenants"])


@tenant_router.get("/{tenant_id}", response_model=TenantRead)
async def get_tenant(
    tenant_id: UUID,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """TENANT_ADMIN+ can view own tenant."""
    tenant = await service.get_tenant(session, tenant_id)
    return tenant


@tenant_router.patch("/{tenant_id}", response_model=TenantRead)
async def update_tenant(
    tenant_id: UUID,
    body: TenantUpdate,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """TENANT_ADMIN can update display_name, timezone, reporting_currency."""
    tenant = await service.update_tenant(session, tenant_id, body, current_user)
    await session.commit()
    return tenant


@tenant_router.get("/{tenant_id}/configuration", response_model=TenantConfigurationRead)
async def get_tenant_configuration(
    tenant_id: UUID,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    return await service.get_configuration(session, tenant_id)


@tenant_router.patch("/{tenant_id}/configuration", response_model=TenantConfigurationRead)
async def update_tenant_configuration(
    tenant_id: UUID,
    body: TenantConfigurationUpdate,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    config = await service.update_configuration(session, tenant_id, body, current_user)
    await session.commit()
    return config


# ─── Platform Admin Tenant Router ────────────────────────────────────────────

admin_tenant_router = APIRouter(prefix="/admin/tenants", tags=["admin-tenants"])


@admin_tenant_router.post("", response_model=TenantRead, status_code=201)
async def create_tenant(
    body: TenantCreate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    tenant = await service.create_tenant_admin(session, body, current_user)
    await session.commit()
    return tenant


@admin_tenant_router.get("", response_model=PaginatedResponse[TenantRead])
async def list_tenants(
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
):
    items, total = await service.list_tenants_admin(
        session, limit=limit, offset=offset, search=search
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@admin_tenant_router.patch("/{tenant_id}", response_model=TenantRead)
async def admin_update_tenant(
    tenant_id: UUID,
    body: TenantAdminUpdate,
    current_user: CurrentUser = Depends(require_role("PLATFORM_ADMIN")),
    session: AsyncSession = Depends(get_async_session),
):
    tenant = await service.update_tenant_admin(session, tenant_id, body, current_user)
    await session.commit()
    return tenant


# ─── Business Unit Router ───────────────────────────────────────────────────

bu_router = APIRouter(prefix="/business-units", tags=["business-units"])


@bu_router.get("", response_model=PaginatedResponse[BusinessUnitRead])
async def list_business_units(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    all_matches: bool = False,
    ids: list[UUID] | None = Query(None),
):
    """List BUs for current tenant. Respects BU scoping (R-ACC-02)."""
    # Load user to get assigned BUs
    user = await service.get_user(session, current_user.user_id)
    from app.core.permissions import get_user_business_unit_filter

    bu_ids = get_user_business_unit_filter(current_user, user.assigned_business_units)

    items, total = await service.list_business_units(
        session, limit=None if all_matches else limit, offset=offset,
        search=search, bu_ids=bu_ids, ids=ids,
    )
    return PaginatedResponse(items=items, total=total, limit=limit, offset=offset)


@bu_router.post("", response_model=BusinessUnitRead, status_code=201)
async def create_business_unit(
    body: BusinessUnitCreate,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    bu = await service.create_business_unit(session, body, current_user)
    await session.commit()
    return bu


@bu_router.get("/cost-rollup", response_model=list[BusinessUnitCostRollUp])
async def get_business_unit_cost_rollup(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Cost roll-up for each BU including descendant costs."""
    return await service.get_business_unit_cost_rollup(session)


@bu_router.get("/tree", response_model=list[BusinessUnitTree])
async def get_business_unit_tree(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """Hierarchical tree of BUs for current tenant. Respects BU scoping."""
    user = await service.get_user(session, current_user.user_id)
    from app.core.permissions import get_user_business_unit_filter

    bu_ids = get_user_business_unit_filter(current_user, user.assigned_business_units)
    return await service.get_business_unit_tree(session, bu_ids=bu_ids)


@bu_router.get("/{bu_id}", response_model=BusinessUnitRead)
async def get_business_unit(
    bu_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    bu = await service.get_business_unit(session, bu_id)
    # BU scoping on detail endpoint
    from app.core.permissions import enforce_bu_access, get_user_business_unit_filter

    user = await service.get_user(session, current_user.user_id)
    bu_ids = get_user_business_unit_filter(current_user, user.assigned_business_units)
    enforce_bu_access(bu.business_unit_id, bu_ids)
    return bu


@bu_router.patch("/{bu_id}", response_model=BusinessUnitRead)
async def update_business_unit(
    bu_id: UUID,
    body: BusinessUnitUpdate,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    bu = await service.update_business_unit(session, bu_id, body, current_user)
    await session.commit()
    return bu


@bu_router.delete("/{bu_id}", response_model=MessageResponse)
async def delete_business_unit(
    bu_id: UUID,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    await service.delete_business_unit(session, bu_id, current_user)
    await session.commit()
    return MessageResponse(detail="Business unit deleted")


# ─── User Router ────────────────────────────────────────────────────────────

user_router = APIRouter(prefix="/users", tags=["users"])


@user_router.get("", response_model=PaginatedResponse[UserRead])
async def list_users(
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    all_matches: bool = False,
):
    items, total = await service.list_users(
        session, limit=None if all_matches else limit, offset=offset, search=search
    )
    users_out = []
    for u in items:
        user_read = UserRead.model_validate(u)
        user_read.role_name = u.role.role_name if u.role else None
        users_out.append(user_read)
    return PaginatedResponse(items=users_out, total=total, limit=limit, offset=offset)


@user_router.post("", response_model=UserRead, status_code=201)
async def create_user(
    body: UserCreate,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    user = await service.create_user(
        session, current_user.tenant_id, body, current_user
    )
    await session.commit()
    user_read = UserRead.model_validate(user)
    user_read.role_name = user.role.role_name if user.role else None
    return user_read


@user_router.get("/{user_id}", response_model=UserRead)
async def get_user(
    user_id: UUID,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    user = await service.get_user(session, user_id)
    user_read = UserRead.model_validate(user)
    user_read.role_name = user.role.role_name if user.role else None
    return user_read


@user_router.patch("/{user_id}", response_model=UserRead)
async def update_user(
    user_id: UUID,
    body: UserUpdate,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    user = await service.update_user(session, user_id, body, current_user)
    await session.commit()
    user_read = UserRead.model_validate(user)
    user_read.role_name = user.role.role_name if user.role else None
    return user_read


@user_router.delete("/{user_id}", response_model=MessageResponse)
async def delete_user(
    user_id: UUID,
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    await service.delete_user(session, user_id, current_user)
    await session.commit()
    return MessageResponse(detail="User deactivated")


# ─── Role Router ────────────────────────────────────────────────────────────

role_router = APIRouter(prefix="/roles", tags=["roles"])


@role_router.get("", response_model=list[RoleRead])
async def list_roles(
    current_user: CurrentUser = Depends(require_role("TENANT_ADMIN")),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    """All system roles assignable to a user. Same gate as user management."""
    return await service.list_roles(session)
