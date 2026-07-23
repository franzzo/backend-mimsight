"""Repository layer for Tenant, BusinessUnit, UserAccount, TenantConfiguration.

All SQL lives here — never in service or router.
"""

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.tenants.models import (
    BusinessUnit,
    Role,
    Tenant,
    TenantConfiguration,
    UserAccount,
)

# ─── Sort column whitelists ─────────────────────────────────────────────────

TENANT_SORT_COLUMNS = {
    "tenant_name": Tenant.tenant_name,
    "display_name": Tenant.display_name,
    "created_at": Tenant.created_at,
    "subscription_tier": Tenant.subscription_tier,
}

BU_SORT_COLUMNS = {
    "unit_name": BusinessUnit.unit_name,
    "unit_code": BusinessUnit.unit_code,
    "unit_type": BusinessUnit.unit_type,
    "created_at": BusinessUnit.created_at,
}

USER_SORT_COLUMNS = {
    "full_name": UserAccount.full_name,
    "email": UserAccount.email,
    "created_at": UserAccount.created_at,
    "last_login_at": UserAccount.last_login_at,
}


# ─── Tenant ──────────────────────────────────────────────────────────────────


async def get_tenant_by_id(session: AsyncSession, tenant_id: UUID) -> Tenant | None:
    result = await session.execute(
        select(Tenant).where(Tenant.tenant_id == tenant_id, Tenant.deleted_at.is_(None))
    )
    return result.scalar_one_or_none()


