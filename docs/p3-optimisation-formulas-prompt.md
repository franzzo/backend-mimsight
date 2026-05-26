# Claude Code Instruction Prompt — Implement P3 Optimisation Formulas

## Task

Implement four net-new cost optimisation formulas in `backend/app/domains/costs/`.
All changes are confined to that domain plus one new Alembic migration.
Do not touch any other domain, file, or migration.

Read the design rationale at `backend/docs/p3-optimisation-formulas-design.md`
for full context. This prompt contains only the implementation instructions.

---

## Step 0 — Read these files before writing a single line of code

Read all six in full. Do not skip any. The implementation must be grounded in
the current state of these files, not assumed from their names.

1. `backend/CLAUDE.md` — mandatory conventions (re-select rule, RLS pattern,
   cross-domain import rules, inline import rule, schema base classes)
2. `backend/app/domains/costs/models.py` — current ORM models
3. `backend/app/domains/costs/schemas.py` — current Pydantic schemas
4. `backend/app/domains/costs/repository.py` — current repository functions
5. `backend/app/domains/costs/service.py` — current service functions,
   especially `get_optimisation_opportunity()` (line 535–717)
6. `backend/app/domains/costs/router.py` — current router endpoints

Also read these for cross-domain context:
7. `backend/app/domains/usage/models.py` — `UsageMetric`, `UsageRecord` columns
8. `backend/app/domains/contracts/models.py` — `SubscriptionUserAssignment` columns

---

## Step 1 — Add `SubscriptionPricingTier` to `costs/models.py`

### Import change (line 7)

Replace:
```python
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Numeric, String, Uuid
```
With:
```python
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Uuid
```

Also add to the imports from `app.shared.models`:
```python
from app.shared.models import SoftDeleteMixin, TenantScopedMixin, TimestampMixin, new_uuid, utcnow
```
(Check what is already imported and add only what is missing.)

### New class — append at the end of `costs/models.py`

```python
class SubscriptionPricingTier(TimestampMixin, SoftDeleteMixin, TenantScopedMixin, Base):
    __tablename__ = "subscription_pricing_tiers"

    tier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=new_uuid,
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("subscriptions.subscription_id"),
        nullable=False,
        index=True,
    )
    tier_rank: Mapped[int] = mapped_column(
        Integer, nullable=False,
    )
    tier_name: Mapped[str] = mapped_column(
        String(255), nullable=False,
    )
    lower_bound: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), nullable=True,
    )
    upper_bound: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 4), nullable=True,
    )
    tier_cost: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False,
    )
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False,
    )
    unit: Mapped[str] = mapped_column(
        String(100), nullable=False,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("user_accounts.user_id"), nullable=True,
    )
```

Do NOT add a `relationship()` back to `Subscription` — that would cross the
costs/contracts domain boundary at the model layer without a TYPE_CHECKING guard.

---

## Step 2 — Create migration `p128`

**File:** `backend/migrations/versions/p128a1b2c3d4e5_add_subscription_pricing_tiers.py`  
**`down_revision`:** `"p127a1b2c3d4e5"`

```python
"""Add subscription_pricing_tiers for TIERED pricing tier-downgrade savings (P3).

Revision ID: p128a1b2c3d4e5
Revises: p127a1b2c3d4e5
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from alembic import op

revision: str = "p128a1b2c3d4e5"
down_revision: str | tuple | None = "p127a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.create_table(
        "subscription_pricing_tiers",
        sa.Column("tier_id",         PGUUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id",       PGUUID(as_uuid=True),
                  sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column("subscription_id", PGUUID(as_uuid=True),
                  sa.ForeignKey("subscriptions.subscription_id"), nullable=False),
        sa.Column("tier_rank",       sa.Integer,        nullable=False),
        sa.Column("tier_name",       sa.String(255),    nullable=False),
        sa.Column("lower_bound",     sa.Numeric(20, 4), nullable=True),
        sa.Column("upper_bound",     sa.Numeric(20, 4), nullable=True),
        sa.Column("tier_cost",       sa.Numeric(15, 2), nullable=False),
        sa.Column("currency_code",   sa.String(3),      nullable=False),
        sa.Column("unit",            sa.String(100),    nullable=False),
        sa.Column("created_at",      sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at",      sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at",      sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by",      PGUUID(as_uuid=True),
                  sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("updated_by",      PGUUID(as_uuid=True),
                  sa.ForeignKey("user_accounts.user_id"), nullable=True),
    )
    op.create_index(
        "ix_sub_pricing_tiers_subscription_id",
        "subscription_pricing_tiers",
        ["subscription_id"],
    )

    for table in ["subscription_pricing_tiers"]:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"""
            CREATE POLICY tenant_isolation_policy ON {table}
                USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
                WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
        """)
        op.execute(f"""
            CREATE POLICY superuser_bypass_policy ON {table}
                FOR ALL TO mktintel USING (true) WITH CHECK (true);
        """)


def downgrade() -> None:
    for table in ["subscription_pricing_tiers"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
    op.drop_index("ix_sub_pricing_tiers_subscription_id", "subscription_pricing_tiers")
    op.drop_table("subscription_pricing_tiers")
```

