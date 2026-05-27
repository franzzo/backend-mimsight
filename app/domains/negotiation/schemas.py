"""Pydantic v2 schemas for NegotiationPlaybook, NegotiationEvent, NegotiationOutcome."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.shared.enums import (
    BatnaStrength,
    NegotiationEventType,
    OutcomeAssessment,
    PlaybookInstanceStatus,
    PlaybookScenarioType,
    StepOutcomeRating,
)
from app.shared.schemas import ApiResponseModel, ReadBaseModel


# ─── NegotiationPlaybook ─────────────────────────────────────────────────────


class PlaybookStepSchema(BaseModel):
    """Single step in a negotiation playbook."""
    milestone_offset_days: int = Field(..., ge=-1825, le=365)
    action: str = Field(..., min_length=1, max_length=500)
    responsible_role: str = Field(..., min_length=1, max_length=100)
    deliverable: str | None = Field(None, max_length=500)
    notes: str | None = None


class NegotiationPlaybookCreate(BaseModel):
    vendor_id: UUID | None = None
    scenario_type: PlaybookScenarioType
    playbook_name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    is_template: bool = False
    steps: list[PlaybookStepSchema] = Field(default_factory=list, min_length=1)


class NegotiationPlaybookUpdate(BaseModel):
    vendor_id: UUID | None = None
    scenario_type: PlaybookScenarioType | None = None
    playbook_name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = None
    is_template: bool | None = None
    steps: list[PlaybookStepSchema] | None = Field(default=None, min_length=1)
    is_active: bool | None = None


class NegotiationPlaybookRead(ReadBaseModel):
    playbook_id: UUID
    tenant_id: UUID
    vendor_id: UUID | None
    vendor_name: str | None
    scenario_type: PlaybookScenarioType
    playbook_name: str
    description: str | None
    is_template: bool
    steps: list[Any]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class NegotiationPlaybookDetailRead(NegotiationPlaybookRead):
    """Playbook with embedded vendor procurement and market intelligence."""
    # Procurement intel
    typical_discount_range_low: Decimal | None = None
    typical_discount_range_high: Decimal | None = None
    typical_annual_uplift_low: Decimal | None = None
    typical_annual_uplift_high: Decimal | None = None
    procurement_negotiation_leverage_notes: str | None = None
    # Market intel
    key_strengths: str | None = None
    key_limitations: str | None = None
    market_positioning: str | None = None
    # Portfolio insights — vendor risk context for playbook planning
    vendor_quadrant: str | None = None
    vendor_switching_difficulty: Decimal | None = None
    vendor_business_criticality: Decimal | None = None
    vendor_final_risk_score: Decimal | None = None
    # Adjusted BATNA and realistic discount target derived from switching difficulty
    adjusted_batna_strength: str | None = None  # STRONG | MODERATE | WEAK
    realistic_discount_target_pct: Decimal | None = None


# ─── NegotiationEvent ────────────────────────────────────────────────────────


class NegotiationEventCreate(BaseModel):
    event_type: NegotiationEventType
    event_date: date
    currency_code: str = Field(..., min_length=3, max_length=3)
    vendor_contact_id: UUID | None = None
    vendor_initial_ask: Decimal | None = None
    our_target: Decimal | None = None
    agreed_amount: Decimal | None = None
    discount_achieved_pct: Decimal | None = None
    leverage_used: list[str] = Field(default_factory=list)
    outcome_assessment: OutcomeAssessment | None = None
    notes: str | None = None
    lessons_learned: str | None = None
    linked_scenario_id: UUID | None = None
    pricing_model_code: str | None = None
    license_structure_code: str | None = None


class NegotiationEventUpdate(BaseModel):
    event_type: NegotiationEventType | None = None
    event_date: date | None = None
    currency_code: str | None = Field(None, min_length=3, max_length=3)
    vendor_contact_id: UUID | None = None
    vendor_initial_ask: Decimal | None = None
    our_target: Decimal | None = None
    agreed_amount: Decimal | None = None
    discount_achieved_pct: Decimal | None = None
    leverage_used: list[str] | None = None
    outcome_assessment: OutcomeAssessment | None = None
    notes: str | None = None
    lessons_learned: str | None = None
    linked_scenario_id: UUID | None = None
    pricing_model_code: str | None = None
    license_structure_code: str | None = None


class NegotiationEventRead(ReadBaseModel):
    event_id: UUID
    tenant_id: UUID
    contract_id: UUID
    contract_reference: str | None
    vendor_name: str | None
    event_type: NegotiationEventType
    event_date: date
    currency_code: str
    conducted_by: UUID
    conducted_by_name: str | None
    vendor_contact_id: UUID | None
    vendor_contact_name: str | None
    vendor_initial_ask: Decimal | None
    our_target: Decimal | None
    agreed_amount: Decimal | None
    discount_achieved_pct: Decimal | None
    leverage_used: list[str]
    outcome_assessment: OutcomeAssessment | None
    notes: str | None
    lessons_learned: str | None
    linked_scenario_id: UUID | None
    pricing_model_code: str | None
    license_structure_code: str | None
    created_at: datetime
    updated_at: datetime


# ─── NegotiationOutcome ──────────────────────────────────────────────────────


class NegotiationOutcomeCreate(BaseModel):
    vendor_id: UUID
    negotiation_year: int = Field(..., ge=2000, le=2100)
    currency_code: str = Field(..., min_length=3, max_length=3)
    starting_position: Decimal | None = None
    target_position: Decimal | None = None
    final_outcome: Decimal | None = None
    discount_from_ask_pct: Decimal | None = None
    discount_from_list_pct: Decimal | None = None
    tactics_used: list[str] = Field(default_factory=list)
    vendor_concessions: str | None = None
    duration_days: int | None = Field(None, ge=0)
    batna_strength_at_start: BatnaStrength | None = None
    outcome_rating: OutcomeAssessment
    playbook_id: UUID | None = None
    lessons_learned: str | None = None
    pricing_model_at_start: str | None = None
    pricing_model_agreed: str | None = None
    license_structure_at_start: str | None = None
    license_structure_agreed: str | None = None


class NegotiationOutcomeRead(ReadBaseModel):
    outcome_id: UUID
    tenant_id: UUID
    contract_id: UUID
    contract_reference: str | None
    vendor_id: UUID
    vendor_name: str | None
    negotiation_year: int
    currency_code: str
    starting_position: Decimal | None
    target_position: Decimal | None
    final_outcome: Decimal | None
    discount_from_ask_pct: Decimal | None
    discount_from_list_pct: Decimal | None
    tactics_used: list[str]
    vendor_concessions: str | None
    duration_days: int | None
    batna_strength_at_start: BatnaStrength | None
    outcome_rating: OutcomeAssessment
    conducted_by: UUID
    conducted_by_name: str | None
    playbook_id: UUID | None
    playbook_name: str | None
    lessons_learned: str | None
    pricing_model_at_start: str | None
    pricing_model_agreed: str | None
    license_structure_at_start: str | None
    license_structure_agreed: str | None
    created_at: datetime
    updated_at: datetime


# ─── Analysis Response Schemas ───────────────────────────────────────────────


class BatnaScoreRead(ApiResponseModel):
    """BATNA strength computation result."""
    contract_id: UUID
    batna_score: float
    batna_strength: BatnaStrength
    viable_alternatives_count: int
    overlap_score: float | None
    has_lock_in_clause: bool
    switching_cost_estimate: Decimal | None
    has_high_dependency: bool
    avg_utilisation_pct: float | None
    rationale: str
    # Vendor risk score context (Phase 4)
    vendor_quadrant: str | None = None
    vendor_business_criticality: Decimal | None = None
    vendor_final_risk_score: Decimal | None = None
    # p128: pricing model codes present on subscriptions under this contract
    pricing_model_codes: list[str] = Field(default_factory=list)


class LeverageTacticStat(ApiResponseModel):
    """Effectiveness statistics for a single leverage tactic."""
    tactic: str
    times_used: int
    excellent_or_good_count: int
    success_rate_pct: float


class LeverageEffectivenessRead(ApiResponseModel):
    """Aggregated leverage tactic effectiveness for a tenant."""
    tenant_id: UUID
    avg_discount_pct: float | None
    tactics: list[LeverageTacticStat]


class RenewalDecisionPackRead(ApiResponseModel):
    """Aggregated renewal decision data for a contract."""
    contract_id: UUID
    vendor_id: UUID
    vendor_name: str | None
    contract_reference: str | None
    annual_contract_value: Decimal | None
    contract_end_date: date | None
    notice_deadline_date: date | None
    latest_relationship_score: int | None
    strategic_importance: str | None
    overlap_count: int
    scenario_count: int
    negotiation_event_count: int
    latest_outcome: NegotiationOutcomeRead | None
    batna: BatnaScoreRead | None
    recent_events: list[NegotiationEventRead]
    # p128: distinct pricing model and license structure codes from contract subscriptions
    subscription_pricing_models: list[str] = Field(default_factory=list)
    subscription_license_structures: list[str] = Field(default_factory=list)


class VendorNegotiationSummary(ApiResponseModel):
    """Negotiation history summary for a vendor across all contracts."""
    vendor_id: UUID
    vendor_name: str | None
    total_negotiations: int
    avg_discount_from_ask_pct: float | None
    best_discount_from_ask_pct: float | None
    most_effective_tactics: list[str]
    outcomes: list[NegotiationOutcomeRead]
    # p128: average discount achieved grouped by pricing model at start of negotiation
    avg_discount_by_pricing_model: dict[str, float] = Field(default_factory=dict)


# ─── Playbook Instantiation (Persisted) ──────────────────────────────────────


class InstantiatePlaybookRequest(BaseModel):
    """Request body for instantiating a playbook against a specific contract."""
    contract_id: UUID


class InstantiatedPlaybookStepRead(ReadBaseModel):
    """A single persisted playbook step with completion tracking."""
    step_id: UUID
    step_order: int
    milestone_offset_days: int
    action_date: date | None
    action: str
    responsible_role: str
    deliverable: str | None
    notes: str | None
    is_completed: bool
    completed_at: datetime | None
    completed_by: UUID | None
    completed_by_name: str | None
    outcome: str | None
    outcome_rating: StepOutcomeRating | None


class InstantiatedPlaybookStepUpdate(BaseModel):
    """PATCH payload for updating a step's completion and outcome."""
    is_completed: bool | None = None
    outcome: str | None = None
    outcome_rating: StepOutcomeRating | None = None


class InstantiatedPlaybookRead(ReadBaseModel):
    """Persisted playbook instance with all steps and completion state."""
    instantiated_playbook_id: UUID
    tenant_id: UUID
    playbook_id: UUID
    playbook_name: str
    scenario_type: PlaybookScenarioType
    contract_id: UUID
    contract_reference: str | None
    contract_end_date: date | None
    status: PlaybookInstanceStatus
    total_steps: int
    completed_steps: int
    created_by: UUID | None
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime
    steps: list[InstantiatedPlaybookStepRead]


class InstantiatedPlaybookSummaryRead(ReadBaseModel):
    """Lightweight summary for list views (no step details)."""
    instantiated_playbook_id: UUID
    tenant_id: UUID
    playbook_id: UUID
    playbook_name: str
    scenario_type: PlaybookScenarioType
    contract_id: UUID
    contract_reference: str | None
    contract_end_date: date | None
    status: PlaybookInstanceStatus
    total_steps: int
    completed_steps: int
    created_by: UUID | None
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime
