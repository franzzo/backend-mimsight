"""Typed row contract for the VENDOR_NOTES template."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedVendorNoteRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str
    vendor_id: UUID
    note_type: str
    note_content: str