---

## Step 3 — Update `costs/schemas.py`

### 3a — New imports (add if not already present)

```python
from app.shared.schemas import ApiResponseModel, ReadBaseModel
```
(Already present — check before adding.)

### 3b — Add after the existing `DiscountBandAlert` class

```python
class SubscriptionPricingTierCreate(BaseModel):
    tier_rank: int
    tier_name: str
    lower_bound: Decimal | None = None
    upper_bound: Decimal | None = None
    tier_cost: Decimal = Field(..., gt=Decimal("0"))
    currency_code: str = Field(..., min_length=3, max_length=3)
    unit: str


class SubscriptionPricingTierRead(ReadBaseModel):
    tier_id: UUID
    subscription_id: UUID
    tier_rank: int
    tier_name: str
    lower_bound: Decimal | None
    upper_bound: Decimal | None
    tier_cost: Decimal
    currency_code: str
    unit: str


class UnusedComponentSavings(ApiResponseModel):
    subscription_id: UUID
    vendor_name: str
    product_name: str
    pricing_model: str
    component_label: str
    licensed_count: int
    active_count: int
    inactive_count: int
    cost_per_unit: Decimal
    currency_code: str
    estimated_savings: Decimal
    normalised_savings: Decimal | None = None
    reporting_currency: str


class EnterpriseDowngradeCandidate(ApiResponseModel):
    subscription_id: UUID
    vendor_name: str
    product_name: str
    annual_cost: Decimal
    currency_code: str
    active_bu_count: int
    note: str


class TieredDowngradeCandidate(ApiResponseModel):
    subscription_id: UUID
    vendor_name: str
    product_name: str
    annual_cost: Decimal
    currency_code: str
    latest_utilisation_pct: Decimal
    tier_data_available: bool
    estimated_savings: Decimal | None = None
    normalised_savings: Decimal | None = None
    reporting_currency: str
    note: str
```

### 3c — Extend `OptimisationOpportunityRead`

Add these fields to the existing `OptimisationOpportunityRead` class (after
`dormant_subscription_savings`, before `benchmark_category`):

```python
    unused_module_savings: Decimal = Decimal("0")
    unused_feed_savings: Decimal = Decimal("0")
    tiered_downgrade_savings: Decimal = Decimal("0")
    unused_component_details: list[UnusedComponentSavings] = []
    enterprise_downgrade_candidates: list[EnterpriseDowngradeCandidate] = []
    tiered_downgrade_candidates: list[TieredDowngradeCandidate] = []
```

### 3d — Update service.py import block for new schemas

In `costs/service.py`, the import block at lines 23–33 imports from
`costs.schemas`. Extend it to include the five new classes:

```python
from app.domains.costs.schemas import (
    CostSummaryRead,
    DiscountBandAlert,
    EnterpriseDowngradeCandidate,
    NormalisedCostRead,
    OptimisationOpportunityRead,
    PerUserCostRead,
    SpendSummaryByBU,
    SpendSummaryByLicenseStructure,
    SpendSummaryByPricingModel,
    SpendSummaryByVendor,
    SubscriptionPricingTierCreate,
    SubscriptionPricingTierRead,
    TieredDowngradeCandidate,
    UnusedComponentSavings,
)
```

Also extend the `costs/models.py` import in `service.py` (line 22):
```python
from app.domains.costs.models import TenantFxRate, SubscriptionPricingTier
```

