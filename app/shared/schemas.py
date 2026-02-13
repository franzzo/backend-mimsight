"""Shared Pydantic v2 schemas: pagination, generic response wrappers."""

from decimal import Decimal
from typing import Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ApiResponseModel(BaseModel):
    """Base for manually-constructed response schemas (non-ORM).

    Serializes Decimal fields as JSON floats instead of strings so that
    frontend consumers receive proper numeric values.
    """

    model_config = ConfigDict(json_encoders={Decimal: float})


class ReadBaseModel(BaseModel):
    """Base for ORM-backed Read schemas.

    Combines ``from_attributes`` (ORM mode) with ``json_encoders``
    so Decimal fields serialise as JSON numbers, not strings.
    Also enables ``use_enum_values`` so enums serialize as clean string values.
    """

    model_config = ConfigDict(
        from_attributes=True,
        use_enum_values=True,  # Serialize enums as values, not "EnumClass.VALUE"
        json_encoders={Decimal: float}
    )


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
