"""Typed row contract for the USAGE_DATA template."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedUsageDataRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str
    vendor_id: UUID
    product_name: str
    product_id: UUID
    business_unit_name: str
    business_unit_id: UUID
    period_start: str             # ISO date string
    period_end: str               # ISO date string
    usage_type: str
    usage_value: Decimal
    licensed_capacity: Decimal | None
    data_source: str
    confidence_level: str
    notes: str | None
    confidence_reason: str | None = None