---

## Step 4 — Update `costs/repository.py`

### 4a — Replace the imports block (lines 1–17) with

```python
"""Repository layer for Cost Engine (TenantFxRate + cost analytics queries).

All SQL lives here — never in service or router.
"""

from datetime import date as date_type, datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from decimal import Decimal

from app.domains.contracts.models import (
    Contract,
    Subscription,
    SubscriptionCostComponent,
    SubscriptionCostHistory,
    SubscriptionUserAssignment,  # cross-domain JOIN dependency
)
from app.domains.costs.models import TenantFxRate, SubscriptionPricingTier
from app.domains.usage.models import UsageMetric, UsageRecord  # cross-domain JOIN dependency
from app.domains.vendors.models import Vendor  # cross-domain JOIN dependency
```

### 4b — Append six new functions after the existing `get_avg_discount_pct_by_vendor()` function

#### Function 1 — `get_module_feed_usage_counts`

```python
async def get_module_feed_usage_counts(
    session: AsyncSession,
    subscription_ids: list[UUID],
    breakdown_dimension: str,
    cutoff_date: date_type,
) -> dict[UUID, int]:
    """Count distinct active breakdown_values per subscription since cutoff_date.

    Only subscriptions that HAVE breakdown data appear in the result.
    Absent subscription_id = no breakdown data recorded — callers must skip,
    not treat as zero, to avoid fabricating savings from missing ingestion data.
    """
    if not subscription_ids:
        return {}
    q = (
        select(
            UsageMetric.subscription_id,
            func.count(func.distinct(UsageMetric.breakdown_value)).label("active_count"),
        )
        .where(
            UsageMetric.subscription_id.in_(subscription_ids),
            UsageMetric.breakdown_dimension == breakdown_dimension,
            UsageMetric.period_date >= cutoff_date,
            UsageMetric.metric_value > 0,
            UsageMetric.breakdown_value.isnot(None),
        )
        .group_by(UsageMetric.subscription_id)
    )
    result = await session.execute(q)
    return {row[0]: row[1] for row in result.all()}
```

#### Function 2 — `get_enterprise_wide_bu_counts`

```python
async def get_enterprise_wide_bu_counts(
    session: AsyncSession,
    subscription_ids: list[UUID],
) -> dict[UUID, int]:
    """Count distinct active business_unit_ids per subscription from user assignments.

    Active = removed_date IS NULL. Only assignments with a non-NULL business_unit_id
    are counted — unassigned BU slots are ignored.
    """
    if not subscription_ids:
        return {}
    q = (
        select(
            SubscriptionUserAssignment.subscription_id,
            func.count(
                func.distinct(SubscriptionUserAssignment.business_unit_id)
            ).label("bu_count"),
        )
        .where(
            SubscriptionUserAssignment.subscription_id.in_(subscription_ids),
            SubscriptionUserAssignment.removed_date.is_(None),
            SubscriptionUserAssignment.business_unit_id.isnot(None),
            SubscriptionUserAssignment.deleted_at.is_(None),
        )
        .group_by(SubscriptionUserAssignment.subscription_id)
    )
    result = await session.execute(q)
    return {row[0]: row[1] for row in result.all()}
```

#### Function 3 — `get_tiered_subscription_usage`

```python
async def get_tiered_subscription_usage(
    session: AsyncSession,
    subscription_ids: list[UUID],
) -> dict[UUID, dict]:
    """Return the latest usage_value, utilisation_pct, and licensed_capacity
    from usage_records for each subscription, keyed by subscription_id.

    Only subscriptions with at least one record where utilisation_pct IS NOT NULL
    appear in the result.
    """
    if not subscription_ids:
        return {}
    from sqlalchemy import Integer
    ranked = (
        select(
            UsageRecord.subscription_id,
            UsageRecord.usage_value,
            UsageRecord.utilisation_pct,
            UsageRecord.licensed_capacity,
            func.row_number().over(
                partition_by=UsageRecord.subscription_id,
                order_by=UsageRecord.period_end.desc(),
            ).label("rn"),
        )
        .where(
            UsageRecord.subscription_id.in_(subscription_ids),
            UsageRecord.utilisation_pct.isnot(None),
        )
        .subquery()
    )
    q = select(
        ranked.c.subscription_id,
        ranked.c.usage_value,
        ranked.c.utilisation_pct,
        ranked.c.licensed_capacity,
    ).where(ranked.c.rn == 1)
    result = await session.execute(q)
    return {
        row[0]: {
            "usage_value": row[1],
            "utilisation_pct": row[2],
            "licensed_capacity": row[3],
        }
        for row in result.all()
    }
```

