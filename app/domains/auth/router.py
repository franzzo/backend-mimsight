"""Auth router — POST /auth/token, POST /auth/refresh, GET /auth/me."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_session
from app.core.security import CurrentUser, get_current_user
from app.domains.auth.schemas import (
    RefreshRequest,
    TokenRequest,
    TokenResponse,
    UserProfile,
)
from app.domains.auth.service import (
    authenticate_user,
    get_user_profile,
    issue_tokens,
    refresh_access_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/token", response_model=TokenResponse)
async def login(
    body: TokenRequest,
    session: AsyncSession = Depends(get_async_session),
):
    """Authenticate with email + password and receive JWT tokens."""
    user = await authenticate_user(body.email, body.password, session)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return issue_tokens(user)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    body: RefreshRequest,
    session: AsyncSession = Depends(get_async_session),
):
    """Exchange a refresh token for a new access + refresh token pair."""
    return await refresh_access_token(body.refresh_token, session)


@router.get("/me", response_model=UserProfile)
async def me(
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
):
    """Return the authenticated user's profile."""
    user = await get_user_profile(current_user.user_id, session)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    return UserProfile(
        user_id=user.user_id,
        tenant_id=user.tenant_id,
        email=user.email,
        full_name=user.full_name,
        job_title=user.job_title,
        office_location=user.office_location,
        role_name=user.role.role_name,
        assigned_business_units=user.assigned_business_units,
        is_active=user.is_active,
    )
