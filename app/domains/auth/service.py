"""Auth business logic — login, token refresh, profile retrieval."""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    verify_password,
)
from app.domains.tenants.models import UserAccount


async def authenticate_user(
    email: str,
    password: str,
    session: AsyncSession,
) -> UserAccount | None:
    """Validate credentials and return the UserAccount, or None on failure."""
    result = await session.execute(
        select(UserAccount).where(
            UserAccount.email == email,
            UserAccount.is_active.is_(True),
            UserAccount.deleted_at.is_(None),
        )
    )
    user = result.scalar_one_or_none()
    if user is None:
        return None
    if not user.password_hash:
        return None
    if not verify_password(password, user.password_hash):
        return None

    # Update last_login_at
    user.last_login_at = datetime.now(timezone.utc)
    return user


def issue_tokens(user: UserAccount) -> dict[str, str]:
    """Create access + refresh token pair for a validated user."""
    access = create_access_token(
        user_id=user.user_id,
        tenant_id=user.tenant_id,
        role_name=user.role.role_name,
        email=user.email,
    )
    refresh = create_refresh_token(
        user_id=user.user_id,
        tenant_id=user.tenant_id,
    )
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer"}


async def refresh_access_token(
    refresh_token_str: str,
    session: AsyncSession,
) -> dict[str, str]:
    """Validate a refresh token and issue a new token pair."""
    payload = decode_token(refresh_token_str)

    if payload.get("type") != "refresh":
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type — expected refresh token",
        )

    user_id = UUID(payload["sub"])
    result = await session.execute(
        select(UserAccount).where(
            UserAccount.user_id == user_id,
            UserAccount.is_active.is_(True),
        )
    )
    user = result.scalar_one_or_none()
    if user is None:
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )

    return issue_tokens(user)


async def get_user_profile(
    user_id: UUID,
    session: AsyncSession,
) -> UserAccount | None:
    """Fetch full user profile for GET /auth/me."""
    result = await session.execute(
        select(UserAccount).where(UserAccount.user_id == user_id)
    )
    return result.scalar_one_or_none()