#### Function 4 — `get_pricing_tiers_batch`

```python
async def get_pricing_tiers_batch(
    session: AsyncSession,
    subscription_ids: list[UUID],
) -> dict[UUID, list[SubscriptionPricingTier]]:
    """Return all non-deleted pricing tiers for a set of subscriptions,
    grouped by subscription_id and sorted by tier_rank ascending.
    """
    if not subscription_ids:
        return {}
    result = await session.execute(
        select(SubscriptionPricingTier)
        .where(
            SubscriptionPricingTier.subscription_id.in_(subscription_ids),
            SubscriptionPricingTier.deleted_at.is_(None),
        )
        .order_by(
            SubscriptionPricingTier.subscription_id,
            SubscriptionPricingTier.tier_rank.asc(),
        )
    )
    rows = list(result.scalars().all())
    grouped: dict[UUID, list[SubscriptionPricingTier]] = {}
    for tier in rows:
        grouped.setdefault(tier.subscription_id, []).append(tier)
    return grouped
```

#### Function 5 — `create_pricing_tier`

```python
async def create_pricing_tier(
    session: AsyncSession,
    tier: SubscriptionPricingTier,
) -> SubscriptionPricingTier:
    session.add(tier)
    await session.flush()
    result = await session.execute(
        select(SubscriptionPricingTier).where(
            SubscriptionPricingTier.tier_id == tier.tier_id
        )
    )
    return result.scalar_one()
```

#### Function 6 — `get_pricing_tier_by_id` + `soft_delete_pricing_tier`

```python
async def get_pricing_tier_by_id(
    session: AsyncSession,
    tier_id: UUID,
) -> SubscriptionPricingTier | None:
    result = await session.execute(
        select(SubscriptionPricingTier).where(
            SubscriptionPricingTier.tier_id == tier_id,
            SubscriptionPricingTier.deleted_at.is_(None),
        )
    )
    return result.scalar_one_or_none()


async def soft_delete_pricing_tier(
    session: AsyncSession,
    tier: SubscriptionPricingTier,
) -> None:
    from datetime import timezone
    tier.deleted_at = datetime.now(timezone.utc)
    await session.flush()
```

---

## Step 5 — Update `costs/service.py`

### 5a — Add pure helper `_compute_tier_downgrade_savings`

Insert this function immediately before `get_optimisation_opportunity()` (i.e.
before line 535):

```python
def _compute_tier_downgrade_savings(
    usage_row: dict,
    tiers: list,
) -> "Decimal | None":
    """Return the annual saving from stepping down one pricing tier, or None.

    Returns None when: no usage_value, no tier rows, usage already on the
    lowest tier, usage does not fit within the lower tier's ceiling, or the
    computed saving is not positive.
    """
    usage_val = usage_row.get("usage_value")
    if usage_val is None or not tiers:
        return None
    tiers_asc = sorted(tiers, key=lambda t: t.tier_rank)
    current = None
    for t in tiers_asc:
        lb = t.lower_bound or Decimal("0")
        ub = t.upper_bound
        if usage_val >= lb and (ub is None or usage_val <= ub):
            current = t
            break
    if current is None or current.tier_rank == 1:
        return None
    lower = next(
        (t for t in tiers_asc if t.tier_rank == current.tier_rank - 1), None
    )
    if lower is None:
        return None
    if lower.upper_bound is not None and usage_val > lower.upper_bound:
        return None
    savings = current.tier_cost - lower.tier_cost
    return savings if savings > Decimal("0") else None
```

### 5b — Inside `get_optimisation_opportunity()`: extend the schema import

Add `SubscriptionPricingTier` to the `costs.models` import at line 22 (service.py):
```python
from app.domains.costs.models import TenantFxRate, SubscriptionPricingTier
```

### 5c — Inside `get_optimisation_opportunity()`: batch subscription names

