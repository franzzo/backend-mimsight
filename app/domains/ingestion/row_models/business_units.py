"""Typed row contract for the BUSINESS_UNITS template."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedBusinessUnitRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    # Pre-generated UUID for new BUs; existing DB UUID for already-present BUs.
    # The loader uses this as the explicit PK when creating new records so that
    # child rows' parent_unit_id (resolved by the validator) matches the PK.
    business_unit_id: UUID
    unit_name: str
    unit_type: str
    unit_code: str | None = None
    parent_unit_name: str | None = None
    parent_unit_id: UUID | None = None  # resolved during validation
