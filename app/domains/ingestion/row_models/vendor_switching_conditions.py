"""Typed row contract for the VENDOR_SWITCHING_CONDITIONS template."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ValidatedVendorSwitchingConditionRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    row_number: int
    vendor_name: str           # kept for error messages
    vendor_id: UUID            # resolved during validation
    usage_context: str         # validated against taxonomy_usage_contexts table
    switching_difficulty: str  # validated against SwitchingDifficulty enum
    context_notes: str | None = None
    existing_condition_id: UUID | None = None  # resolved during validation for upsert