After the line `all_subs = await repo.get_all_active_subscriptions(session)`
(currently used for the total spend loop near line 655), add a batch name
lookup so the new alert schemas can carry `vendor_name` and `product_name`.
The lookup should reuse the same `contract_repo.get_subscription_names_batch()`
pattern already used in `get_per_user_costs()` and `get_normalised_costs()`.

Add inline import inside `get_optimisation_opportunity()`:
```python
from app.domains.contracts import repository as contract_repo
```

Then after fetching `all_subs`:
```python
all_sub_names = await contract_repo.get_subscription_names_batch(
    session, [s.subscription_id for s in all_subs]
)
```

### 5d — Three new savings blocks

Insert the following three blocks immediately after the dormant costs block
(after line 649, before the `# ── Total optimisation` comment at line 651).

#### Block A — Unused module savings (MODULE_BASED)

```python
    # ── Unused-module savings (R-CST-P3-A) — MODULE_BASED only ───────────────
    # Counts distinct active modules from usage_metrics breakdown data.
    # Skips subscriptions with no breakdown data to avoid fabricating savings.
    import calendar as _cal
    _ref = date_type.today()
    _y, _m = _ref.year, _ref.month - config.dormant_threshold_months
    while _m <= 0:
        _m += 12
        _y -= 1
    _cutoff = date_type(_y, _m, min(_ref.day, _cal.monthrange(_y, _m)[1]))

    unused_module_savings = Decimal("0")
    unused_feed_savings = Decimal("0")
    unused_component_details: list[UnusedComponentSavings] = []

    module_subs = [
        s for s in all_subs
        if s.pricing_model == "MODULE_BASED"
        and s.licensed_seats is not None
        and s.licensed_seats > 0
        and s.annual_cost > 0
    ]
    if module_subs:
        module_counts = await repo.get_module_feed_usage_counts(
            session,
            [s.subscription_id for s in module_subs],
            "module",
            _cutoff,
        )
        for sub in module_subs:
            active_count = module_counts.get(sub.subscription_id)
            if active_count is None:
                continue
            inactive = sub.licensed_seats - active_count
            if inactive <= 0:
                continue
            normalised_annual, ok = await _normalise_sub_cost(
                session, sub, reporting_currency, config, unconverted_currencies,
            )
            if not ok:
                unconverted_count += 1
                continue
            normalised_per_unit = normalised_annual / Decimal(sub.licensed_seats)
            normalised_savings = (
                Decimal(inactive) * normalised_per_unit * volume_discount_factor
            ).quantize(Decimal("0.01"))
            unused_module_savings += normalised_savings
            _names = all_sub_names.get(sub.subscription_id, {})
            unused_component_details.append(
                UnusedComponentSavings(
                    subscription_id=sub.subscription_id,
                    vendor_name=_names.get("vendor_name") or "Unknown",
                    product_name=_names.get("product_name") or "Unknown",
                    pricing_model="MODULE_BASED",
                    component_label="module",
                    licensed_count=sub.licensed_seats,
                    active_count=active_count,
                    inactive_count=inactive,
                    cost_per_unit=(sub.annual_cost / Decimal(sub.licensed_seats)).quantize(Decimal("0.01")),
                    currency_code=sub.currency_code,
                    estimated_savings=(Decimal(inactive) * (sub.annual_cost / Decimal(sub.licensed_seats))).quantize(Decimal("0.01")),
                    normalised_savings=normalised_savings,
                    reporting_currency=reporting_currency,
                )
            )
```

#### Block B — Unused feed savings (PER_DATASET)

