"""Service layer for Tenant, BusinessUnit, UserAccount, TenantConfiguration.

Business rules, audit logging, permission checks.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from app.domains.tenants.schemas import BusinessUnitCostRollUp

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessRuleViolation, EntityNotFound
from app.core.security import CurrentUser, hash_password
from app.domains.tenants import repository as repo
from app.domains.tenants.models import (
    BusinessUnit,
    Role,
    Tenant,
    TenantConfiguration,
    UserAccount,
)
from app.domains.tenants.schemas import (
    BusinessUnitCreate,
    BusinessUnitTree,
    BusinessUnitUpdate,
    TenantAdminUpdate,
    TenantConfigurationUpdate,
    TenantCreate,
    TenantUpdate,
    UserCreate,
    UserUpdate,
)
from app.shared.audit import model_to_dict, write_audit_log


# ─── Tenant ──────────────────────────────────────────────────────────────────


async def get_tenant(session: AsyncSession, tenant_id: UUID) -> Tenant:
    tenant = await repo.get_tenant_by_id(session, tenant_id)
    if not tenant:
        raise EntityNotFound("Tenant", tenant_id)
    return tenant


async def update_tenant(
    session: AsyncSession,
    tenant_id: UUID,
    data: TenantUpdate,
    current_user: CurrentUser,
) -> Tenant:
    tenant = await get_tenant(session, tenant_id)
    old = model_to_dict(tenant)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return tenant
    tenant = await repo.update_tenant(session, tenant, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="tenant.update",
        entity_type="TENANT",
        entity_id=tenant.tenant_id,
        old_values=old,
        new_values=model_to_dict(tenant),
    )
    return tenant


async def create_tenant_admin(
    session: AsyncSession,
    data: TenantCreate,
    current_user: CurrentUser,
) -> Tenant:
    """PLATFORM_ADMIN creates a new tenant."""
    tenant = Tenant(**data.model_dump())
    tenant = await repo.create_tenant(session, tenant)
    # Create default configuration
    config = TenantConfiguration(tenant_id=tenant.tenant_id)
    await repo.create_tenant_configuration(session, config)
    await write_audit_log(
        session,
        tenant_id=tenant.tenant_id,
        user_id=current_user.user_id,
        action="tenant.create",
        entity_type="TENANT",
        entity_id=tenant.tenant_id,
        new_values=model_to_dict(tenant),
    )
    await write_audit_log(
        session,
        tenant_id=tenant.tenant_id,
        user_id=current_user.user_id,
        action="tenant_configuration.create",
        entity_type="TENANT_CONFIGURATION",
        entity_id=config.tenant_id,
        new_values=model_to_dict(config),
    )
    # Seed the 3 built-in negotiation playbook templates for the new tenant.
    # Local import avoids a circular dependency at module level.
    from app.domains.negotiation.service import seed_system_playbooks_for_tenant
    await seed_system_playbooks_for_tenant(session, tenant.tenant_id)

    # Initialise scoring config from the GENERIC preset so Portfolio Insights
    # works immediately after onboarding without a manual configuration step.
    # Local import avoids circular dependency: portfolio_insights.service
    # imports tenants.service.get_tenant at module level.
    from app.domains.portfolio_insights.service import initialise_tenant_scoring_config
    await initialise_tenant_scoring_config(session, tenant.tenant_id)

    return tenant


async def update_tenant_admin(
    session: AsyncSession,
    tenant_id: UUID,
    data: TenantAdminUpdate,
    current_user: CurrentUser,
) -> Tenant:
    """PLATFORM_ADMIN can update all tenant fields."""
    tenant = await get_tenant(session, tenant_id)
    old = model_to_dict(tenant)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return tenant
    tenant = await repo.update_tenant(session, tenant, updates)
    await write_audit_log(
        session,
        tenant_id=tenant.tenant_id,
        user_id=current_user.user_id,
        action="tenant.update",
        entity_type="TENANT",
        entity_id=tenant.tenant_id,
        old_values=old,
        new_values=model_to_dict(tenant),
    )
    return tenant


async def list_tenants_admin(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    search: str | None = None,
) -> tuple[list[Tenant], int]:
    return await repo.list_tenants(session, limit=limit, offset=offset, search=search)


# ─── TenantConfiguration ────────────────────────────────────────────────────


async def get_configuration(
    session: AsyncSession, tenant_id: UUID
) -> TenantConfiguration:
    config = await repo.get_tenant_configuration(session, tenant_id)
    if not config:
        raise EntityNotFound("TenantConfiguration", tenant_id)
    return config


async def update_configuration(
    session: AsyncSession,
    tenant_id: UUID,
    data: TenantConfigurationUpdate,
    current_user: CurrentUser,
) -> TenantConfiguration:
    config = await repo.get_tenant_configuration(session, tenant_id)
    if not config:
        raise EntityNotFound("TenantConfiguration", tenant_id)
    old = model_to_dict(config)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return config
    config = await repo.update_tenant_configuration(session, config, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="tenant_configuration.update",
        entity_type="TENANT_CONFIGURATION",
        entity_id=config.tenant_id,
        old_values=old,
        new_values=model_to_dict(config),
    )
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
) -> tuple[list[BusinessUnit], int]:
    return await repo.list_business_units(
        session, limit=limit, offset=offset, search=search, bu_ids=bu_ids, ids=ids
    )


async def get_business_unit(session: AsyncSession, bu_id: UUID) -> BusinessUnit:
    bu = await repo.get_business_unit_by_id(session, bu_id)
    if not bu:
        raise EntityNotFound("BusinessUnit", bu_id)
    return bu


async def create_business_unit(
    session: AsyncSession,
    data: BusinessUnitCreate,
    current_user: CurrentUser,
) -> BusinessUnit:
    if data.parent_unit_id:
        parent = await repo.get_business_unit_by_id(session, data.parent_unit_id)
        if not parent:
            raise EntityNotFound("BusinessUnit (parent)", data.parent_unit_id)

    bu = BusinessUnit(
        tenant_id=current_user.tenant_id,
        **data.model_dump(),
    )
    bu = await repo.create_business_unit(session, bu)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="business_unit.create",
        entity_type="BUSINESS_UNIT",
        entity_id=bu.business_unit_id,
        new_values=model_to_dict(bu),
    )
    return bu


async def update_business_unit(
    session: AsyncSession,
    bu_id: UUID,
    data: BusinessUnitUpdate,
    current_user: CurrentUser,
) -> BusinessUnit:
    bu = await get_business_unit(session, bu_id)
    old = model_to_dict(bu)

    if data.parent_unit_id is not None:
        if data.parent_unit_id == bu_id:
            raise BusinessRuleViolation("BU-SELF-REF", "A business unit cannot be its own parent")
        parent = await repo.get_business_unit_by_id(session, data.parent_unit_id)
        if not parent:
            raise EntityNotFound("BusinessUnit (parent)", data.parent_unit_id)
        # Detect transitive cycles: walk up from proposed parent to ensure we don't reach bu_id
        visited = {bu_id, data.parent_unit_id}
        current = parent
        while current.parent_unit_id is not None:
            if current.parent_unit_id in visited:
                raise BusinessRuleViolation(
                    "BU-CYCLE",
                    "Setting this parent would create a circular hierarchy",
                )
            visited.add(current.parent_unit_id)
            current = await repo.get_business_unit_by_id(session, current.parent_unit_id)
            if not current:
                break

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return bu
    bu = await repo.update_business_unit(session, bu, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="business_unit.update",
        entity_type="BUSINESS_UNIT",
        entity_id=bu.business_unit_id,
        old_values=old,
        new_values=model_to_dict(bu),
    )
    return bu


async def delete_business_unit(
    session: AsyncSession,
    bu_id: UUID,
    current_user: CurrentUser,
) -> None:
    bu = await get_business_unit(session, bu_id)
    active_subs = await repo.count_active_subscriptions_for_bu(session, bu_id)
    if active_subs > 0:
        raise BusinessRuleViolation(
            "BU-ACTIVE-SUBS",
            f"Cannot delete business unit with {active_subs} active subscription(s)",
        )
    old = model_to_dict(bu)
    bu.deleted_at = datetime.now(timezone.utc)
    await session.flush()
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="business_unit.delete",
        entity_type="BUSINESS_UNIT",
        entity_id=bu.business_unit_id,
        old_values=old,
    )


async def get_business_unit_tree(
    session: AsyncSession,
    *,
    bu_ids: list[UUID] | None = None,
) -> list[BusinessUnitTree]:
    """Build hierarchical tree of business units for current tenant."""
    all_bus = await repo.get_all_business_units_for_tenant(session)

    # Filter to only BUs the user has access to, if BU-scoped
    if bu_ids is not None:
        allowed = set(bu_ids)
        all_bus = [bu for bu in all_bus if bu.business_unit_id in allowed]

    bu_map: dict[UUID, BusinessUnitTree] = {}
    for bu in all_bus:
        bu_map[bu.business_unit_id] = BusinessUnitTree.model_validate(bu)

    roots: list[BusinessUnitTree] = []
    for bu_tree in bu_map.values():
        if bu_tree.parent_unit_id and bu_tree.parent_unit_id in bu_map:
            bu_map[bu_tree.parent_unit_id].children.append(bu_tree)
        else:
            roots.append(bu_tree)

    return roots


async def get_business_unit_cost_rollup(
    session: AsyncSession,
) -> list["BusinessUnitCostRollUp"]:
    """Compute cost roll-up for each BU including descendant costs."""
    from app.domains.tenants.schemas import BusinessUnitCostRollUp

    all_bus = await repo.get_all_business_units_for_tenant(session)
    # Get direct costs per BU
    bu_costs = await repo.get_bu_direct_costs(session)

    # Build parent→children map
    children_map: dict[UUID, list[UUID]] = {}
    bu_name_map: dict[UUID, str] = {}
    for bu in all_bus:
        bu_name_map[bu.business_unit_id] = bu.unit_name
        if bu.parent_unit_id:
            children_map.setdefault(bu.parent_unit_id, []).append(bu.business_unit_id)

    def _rollup(bu_id: UUID, visited: set[UUID] | None = None) -> tuple[Decimal, int]:
        """Recursively compute total cost and subscription count for bu_id + descendants."""
        if visited is None:
            visited = set()
        if bu_id in visited:
            return Decimal("0"), 0  # break cycle in legacy data
        visited.add(bu_id)
        direct = bu_costs.get(bu_id, (Decimal("0"), 0))
        total_cost = direct[0]
        total_count = direct[1]
        for child_id in children_map.get(bu_id, []):
            child_cost, child_count = _rollup(child_id, visited)
            total_cost += child_cost
            total_count += child_count
        return total_cost, total_count

    results = []
    for bu in all_bus:
        direct_cost, direct_count = bu_costs.get(bu.business_unit_id, (Decimal("0"), 0))
        rollup_cost, rollup_count = _rollup(bu.business_unit_id)
        results.append(BusinessUnitCostRollUp(
            business_unit_id=bu.business_unit_id,
            unit_name=bu.unit_name,
            direct_annual_cost=direct_cost,
            rollup_annual_cost=rollup_cost,
            subscription_count=direct_count,
            rollup_subscription_count=rollup_count,
        ))
    return results


# ─── User ───────────────────────────────────────────────────────────────────


async def list_users(
    session: AsyncSession,
    *,
    limit: int | None = 50,
    offset: int = 0,
    search: str | None = None,
) -> tuple[list[UserAccount], int]:
    return await repo.list_users(session, limit=limit, offset=offset, search=search)


async def list_roles(session: AsyncSession) -> list[Role]:
    return await repo.list_roles(session)


async def get_user(session: AsyncSession, user_id: UUID) -> UserAccount:
    user = await repo.get_user_by_id(session, user_id)
    if not user:
        raise EntityNotFound("User", user_id)
    return user


async def create_user(
    session: AsyncSession,
    tenant_id: UUID,
    data: UserCreate,
    current_user: CurrentUser,
) -> UserAccount:
    # Check max_users limit
    tenant = await repo.get_tenant_by_id(session, tenant_id)
    if not tenant:
        raise EntityNotFound("Tenant", tenant_id)

    active_count = await repo.count_active_users_for_tenant(session, for_update=True)
    if active_count >= tenant.max_users:
        raise BusinessRuleViolation(
            "TENANT-MAX-USERS",
            f"Tenant user limit reached ({tenant.max_users}). Cannot create new user.",
        )

    # Check email uniqueness within tenant
    existing = await repo.get_user_by_email(session, data.email)
    if existing:
        raise BusinessRuleViolation(
            "USER-EMAIL-DUP",
            f"A user with email '{data.email}' already exists in this tenant",
        )

    # Validate role exists
    role = await repo.get_role_by_id(session, data.role_id)
    if not role:
        raise EntityNotFound("Role", data.role_id)

    # Validate assigned_business_units reference real, active BUs in this tenant
    if data.assigned_business_units:
        for bu_uuid in data.assigned_business_units:
            bu = await repo.get_business_unit_by_id(session, bu_uuid)
            if not bu:
                raise EntityNotFound("BusinessUnit (assigned)", bu_uuid)

    user = UserAccount(
        tenant_id=tenant_id,
        email=data.email,
        full_name=data.full_name,
        job_title=data.job_title,
        office_location=data.office_location,
        role_id=data.role_id,
        assigned_business_units=data.assigned_business_units,
        password_hash=hash_password(data.password),
    )
    user = await repo.create_user(session, user)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="user.create",
        entity_type="USER",
        entity_id=user.user_id,
        new_values=model_to_dict(user, exclude={"password_hash"}),
    )
    return user


async def update_user(
    session: AsyncSession,
    user_id: UUID,
    data: UserUpdate,
    current_user: CurrentUser,
) -> UserAccount:
    user = await get_user(session, user_id)
    old = model_to_dict(user, exclude={"password_hash"})

    if data.role_id is not None:
        role = await repo.get_role_by_id(session, data.role_id)
        if not role:
            raise EntityNotFound("Role", data.role_id)

    # Validate assigned_business_units if provided
    if data.assigned_business_units is not None:
        for bu_uuid in data.assigned_business_units:
            bu = await repo.get_business_unit_by_id(session, bu_uuid)
            if not bu:
                raise EntityNotFound("BusinessUnit (assigned)", bu_uuid)

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return user
    user = await repo.update_user(session, user, updates)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="user.update",
        entity_type="USER",
        entity_id=user.user_id,
        old_values=old,
        new_values=model_to_dict(user, exclude={"password_hash"}),
    )
    return user


async def delete_user(
    session: AsyncSession,
    user_id: UUID,
    current_user: CurrentUser,
) -> None:
    """Soft-delete (deactivate) a user."""
    user = await get_user(session, user_id)
    old = model_to_dict(user, exclude={"password_hash"})
    user.deleted_at = datetime.now(timezone.utc)
    user.is_active = False
    await session.flush()
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="user.delete",
        entity_type="USER",
        entity_id=user.user_id,
        old_values=old,
    )
