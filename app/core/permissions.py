"""RBAC permission system implementing the 7-role matrix from the spec.

Roles (highest → lowest privilege):
  PLATFORM_ADMIN > TENANT_ADMIN > PROCUREMENT_MANAGER > PROCUREMENT_ANALYST
  > FINANCE_REVIEWER > EXECUTIVE_VIEWER > BUSINESS_UNIT_VIEWER

Access control rules implemented:
  R-ACC-01  Tenant data isolation (enforced at RLS + middleware layer)
  R-ACC-02  Business-unit scoping
  R-ACC-03  Cost data sensitivity
  R-ACC-04  Scenario management permissions
"""

from uuid import UUID

from fastapi import Depends, HTTPException, status

from app.core.security import CurrentUser, get_current_user

# Ordered from highest to lowest privilege
ROLE_HIERARCHY: list[str] = [
    "PLATFORM_ADMIN",
    "TENANT_ADMIN",
    "PROCUREMENT_MANAGER",
    "PROCUREMENT_ANALYST",
    "FINANCE_REVIEWER",
    "EXECUTIVE_VIEWER",
    "BUSINESS_UNIT_VIEWER",
]

# ---------------------------------------------------------------------------
# Role-level gating
# ---------------------------------------------------------------------------


def _role_rank(role_name: str) -> int:
    """Return numeric rank (lower = more privileged). Raises if unknown role."""
    try:
        return ROLE_HIERARCHY.index(role_name)
    except ValueError:
        return len(ROLE_HIERARCHY)  # unknown roles have lowest privilege


def require_role(*minimum_roles: str):
    """FastAPI dependency factory — ensures the user has at least one of the listed roles
    or any role that is more privileged in the hierarchy.

    Usage::

        @router.get("/admin", dependencies=[Depends(require_role("TENANT_ADMIN"))])
    """
    min_rank = min(_role_rank(r) for r in minimum_roles)

    async def _check(current_user: CurrentUser = Depends(get_current_user)):
        if _role_rank(current_user.role_name) > min_rank:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role_name}' is not permitted for this action",
            )
        return current_user

    return _check


# ---------------------------------------------------------------------------
# R-ACC-02  Business-unit scoping
# ---------------------------------------------------------------------------


def get_user_business_unit_filter(
    current_user: CurrentUser,
    assigned_business_units: list[UUID] | None,
) -> list[UUID] | None:
    """Return the list of BU IDs a user is restricted to, or None if unrestricted.

    ``assigned_business_units`` comes from the UserAccount row (loaded by the
    caller). If it is not None the user can only see data belonging to those BUs.
    """
    if current_user.role_name in ("PLATFORM_ADMIN", "TENANT_ADMIN"):
        return None  # unrestricted
    return assigned_business_units  # None means all; list means filtered


def enforce_bu_access(
    bu_id: UUID,
    bu_scope: list[UUID] | None,
) -> None:
    """Raise PermissionDenied if the user's BU scope excludes ``bu_id``.

    Call this on single-entity detail endpoints (BUG 5) to ensure
    BU-restricted users cannot access entities outside their scope.
    ``bu_scope`` is the return value of ``get_user_business_unit_filter``.
    """
    if bu_scope is not None and bu_id not in bu_scope:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Business-unit scoping restricts access to this resource",
        )


# ---------------------------------------------------------------------------
# R-ACC-03  Cost data sensitivity
# ---------------------------------------------------------------------------


def can_view_detailed_costs(role_name: str) -> bool:
    """EXECUTIVE_VIEWER sees summary only; BUSINESS_UNIT_VIEWER sees own unit only.
    All other roles see full cost detail.
    """
    return role_name not in ("EXECUTIVE_VIEWER", "BUSINESS_UNIT_VIEWER")


# ---------------------------------------------------------------------------
# R-ACC-04  Scenario management permissions
# ---------------------------------------------------------------------------

SCENARIO_CREATE_ROLES = {"PLATFORM_ADMIN", "TENANT_ADMIN", "PROCUREMENT_MANAGER", "PROCUREMENT_ANALYST"}
SCENARIO_EDIT_ROLES = {"PLATFORM_ADMIN", "TENANT_ADMIN", "PROCUREMENT_MANAGER"}
SCENARIO_DELETE_ROLES = {"PLATFORM_ADMIN", "TENANT_ADMIN"}
SCENARIO_APPROVE_ROLES = {"PLATFORM_ADMIN", "TENANT_ADMIN"}
SCENARIO_CLONE_ROLES = {
    "PLATFORM_ADMIN", "TENANT_ADMIN", "PROCUREMENT_MANAGER", "PROCUREMENT_ANALYST",
}


def check_scenario_permission(
    action: str,
    current_user: CurrentUser,
    scenario_creator_id: UUID | None = None,
) -> None:
    """Raise HTTPException if the user lacks permission for the scenario action.

    For *edit* and *delete*, the scenario creator is also allowed regardless of role
    (per spec R-ACC-04).
    """
    role = current_user.role_name
    is_creator = scenario_creator_id is not None and current_user.user_id == scenario_creator_id

    allowed = False
    if action == "create":
        allowed = role in SCENARIO_CREATE_ROLES
    elif action == "edit":
        allowed = role in SCENARIO_EDIT_ROLES or is_creator
    elif action == "delete":
        allowed = role in SCENARIO_DELETE_ROLES or is_creator
    elif action == "approve":
        allowed = role in SCENARIO_APPROVE_ROLES
    elif action == "clone":
        allowed = role in SCENARIO_CLONE_ROLES
    elif action == "view":
        allowed = True  # all roles can view (subject to BU scoping)

    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{role}' is not permitted to: {action} scenario",
        )