```python
    # ── Unused-feed savings (R-CST-P3-B) — PER_DATASET only ──────────────────
    feed_subs = [
        s for s in all_subs
        if s.pricing_model == "PER_DATASET"
        and s.licensed_seats is not None
        and s.licensed_seats > 0
        and s.annual_cost > 0
    ]
    if feed_subs:
        feed_counts = await repo.get_module_feed_usage_counts(
            session,
            [s.subscription_id for s in feed_subs],
            "feed",
            _cutoff,
        )
        for sub in feed_subs:
            active_count = feed_counts.get(sub.subscription_id)
            if active_count is None:
                continue
            inactive = sub.licensed_seats - active_count
            if inactive <= 0:
                continue
            normalised_annual, ok = await _normalise_sub_cost(
                session, sub, reporting_currency, config, unconverted_currencies,
            )
            if not ok:
                unconverted_count += 1
                continue
            normalised_per_unit = normalised_annual / Decimal(sub.licensed_seats)
            normalised_savings = (
                Decimal(inactive) * normalised_per_unit * volume_discount_factor
            ).quantize(Decimal("0.01"))
            unused_feed_savings += normalised_savings
            _names = all_sub_names.get(sub.subscription_id, {})
            unused_component_details.append(
                UnusedComponentSavings(
                    subscription_id=sub.subscription_id,
                    vendor_name=_names.get("vendor_name") or "Unknown",
                    product_name=_names.get("product_name") or "Unknown",
                    pricing_model="PER_DATASET",
                    component_label="feed",
                    licensed_count=sub.licensed_seats,
                    active_count=active_count,
                    inactive_count=inactive,
                    cost_per_unit=(sub.annual_cost / Decimal(sub.licensed_seats)).quantize(Decimal("0.01")),
                    currency_code=sub.currency_code,
                    estimated_savings=(Decimal(inactive) * (sub.annual_cost / Decimal(sub.licensed_seats))).quantize(Decimal("0.01")),
                    normalised_savings=normalised_savings,
                    reporting_currency=reporting_currency,
                )
            )
```

#### Block C — ENTERPRISE_WIDE downgrade candidates (alert-only)

```python
    # ── ENTERPRISE_WIDE → DEPARTMENTAL candidates (R-CST-P3-C) — alert only ──
    # No savings quantum: no departmental equivalent pricing exists in the DB.
    # Flags subscriptions where all active user assignments belong to one BU.
    enterprise_downgrade_candidates: list[EnterpriseDowngradeCandidate] = []
    ew_subs = [s for s in all_subs if s.license_structure == "ENTERPRISE_WIDE"]
    if ew_subs:
        bu_counts = await repo.get_enterprise_wide_bu_counts(
            session, [s.subscription_id for s in ew_subs]
        )
        for sub in ew_subs:
            bu_count = bu_counts.get(sub.subscription_id, 0)
            if bu_count == 1:
                _names = all_sub_names.get(sub.subscription_id, {})
                enterprise_downgrade_candidates.append(
                    EnterpriseDowngradeCandidate(
                        subscription_id=sub.subscription_id,
                        vendor_name=_names.get("vendor_name") or "Unknown",
                        product_name=_names.get("product_name") or "Unknown",
                        annual_cost=sub.annual_cost,
                        currency_code=sub.currency_code,
                        active_bu_count=1,
                        note=(
                            "ENTERPRISE_WIDE licence used by a single business unit — "
                            "review for DEPARTMENTAL licence downgrade at next renewal."
                        ),
                    )
                )
```

#### Block D — TIERED downgrade candidates

```python
    # ── TIERED tier-downgrade candidates (R-CST-P3-D) ────────────────────────
    # Quantum computed when subscription_pricing_tiers rows exist and usage
    # fits within a lower tier. Alert-only when tier data is absent.
    tiered_downgrade_savings = Decimal("0")
    tiered_downgrade_candidates: list[TieredDowngradeCandidate] = []
    tiered_subs = [s for s in all_subs if s.pricing_model == "TIERED"]
    if tiered_subs:
        tiered_ids = [s.subscription_id for s in tiered_subs]
        tiered_usage = await repo.get_tiered_subscription_usage(session, tiered_ids)
        pricing_tiers = await repo.get_pricing_tiers_batch(session, tiered_ids)
        for sub in tiered_subs:
            usage_row = tiered_usage.get(sub.subscription_id)
            if usage_row is None:
                continue
            util_pct = usage_row["utilisation_pct"]
            if util_pct >= 50:
                continue
            tiers = pricing_tiers.get(sub.subscription_id, [])
            raw_savings = _compute_tier_downgrade_savings(usage_row, tiers)
            normalised_savings: Decimal | None = None
            if raw_savings is not None:
                norm, ok = await _normalise_sub_cost(
                    session, sub, reporting_currency, config, unconverted_currencies,
                )
                if ok:
                    rate = norm / sub.annual_cost if sub.annual_cost else Decimal("1")
                    normalised_savings = (raw_savings * rate).quantize(Decimal("0.01"))
                    tiered_downgrade_savings += normalised_savings
                else:
                    unconverted_count += 1
            _names = all_sub_names.get(sub.subscription_id, {})
            tiered_downgrade_candidates.append(
                TieredDowngradeCandidate(
                    subscription_id=sub.subscription_id,
                    vendor_name=_names.get("vendor_name") or "Unknown",
                    product_name=_names.get("product_name") or "Unknown",
                    annual_cost=sub.annual_cost,
                    currency_code=sub.currency_code,
                    latest_utilisation_pct=util_pct,
                    tier_data_available=bool(tiers),
                    estimated_savings=raw_savings,
                    normalised_savings=normalised_savings,
                    reporting_currency=reporting_currency,
                    note=(
                        f"Utilisation at {util_pct}% — subscription may be over-tiered. "
                        + ("Enter tier boundaries to compute exact saving."
                           if not tiers else "Tier data available — saving is computed.")
                    ),
                )
            )
```