async def list_tenants(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[Tenant], int]:
    base = select(Tenant).where(Tenant.deleted_at.is_(None))
    count_q = select(func.count()).select_from(Tenant).where(Tenant.deleted_at.is_(None))

    if search:
        pattern = f"%{search}%"
        filt = or_(
            Tenant.tenant_name.ilike(pattern),
            Tenant.display_name.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    sort_col = TENANT_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = Tenant.tenant_name.asc()

    total = (await session.execute(count_q)).scalar_one()
    result = await session.execute(
        base.order_by(order).limit(limit).offset(offset)
    )
    return list(result.scalars().all()), total


async def create_tenant(session: AsyncSession, tenant: Tenant) -> Tenant:
    session.add(tenant)
    await session.flush()
    result = await session.execute(select(Tenant).where(Tenant.tenant_id == tenant.tenant_id))
    return result.scalar_one()


async def update_tenant(
    session: AsyncSession, tenant: Tenant, data: dict
) -> Tenant:
    for key, value in data.items():
        setattr(tenant, key, value)
    await session.flush()
    await session.refresh(tenant)
    return tenant


# ─── TenantConfiguration ────────────────────────────────────────────────────


async def get_tenant_configuration(
    session: AsyncSession, tenant_id: UUID
) -> TenantConfiguration | None:
    result = await session.execute(
        select(TenantConfiguration).where(
            TenantConfiguration.tenant_id == tenant_id
        )
    )
    return result.scalar_one_or_none()


async def create_tenant_configuration(
    session: AsyncSession, config: TenantConfiguration
) -> TenantConfiguration:
    session.add(config)
    await session.flush()
    result = await session.execute(select(TenantConfiguration).where(TenantConfiguration.config_id == config.config_id))
    return result.scalar_one()


async def update_tenant_configuration(
    session: AsyncSession, config: TenantConfiguration, data: dict
) -> TenantConfiguration:
    for key, value in data.items():
        setattr(config, key, value)
    await session.flush()
    await session.refresh(config)
    return config


# ─── Business Unit ──────────────────────────────────────────────────────────


async def list_business_units(
    session: AsyncSession,
    *,
    limit: int | None = 50,
    offset: int = 0,
    search: str | None = None,
    bu_ids: list[UUID] | None = None,
    ids: list[UUID] | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[BusinessUnit], int]:
    base = select(BusinessUnit).where(BusinessUnit.deleted_at.is_(None))
    count_q = select(func.count()).select_from(BusinessUnit).where(
        BusinessUnit.deleted_at.is_(None)
    )

    if bu_ids is not None:
        base = base.where(BusinessUnit.business_unit_id.in_(bu_ids))
        count_q = count_q.where(BusinessUnit.business_unit_id.in_(bu_ids))

    if ids is not None:
        base = base.where(BusinessUnit.business_unit_id.in_(ids))
        count_q = count_q.where(BusinessUnit.business_unit_id.in_(ids))

    if search:
        pattern = f"%{search}%"
        filt = or_(
            BusinessUnit.unit_name.ilike(pattern),
            BusinessUnit.unit_code.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    sort_col = BU_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = BusinessUnit.unit_name.asc()

    total = (await session.execute(count_q)).scalar_one()
    q = base.order_by(order)
    if limit is not None:
        q = q.limit(limit).offset(offset)
    result = await session.execute(q)
    return list(result.scalars().all()), total


async def get_business_unit_by_id(
    session: AsyncSession, bu_id: UUID
) -> BusinessUnit | None:
    result = await session.execute(
        select(BusinessUnit).where(
            BusinessUnit.business_unit_id == bu_id,
            BusinessUnit.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def create_business_unit(
    session: AsyncSession, bu: BusinessUnit
) -> BusinessUnit:
    session.add(bu)
    await session.flush()
    result = await session.execute(select(BusinessUnit).where(BusinessUnit.business_unit_id == bu.business_unit_id))
    return result.scalar_one()


async def update_business_unit(
    session: AsyncSession, bu: BusinessUnit, data: dict
) -> BusinessUnit:
    for key, value in data.items():
        setattr(bu, key, value)
    await session.flush()
    await session.refresh(bu)
    return bu


async def count_active_subscriptions_for_bu(
    session: AsyncSession, bu_id: UUID
) -> int:
    from app.domains.contracts.models import Subscription

    result = await session.execute(
        select(func.count())
        .select_from(Subscription)
        .where(
            Subscription.business_unit_id == bu_id,
            Subscription.deleted_at.is_(None),
            Subscription.subscription_status.in_(["ACTIVE", "PENDING_RENEWAL"]),
        )
    )
    return result.scalar_one()


async def count_users_assigned_to_bu(session: AsyncSession, bu_id: UUID) -> int:
    """Count users whose assigned_business_units array contains bu_id."""
    from sqlalchemy import any_

    result = await session.execute(
        select(func.count())
        .select_from(UserAccount)
        .where(
            UserAccount.deleted_at.is_(None),
            UserAccount.is_active.is_(True),
            bu_id == any_(UserAccount.assigned_business_units),
        )
    )
    return result.scalar_one()


async def get_all_business_units_for_tenant(
    session: AsyncSession,
) -> list[BusinessUnit]:
    """Return all active BUs for building the hierarchy tree."""
    result = await session.execute(
        select(BusinessUnit).where(BusinessUnit.deleted_at.is_(None))
    )
    return list(result.scalars().all())


async def get_bu_direct_costs(
    session: AsyncSession,
) -> dict:
    """Return dict of {bu_id: (total_annual_cost, subscription_count)} for cost roll-up."""
    from decimal import Decimal

    from app.domains.contracts.models import Subscription

    result = await session.execute(
        select(
            Subscription.business_unit_id,
            func.coalesce(func.sum(Subscription.annual_cost), 0),
            func.count(),
        )
        .where(Subscription.deleted_at.is_(None))
        .group_by(Subscription.business_unit_id)
    )
    return {
        row[0]: (Decimal(str(row[1])), row[2])
        for row in result.all()
    }


# ─── User ───────────────────────────────────────────────────────────────────


async def list_users(
    session: AsyncSession,
    *,
    limit: int | None = 50,
    offset: int = 0,
    search: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
) -> tuple[list[UserAccount], int]:
    base = select(UserAccount).where(UserAccount.deleted_at.is_(None))
    count_q = select(func.count()).select_from(UserAccount).where(
        UserAccount.deleted_at.is_(None)
    )

    if search:
        pattern = f"%{search}%"
        filt = or_(
            UserAccount.full_name.ilike(pattern),
            UserAccount.email.ilike(pattern),
        )
        base = base.where(filt)
        count_q = count_q.where(filt)

    sort_col = USER_SORT_COLUMNS.get(sort_by) if sort_by else None
    if sort_col is not None:
        order = sort_col.desc() if sort_dir == "desc" else sort_col.asc()
    else:
        order = UserAccount.full_name.asc()

    total = (await session.execute(count_q)).scalar_one()
    q = base.order_by(order)
    if limit is not None:
        q = q.limit(limit).offset(offset)
    result = await session.execute(q)
    return list(result.scalars().all()), total


async def get_user_by_id(
    session: AsyncSession, user_id: UUID
) -> UserAccount | None:
    result = await session.execute(
        select(UserAccount).where(
            UserAccount.user_id == user_id,
            UserAccount.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def get_users_by_ids(
    session: AsyncSession, user_ids: list[UUID]
) -> list["UserAccount"]:
    """Fetch multiple users in a single IN query. Returns only active users."""
    if not user_ids:
        return []
    result = await session.execute(
        select(UserAccount).where(
            UserAccount.user_id.in_(user_ids),
            UserAccount.deleted_at.is_(None),
        )
    )
    return list(result.scalars().all())


async def get_user_by_email(
    session: AsyncSession, email: str
) -> UserAccount | None:
    result = await session.execute(
        select(UserAccount).where(
            UserAccount.email == email,
            UserAccount.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def count_active_users_for_tenant(
    session: AsyncSession, *, for_update: bool = False
) -> int:
    """Count active (non-deleted) users. RLS scopes to current tenant.

    Pass for_update=True when checking before create to prevent race conditions.
    """
    q = (
        select(func.count())
        .select_from(UserAccount)
        .where(
            UserAccount.deleted_at.is_(None),
            UserAccount.is_active.is_(True),
        )
    )
    if for_update:
        q = q.with_for_update()
    result = await session.execute(q)
    return result.scalar_one()


async def create_user(session: AsyncSession, user: UserAccount) -> UserAccount:
    session.add(user)
    await session.flush()
    result = await session.execute(select(UserAccount).where(UserAccount.user_id == user.user_id))
    return result.scalar_one()


async def update_user(
    session: AsyncSession, user: UserAccount, data: dict
) -> UserAccount:
    for key, value in data.items():
        setattr(user, key, value)
    await session.flush()
    await session.refresh(user)
    return user


async def list_roles(session: AsyncSession) -> list[Role]:
    result = await session.execute(select(Role).order_by(Role.role_name))
    return list(result.scalars().all())


async def get_role_by_id(session: AsyncSession, role_id: UUID) -> Role | None:
    result = await session.execute(
        select(Role).where(Role.role_id == role_id)
    )
    return result.scalar_one_or_none()
