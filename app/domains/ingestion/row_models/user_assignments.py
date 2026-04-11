"""Typed row contract for the USER_ASSIGNMENTS template."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedUserAssignmentRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str
    vendor_id: UUID
    product_name: str
    product_id: UUID
    business_unit_name: str
    business_unit_id: UUID
    subscription_id: UUID          # resolved at validation time
    user_identifier: str
    user_name: str
    assigned_date: str             # ISO date string
    user_email: str | None = None
    user_department: str | None = None
    user_office_location: str | None = None
    user_business_unit: str | None = None
    user_business_unit_id: UUID | None = None  # resolved from user_business_unit name
    last_access_date: str | None = None
    access_frequency: str | None = None
    is_primary_user: bool = False
    removed_date: str | None = None
    notes: str | None = None
