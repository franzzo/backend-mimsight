"""Shared Pydantic v2 schemas: pagination, generic response wrappers."""

from typing import Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response wrapper used by all list endpoints."""

    items: list[T]
    total: int
    limit: int
    offset: int


class PaginationParams(BaseModel):
    """Common query parameters for list endpoints."""

    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)
    search: str | None = None
    sort_by: str | None = None
    sort_dir: str = Field(default="asc", pattern="^(asc|desc)$")


class MessageResponse(BaseModel):
    """Simple message response for delete operations etc."""

    detail: str
