"""Pydantic v2 schemas for authentication endpoints."""

from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class TokenRequest(BaseModel):
    """POST /auth/token — email + password login."""

    email: str = Field(..., description="User email address")
    password: str = Field(..., min_length=1, description="User password")


class RefreshRequest(BaseModel):
    """POST /auth/refresh — exchange a refresh token for a new access token."""

    refresh_token: str


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserProfile(BaseModel):
    user_id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    job_title: str | None = None
    office_location: str | None = None
    role_name: str
    assigned_business_units: list[UUID] | None = None
    is_active: bool

    model_config = {"from_attributes": True}
