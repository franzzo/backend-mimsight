"""Typed row contract for the VENDOR_CONTACTS template."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedVendorContactRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str
    vendor_id: UUID
    contact_name: str
    contact_role: str
    contact_title: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    is_primary: bool = False
    is_active: bool | None = None  # None = omitted — use DB default on INSERT, skip on UPDATE
    notes: str | None = None