### 5e — Update the `total_potential_savings` line (currently line 652)

Replace:
```python
    total_potential_savings = seat_reduction_savings + consolidation_savings + dormant_costs
```
With:
```python
    total_potential_savings = (
        seat_reduction_savings
        + consolidation_savings
        + dormant_costs
        + unused_module_savings
        + unused_feed_savings
        + tiered_downgrade_savings
    )
```

### 5f — Update the `return OptimisationOpportunityRead(...)` call (currently line 705)

Replace the existing return statement with:
```python
    return OptimisationOpportunityRead(
        total_annual_spend=total_annual_spend,
        total_potential_savings=total_potential_savings,
        optimisation_opportunity_pct=optimisation_pct,
        seat_reduction_savings=seat_reduction_savings,
        consolidation_savings=consolidation_savings,
        dormant_subscription_savings=dormant_costs,
        unused_module_savings=unused_module_savings,
        unused_feed_savings=unused_feed_savings,
        tiered_downgrade_savings=tiered_downgrade_savings,
        benchmark_category=benchmark,
        reporting_currency=reporting_currency,
        discount_band_alerts=discount_band_alerts,
        unused_component_details=unused_component_details,
        enterprise_downgrade_candidates=enterprise_downgrade_candidates,
        tiered_downgrade_candidates=tiered_downgrade_candidates,
        unconverted_count=unconverted_count,
        unconverted_currencies=sorted(unconverted_currencies),
    )
```

### 5g — Add three tier CRUD service functions

Append after the existing `create_fx_rate()` function (currently ending around
line 755):

```python
async def list_subscription_pricing_tiers(
    session: AsyncSession,
    subscription_id: UUID,
) -> list[SubscriptionPricingTierRead]:
    tiers = await repo.get_pricing_tiers_batch(session, [subscription_id])
    return [
        SubscriptionPricingTierRead.model_validate(t)
        for t in tiers.get(subscription_id, [])
    ]


async def create_subscription_pricing_tier(
    session: AsyncSession,
    subscription_id: UUID,
    data: SubscriptionPricingTierCreate,
    current_user: "CurrentUser",
) -> SubscriptionPricingTier:
    tier = SubscriptionPricingTier(
        tenant_id=current_user.tenant_id,
        subscription_id=subscription_id,
        tier_rank=data.tier_rank,
        tier_name=data.tier_name,
        lower_bound=data.lower_bound,
        upper_bound=data.upper_bound,
        tier_cost=data.tier_cost,
        currency_code=data.currency_code,
        unit=data.unit,
    )
    tier = await repo.create_pricing_tier(session, tier)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="pricing_tier.create",
        entity_type="SUBSCRIPTION_PRICING_TIER",
        entity_id=tier.tier_id,
        new_values=model_to_dict(tier),
    )
    return tier


async def delete_subscription_pricing_tier(
    session: AsyncSession,
    tier_id: UUID,
    current_user: "CurrentUser",
) -> bool:
    tier = await repo.get_pricing_tier_by_id(session, tier_id)
    if tier is None:
        return False
    old_values = model_to_dict(tier)
    await repo.soft_delete_pricing_tier(session, tier)
    await write_audit_log(
        session,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="pricing_tier.delete",
        entity_type="SUBSCRIPTION_PRICING_TIER",
        entity_id=tier_id,
        old_values=old_values,
    )
    return True
```

---

## Step 6 — Update `costs/router.py`

### 6a — Add new schema imports

Extend the schema import block to include:
```python
from app.domains.costs.schemas import (
    ...existing imports...,
    SubscriptionPricingTierCreate,
    SubscriptionPricingTierRead,
)
```

### 6b — Append three new endpoints at the end of `router.py`

```python
# ─── Subscription Pricing Tiers (TIERED subscriptions) ───────────────────


@router.get(
    "/subscriptions/{subscription_id}/pricing-tiers",
    response_model=list[SubscriptionPricingTierRead],
)
async def list_pricing_tiers(
    subscription_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    return await service.list_subscription_pricing_tiers(session, subscription_id)


@router.post(
    "/subscriptions/{subscription_id}/pricing-tiers",
    response_model=SubscriptionPricingTierRead,
    status_code=201,
)
async def create_pricing_tier(
    subscription_id: UUID,
    body: SubscriptionPricingTierCreate,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    if not can_view_detailed_costs(current_user.role_name):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    tier = await service.create_subscription_pricing_tier(
        session, subscription_id, body, current_user
    )
    await session.commit()
    return tier


@router.delete(
    "/subscriptions/{subscription_id}/pricing-tiers/{tier_id}",
    status_code=204,
)
async def delete_pricing_tier(
    subscription_id: UUID,
    tier_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_current_tenant_session),
):
    if not can_view_detailed_costs(current_user.role_name):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    deleted = await service.delete_subscription_pricing_tier(
        session, tier_id, current_user
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Pricing tier not found")
    await session.commit()
```

---

## Step 7 — Verification checklist

Run each of these in order. Do not mark a step complete until it passes.

```bash
# 1. Migration applies cleanly
cd backend
uv run alembic upgrade heads

# 2. No Python syntax errors in changed files
python -m py_compile app/domains/costs/models.py
python -m py_compile app/domains/costs/schemas.py
python -m py_compile app/domains/costs/repository.py
python -m py_compile app/domains/costs/service.py
python -m py_compile app/domains/costs/router.py

# 3. Table and RLS exist in the live DB
docker exec mktintel_postgres psql -U mktintel -d market_intelligence -c "
SELECT tablename FROM pg_tables WHERE tablename = 'subscription_pricing_tiers';
SELECT policyname FROM pg_policies WHERE tablename = 'subscription_pricing_tiers';
"

# 4. No inline import shadows module-level alias (CLAUDE.md acceptance check)
python3 - <<'EOF'
import re, glob, sys
errors = []
for path in glob.glob("app/domains/costs/*.py"):
    lines = open(path).read().splitlines()
    module_aliases = {
        m.group(1)
        for line in lines
        for m in [re.match(r"^from \S+ import \S+ as (\w+)", line)]
        if m
    }
    for i, line in enumerate(lines, 1):
        m = re.match(r"^\s{4,}from \S+ import \S+ as (\w+)", line)
        if m and m.group(1) in module_aliases:
            errors.append(f"{path}:{i}: inline import shadows module-level alias '{m.group(1)}'")
print("\n".join(errors) if errors else "OK")
sys.exit(bool(errors))
EOF

# 5. No create_* function returns an un-re-selected object
grep -A2 "await session.flush()" app/domains/costs/repository.py | grep "return " | grep -v "scalar_one"
# Expected output: empty (no hits)
```

---

## Do-not-touch list

- Do not modify any file outside `backend/app/domains/costs/` or `backend/migrations/versions/p128*.py`
- Do not add a `relationship()` on `SubscriptionPricingTier` pointing back to `Subscription`
- Do not modify the ingestion domain — `breakdown_dimension`/`breakdown_value` population is a separate concern
- Do not add departmental pricing data to `VendorProcurementIntel` — the ENTERPRISE_WIDE formula is intentionally alert-only
- Do not apply `volume_discount_factor` to `tiered_downgrade_savings` — tier savings are contracted cost differences, not estimates
- Do not add `tiered_downgrade_savings` to `total_potential_savings` when `_compute_tier_downgrade_savings()` returns `None`
- Do not add ENTERPRISE_WIDE downgrade savings to `total_potential_savings` under any circumstance
