# P3 Optimisation Formulas — Design & Implementation Plan

**Scope:** `backend/app/domains/costs/` only (+ one new migration)  
**Migration:** `p128a1b2c3d4e5_add_subscription_pricing_tiers`  
**No DB changes needed** for formulas 1 & 2; one new table for formula 3 (TIERED quantum)

---

## A. Business Context

### Why this matters

Financial and commodities firms typically spend millions annually on market data
and software subscriptions — Bloomberg terminals, pricing feeds, analytics
platforms, risk modules. These contracts are negotiated once and then largely
left on autopilot. The result is predictable and costly:

- **Modules nobody opens** are licensed and paid for every renewal cycle.
- **Data feeds nobody queries** keep billing at full price.
- **An enterprise-wide licence** covers 500 employees when only one department
  actually uses the product — the firm pays for 480 people who never log in.
- **A tiered pricing contract** charges the firm for 10 million API calls per
  month when actual consumption has never exceeded 4 million — the firm is
  locked into the wrong (more expensive) tier.

None of these waste patterns are visible from a simple spend dashboard. They
only become visible when you look *inside* a subscription — at which modules are
active, which feeds are being consumed, which business units actually have
users, and where actual usage sits relative to contracted tier boundaries.

That is exactly what these four optimisation formulas do. They move the
platform from "here is what you are spending" to "here is where you are
overspending and by how much."

### The separation that unlocks this

The previous system combined *how a subscription is priced* (per seat, per
dataset, tiered, module-based) and *what the licence permits* (internal use
only, enterprise-wide, named users) into a single field. Once those two
dimensions were separated into `pricing_model` and `license_structure`, the
engine can ask meaningfully different questions for each commercial structure —
rather than applying a one-size-fits-all seat-reduction formula that produces
wrong numbers for most subscription types.

---

## B. Business Value Impact for Tenant Stakeholders

### What your organisation gains

**1. Stop paying for modules your teams never open** *(MODULE_BASED subscriptions)*

For every analytics or risk platform licensed on a per-module basis, the system
now identifies which individual modules have had zero usage over the
configurable review period. It calculates the exact annual cost of each inactive
module and surfaces this as a confirmed, actionable savings figure. At renewal,
your procurement team walks into the negotiation knowing precisely which modules
to drop and what the price reduction should be — not a rough estimate, but a
number derived from your own usage data.

**2. Stop paying for data feeds nobody is consuming** *(PER_DATASET subscriptions)*

Many market data contracts bundle dozens of data feed endpoints — regional
prices, reference data, corporate actions, volatility surfaces. In practice,
a firm may actively consume eight feeds while twelve sit unused. The system
identifies every feed that has recorded zero consumption in the review period,
prices each one, and produces a concrete reduction target. This is particularly
valuable for Bloomberg, Refinitiv, and similar multi-feed data licences where
the catalogue can be renegotiated line by line.

**3. Right-size enterprise licences to departmental licences** *(ENTERPRISE_WIDE subscriptions)*

An enterprise-wide licence is the most expensive commercial structure because
it covers every employee in the organisation. It is only cost-justified when
adoption is genuinely broad. The system now flags every enterprise-wide
subscription where all active users belong to a single business unit — a signal
that a departmental licence scoped to that one team would achieve the same
outcome at a fraction of the cost. Your procurement team can take this evidence
directly to the vendor and request a licence restructuring at next renewal.

**4. Avoid paying for a pricing tier you have grown out of** *(TIERED subscriptions)*

Tiered pricing contracts — common for API and data platform subscriptions —
charge a fixed annual fee based on a declared usage band (e.g. up to 5 million
calls per month). Firms often negotiate a band at contract inception and never
revisit it, even as actual usage stabilises well below the ceiling. The system
compares your actual consumption against your contracted tier boundaries. Where
your usage consistently fits within a lower, cheaper tier, it calculates the
annual saving from renegotiating the step down — and surfaces that as an
actionable opportunity with a specific monetary value.

### Cumulative impact on procurement position

| Signal | Without this platform | With P3 formulas |
|---|---|---|
| Unused modules in MODULE_BASED licences | Invisible until manual audit | Quantified savings per module, per subscription, per renewal cycle |
| Inactive feeds in PER_DATASET contracts | Invisible without API log analysis | Surfaced automatically from usage data, priced, and ready for negotiation |
| Over-licensed ENTERPRISE_WIDE | Discovered only when users complain or licence audited | Flagged proactively when single-BU usage pattern detected |
| Wrong tier in TIERED contracts | Requires manual comparison of invoice vs usage report | Computed automatically when tier boundaries are entered; savings figure produced |

The P3 formulas do not require any new data collection from external vendors.
They work entirely from usage data your organisation is already recording
(or has the infrastructure to record). The only analyst input required is
entering tier boundary data for TIERED subscriptions — a one-time setup per
contract that unlocks ongoing automated monitoring.

### How the numbers reach you

All savings figures are normalised to your organisation's reporting currency
before aggregation, so the optimisation dashboard always presents a single
comparable total — not a mix of USD, EUR, and GBP figures that require manual
conversion. Where conversion is not possible (missing FX rate), the system
excludes those subscriptions from the total rather than silently using the
wrong exchange rate.

---

## C. Technical Context (Plain English)

### What the system does today

The cost engine already tracks every active subscription, normalises its cost
to a single reporting currency, and identifies three types of savings
opportunity:

1. **Seat reduction** — you have 20 named-user licences but only 15 people
   have logged in; the cost of the 5 unused seats is a potential saving.
2. **Consolidation** — you subscribe to two products that substantially
   overlap in coverage; eliminating the cheaper one is a potential saving.
3. **Dormant subscriptions** — a subscription has had zero usage for N months;
   cancelling it at renewal is a potential saving.

These three already work correctly for PER_SEAT subscriptions. The P3 formulas
extend the engine with four new savings signals that are only meaningful once
you know the pricing structure and licence type of each subscription.

### Why the existing seat-reduction formula cannot be reused

The seat-reduction formula computes `(licensed_seats − active_users) × cost_per_seat`.
This is mathematically valid *only* when `licensed_seats` and `active_users`
measure the same thing — individual people. For a MODULE_BASED subscription,
`licensed_seats` counts *modules*, not people. For a PER_DATASET subscription,
it counts *data feed endpoints*. Subtracting users from modules or feeds is a
unit error — the same as subtracting kilograms from metres. The answer is a
number, but it means nothing.

The P3 formulas use the correct denominator for each pricing model:
- MODULE_BASED → count of inactive *modules* (from usage data tagged by module)
- PER_DATASET → count of inactive *feeds* (from usage data tagged by feed)
- ENTERPRISE_WIDE → business units with zero active users (from user assignment data)
- TIERED → gap between actual usage volume and the tier boundary below the current tier

### Where the usage data comes from

The database already has a table (`usage_metrics`) designed to store
granular usage broken down by an arbitrary dimension. Two columns —
`breakdown_dimension` and `breakdown_value` — allow any row to be tagged
as belonging to a specific module or feed. When the usage ingestion pipeline
populates these tags for MODULE_BASED and PER_DATASET subscriptions, the
cost engine can query "which modules/feeds had non-zero activity?" and derive
the inactive count automatically.

Until ingestion is configured to populate these tags, the engine silently skips
those subscriptions rather than producing a false zero — a deliberate design
choice to prevent fabricated savings figures reaching the dashboard.

### The one new database structure

For TIERED subscriptions, knowing that usage is at 40% of capacity is not
enough by itself — you also need to know what the next tier down costs. That
pricing data lives in the vendor contract, not in any system table, so it must
be entered manually by an analyst. A new table (`subscription_pricing_tiers`)
provides a structured place to record the tier boundaries and costs for each
TIERED subscription. Once entered, the engine can compute the exact saving
from stepping down — and continue monitoring it automatically at every
reporting cycle.

---

## D. What We Are Building (Engineering Summary)

Three net-new optimisation savings computations, unlocked by the separated
`pricing_model` + `license_structure` taxonomy dimensions:

| # | Formula | Quantum available? | DB change? |
|---|---|---|---|
| 1 | MODULE_BASED: unused-module savings | Yes — from `usage_metrics.breakdown_dimension` | None (col exists) |
| 2 | PER_DATASET: unused-feed savings | Yes — from `usage_metrics.breakdown_dimension` | None (col exists) |
| 3 | ENTERPRISE_WIDE → DEPARTMENTAL downgrade | No — alert-only (no departmental pricing data) | None |
| 4 | TIERED: tier-downgrade savings | Yes when tier rows exist; alert-only otherwise | New `subscription_pricing_tiers` table |

All four plug into the existing `get_optimisation_opportunity()` service function
and extend `OptimisationOpportunityRead` with new fields.
`total_potential_savings` gains formulas 1, 2, and 4 (quantum); formula 3 is
alert-only and does not move the total.

---

## E. Architectural Decisions

### 1.1 `SubscriptionPricingTier` lives in `costs/models.py`

Cost/pricing data belongs to the costs domain regardless of which table it
references via FK.  This mirrors `TenantFxRate`, which is in `costs/models.py`
despite having no subscription FK at all.  The FK to `subscriptions` is a
string-based `ForeignKey("subscriptions.subscription_id")` — no Python import
of the contracts domain is needed at the model layer.

### 1.2 Module/feed savings use the existing `breakdown_dimension` / `breakdown_value` columns

`usage_metrics` already has these two nullable columns (both live in the DB).
When usage ingestion populates `breakdown_dimension = 'module'` (or `'feed'`)
and `breakdown_value = '<name>'`, the costs engine can count distinct active
breakdown values and compare against `licensed_seats`.

**Guard rule:** if a subscription has NO `usage_metrics` rows with the
appropriate `breakdown_dimension`, we skip it entirely — we never fabricate
savings from missing data.  The query returns only subscriptions that HAVE
breakdown data, so the service simply skips any subscription absent from the
result dict.

### 1.3 ENTERPRISE_WIDE → DEPARTMENTAL: alert-only

There is no departmental equivalent pricing anywhere in the DB.
`VendorProcurementIntel` has discount/uplift bands but not per-license-structure
cost alternatives.  Computing a savings quantum requires analyst-entered data
that does not yet exist.

The alert flags ENTERPRISE_WIDE subscriptions where all active user assignments
(`removed_date IS NULL`) belong to a single `business_unit_id`.  This is
actionable for a procurement manager without a savings number.

### 1.4 TIERED downgrade: two modes

| Tier data available? | Behaviour |
|---|---|
| Yes (`subscription_pricing_tiers` rows exist) | Compute `current_tier_cost − lower_tier_cost` if usage fits in a lower tier; add to `total_potential_savings` |
| No | Flag subscriptions with `utilisation_pct < 50%` as candidates; `estimated_savings = None`; do NOT add to total |

This prevents fabrication: if an analyst has not yet entered tier boundaries,
we flag for review rather than inventing a number.

### 1.5 Volume-discount factor applied to formulas 1 & 2 only

Seat-reduction savings already apply `volume_discount_impact_factor` (from
`TenantConfiguration`).  Module/feed savings use the same factor because the
same economic logic applies (vendor will not give back 100 cents on the dollar).

Tier-downgrade savings do NOT apply the factor — the savings are the difference
between two contracted tier costs, not a negotiation estimate.

---

## F. Data Model

### 2.1 New table: `subscription_pricing_tiers`

**File:** `backend/app/domains/costs/models.py`
**Mixins:** `TimestampMixin, SoftDeleteMixin, TenantScopedMixin`

```
subscription_pricing_tiers
├── tier_id          UUID  PK  default new_uuid
├── tenant_id        UUID  FK→tenants  NOT NULL  (TenantScopedMixin → RLS)
├── subscription_id  UUID  FK→subscriptions.subscription_id  NOT NULL  indexed
├── tier_rank        INTEGER  NOT NULL            -- 1 = cheapest tier, ascending
├── tier_name        VARCHAR(255)  NOT NULL        -- e.g. "Base", "Standard", "Premium"
├── lower_bound      NUMERIC(20,4)  nullable       -- NULL means 0 (base tier floor)
├── upper_bound      NUMERIC(20,4)  nullable       -- NULL means unlimited (top tier ceiling)
├── tier_cost        NUMERIC(15,2)  NOT NULL       -- annual cost at this tier level
├── currency_code    VARCHAR(3)  NOT NULL
├── unit             VARCHAR(100)  NOT NULL        -- e.g. "API_CALLS", "RECORDS_PER_MONTH"
├── created_at       TIMESTAMPTZ  (TimestampMixin)
├── updated_at       TIMESTAMPTZ  (TimestampMixin)
├── deleted_at       TIMESTAMPTZ  nullable  (SoftDeleteMixin)
├── created_by       UUID  FK→user_accounts  nullable
└── updated_by       UUID  FK→user_accounts  nullable
```

**Why `tier_rank` not auto-derived from `lower_bound`?**  Analyst-entered data
may have gaps; an explicit rank column makes ordering deterministic and allows
the "tier below" lookup to be `WHERE tier_rank = current_rank - 1` rather than
a sorted window function.

**RLS:** Same pattern as every `TenantScopedMixin` table — applied in the same
migration as `CREATE TABLE`.

### 2.2 Existing columns leveraged (no migration needed)

| Table | Column | Used by formula |
|---|---|---|
| `usage_metrics` | `breakdown_dimension VARCHAR(100)` | 1, 2 |
| `usage_metrics` | `breakdown_value VARCHAR(255)` | 1, 2 |
| `usage_records` | `utilisation_pct NUMERIC(5,2)` | 4 |
| `usage_records` | `usage_value NUMERIC(15,2)` | 4 (tier boundary comparison) |
| `subscription_user_assignments` | `business_unit_id UUID` | 3 |
| `subscription_user_assignments` | `removed_date DATE` | 3 (active-only filter) |
| `subscriptions` | `licensed_seats INTEGER` | 1, 2 |
| `subscriptions` | `annual_cost NUMERIC(15,2)` | 1, 2 |
| `subscriptions` | `pricing_model VARCHAR(100)` | 1, 2, 4 (filter) |
| `subscriptions` | `license_structure VARCHAR(100)` | 3 (filter) |

---

## G. Schema Changes (`costs/schemas.py`)

### 3.1 New: Pricing Tier CRUD schemas

```python
class SubscriptionPricingTierCreate(BaseModel):
    tier_rank: int                      # 1 = cheapest
    tier_name: str
    lower_bound: Decimal | None = None  # NULL = base tier (starts at 0)
    upper_bound: Decimal | None = None  # NULL = top tier (no ceiling)
    tier_cost: Decimal
    currency_code: str                  # 3-char ISO
    unit: str                           # "API_CALLS", "RECORDS_PER_MONTH", etc.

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
```

### 3.2 New: Optimisation alert schemas

```python
class UnusedComponentSavings(ApiResponseModel):
    subscription_id: UUID
    vendor_name: str
    product_name: str
    pricing_model: str          # "MODULE_BASED" or "PER_DATASET"
    component_label: str        # "module" or "feed"
    licensed_count: int         # subscriptions.licensed_seats
    active_count: int           # distinct breakdown_values with metric_value > 0
    inactive_count: int         # licensed_count - active_count
    cost_per_unit: Decimal      # annual_cost / licensed_seats (subscription currency)
    currency_code: str
    estimated_savings: Decimal  # inactive_count × cost_per_unit (subscription currency)
    normalised_savings: Decimal | None  # converted to reporting_currency
    reporting_currency: str

class EnterpriseDowngradeCandidate(ApiResponseModel):
    subscription_id: UUID
    vendor_name: str
    product_name: str
    annual_cost: Decimal
    currency_code: str
    active_bu_count: int        # distinct BUs with active user assignments
    note: str                   # human-readable action hint

class TieredDowngradeCandidate(ApiResponseModel):
    subscription_id: UUID
    vendor_name: str
    product_name: str
    annual_cost: Decimal
    currency_code: str
    latest_utilisation_pct: Decimal
    tier_data_available: bool
    estimated_savings: Decimal | None   # None when no tier data
    normalised_savings: Decimal | None
    reporting_currency: str
    note: str
```

### 3.3 Extended: `OptimisationOpportunityRead`

New fields added (all defaulted — backward-compatible):

```python
unused_module_savings: Decimal = Decimal("0")
unused_feed_savings: Decimal = Decimal("0")
tiered_downgrade_savings: Decimal = Decimal("0")
unused_component_details: list[UnusedComponentSavings] = []
enterprise_downgrade_candidates: list[EnterpriseDowngradeCandidate] = []
tiered_downgrade_candidates: list[TieredDowngradeCandidate] = []
```

`total_potential_savings` is now:
```
seat_reduction_savings
+ consolidation_savings
+ dormant_subscription_savings
+ unused_module_savings
+ unused_feed_savings
+ tiered_downgrade_savings        ← only when tier data exists
```

---

## H. Repository Changes (`costs/repository.py`)

### New cross-domain imports (top of file)

```python
from app.domains.contracts.models import (
    Contract, Subscription, SubscriptionCostComponent,
    SubscriptionCostHistory, SubscriptionUserAssignment,  # ← added
)
from app.domains.usage.models import UsageMetric, UsageRecord  # cross-domain JOIN dependency
from app.domains.costs.models import TenantFxRate, SubscriptionPricingTier  # ← extended
```

### 4.1 `get_module_feed_usage_counts()`

```
Purpose: count distinct active breakdown_values per subscription
Inputs:  subscription_ids, breakdown_dimension ("module"|"feed"), cutoff_date
Returns: dict[UUID, int]  — only subscriptions WITH breakdown data are in the dict
Query:   SELECT subscription_id, COUNT(DISTINCT breakdown_value)
         FROM usage_metrics
         WHERE subscription_id IN (...)
           AND breakdown_dimension = :dim
           AND period_date >= :cutoff
           AND metric_value > 0
           AND breakdown_value IS NOT NULL
         GROUP BY subscription_id
Guard:   Subscriptions absent from result → skip (no data, not zero)
```

### 4.2 `get_enterprise_wide_bu_counts()`

```
Purpose: count distinct active business_unit_ids per ENTERPRISE_WIDE subscription
Inputs:  subscription_ids
Returns: dict[UUID, int]
Query:   SELECT subscription_id, COUNT(DISTINCT business_unit_id)
         FROM subscription_user_assignments
         WHERE subscription_id IN (...)
           AND removed_date IS NULL
           AND business_unit_id IS NOT NULL
           AND deleted_at IS NULL
         GROUP BY subscription_id
```

### 4.3 `get_tiered_subscription_usage()`

```
Purpose: latest usage_value + utilisation_pct + licensed_capacity per TIERED sub
Inputs:  subscription_ids
Returns: dict[UUID, dict] with keys: usage_value, utilisation_pct, licensed_capacity
Query:   ROW_NUMBER() OVER (PARTITION BY subscription_id ORDER BY period_end DESC)
         from usage_records WHERE utilisation_pct IS NOT NULL
         → take rn = 1
```

### 4.4 `get_pricing_tiers_batch()`

```
Purpose: all non-deleted pricing tiers for a set of subscriptions
Inputs:  subscription_ids
Returns: dict[UUID, list[SubscriptionPricingTier]] keyed by subscription_id
Query:   SELECT * FROM subscription_pricing_tiers
         WHERE subscription_id IN (...) AND deleted_at IS NULL
         ORDER BY subscription_id, tier_rank ASC
```

### 4.5 `create_pricing_tier()` (re-select pattern per CLAUDE.md)

```
session.add(tier) → flush()
→ re-select by tier_id → return scalar_one()
```

### 4.6 `get_pricing_tier_by_id()` + `delete_pricing_tier()`

Standard soft-delete: `tier.deleted_at = datetime.now(UTC)` then flush.

---

## I. Service Changes (`costs/service.py`)

### 5.1 Extend `get_optimisation_opportunity()`

Three new blocks inserted after the existing seat-reduction block, before the
final total computation.  Each block is self-contained and falls through cleanly
if no qualifying subscriptions exist.

#### Block A — Unused module/feed savings

```python
# Derive cutoff_date from dormant_threshold_months (reuse existing config)
# Build candidate lists: MODULE_BASED (licensed_seats > 0) and PER_DATASET (licensed_seats > 0)
# Batch-call get_module_feed_usage_counts() for each dimension
# For each sub in the candidate list:
#   active_count = counts.get(sub.subscription_id)
#   if active_count is None: continue       ← no breakdown data, skip
#   inactive = licensed_seats - active_count
#   if inactive <= 0: continue
#   per_unit_normalised = normalised_annual_cost / licensed_seats
#   savings = inactive × per_unit_normalised × volume_discount_factor
#   Append UnusedComponentSavings; accumulate unused_module_savings / unused_feed_savings
```

**Key invariant:** `normalised_annual_cost` is taken from the pre-computed
`normalised_costs` dict (already built for the vendor/BU breakdown in
`get_cost_summary()`). In `get_optimisation_opportunity()` we compute it inline
via `_normalise_sub_cost()` — same pattern as seat savings.

#### Block B — ENTERPRISE_WIDE downgrade candidates (alert-only)

```python
# ew_subs = [s for s in all_subs if s.license_structure == "ENTERPRISE_WIDE"]
# if ew_subs:
#   bu_counts = await repo.get_enterprise_wide_bu_counts(session, [s.subscription_id ...])
#   for sub in ew_subs:
#     bu_count = bu_counts.get(sub.subscription_id, 0)
#     if bu_count == 1:
#       Append EnterpriseDowngradeCandidate (no savings added to total)
```

#### Block C — TIERED downgrade candidates

```python
# tiered_subs = [s for s in all_subs if s.pricing_model == "TIERED"]
# if tiered_subs:
#   tiered_usage  = await repo.get_tiered_subscription_usage(session, tiered_ids)
#   pricing_tiers = await repo.get_pricing_tiers_batch(session, tiered_ids)
#   for sub in tiered_subs:
#     row = tiered_usage.get(sub.subscription_id)
#     if row is None: continue
#     util_pct = row["utilisation_pct"]
#     tiers = pricing_tiers.get(sub.subscription_id, [])
#     estimated_savings = _compute_tier_downgrade_savings(row, tiers)
#     if util_pct < 50:
#       Append TieredDowngradeCandidate
#       if estimated_savings is not None:
#         normalise → tiered_downgrade_savings += normalised
```

#### `_compute_tier_downgrade_savings()` — pure helper

```python
def _compute_tier_downgrade_savings(
    usage_row: dict,
    tiers: list[SubscriptionPricingTier],
) -> Decimal | None:
    usage_val = usage_row.get("usage_value")
    if usage_val is None or not tiers:
        return None
    tiers_asc = sorted(tiers, key=lambda t: t.tier_rank)
    # Find current tier: lower_bound <= usage_val <= upper_bound
    current = None
    for t in tiers_asc:
        lb = t.lower_bound or Decimal("0")
        ub = t.upper_bound  # None = unlimited
        if usage_val >= lb and (ub is None or usage_val <= ub):
            current = t
            break
    if current is None or current.tier_rank == 1:
        return None  # already on lowest tier
    # Find the tier immediately below
    lower = next((t for t in tiers_asc if t.tier_rank == current.tier_rank - 1), None)
    if lower is None:
        return None
    # Usage must fit within lower tier's ceiling
    if lower.upper_bound is not None and usage_val > lower.upper_bound:
        return None
    savings = current.tier_cost - lower.tier_cost
    return savings if savings > 0 else None
```

### 5.2 New: Pricing Tier CRUD functions

```python
async def create_subscription_pricing_tier(session, subscription_id, data, current_user)
async def list_subscription_pricing_tiers(session, subscription_id)
async def delete_subscription_pricing_tier(session, tier_id, current_user)
```

All follow existing patterns:
- `create_*` calls `repo.create_pricing_tier()` then audit-logs
- `delete_*` sets `deleted_at` (soft delete) then audit-logs
- Audit action strings: `"pricing_tier.create"`, `"pricing_tier.delete"`

---

## J. Router Changes (`costs/router.py`)

Three new endpoints, all under `/costs/subscriptions/{subscription_id}/pricing-tiers`:

```
GET    /costs/subscriptions/{subscription_id}/pricing-tiers
       response_model=list[SubscriptionPricingTierRead]
       Auth: any authenticated user

POST   /costs/subscriptions/{subscription_id}/pricing-tiers
       body: SubscriptionPricingTierCreate
       response_model=SubscriptionPricingTierRead  status=201
       Auth: can_view_detailed_costs (same gate as /per-user)

DELETE /costs/subscriptions/{subscription_id}/pricing-tiers/{tier_id}
       response_model=None  status=204
       Auth: can_view_detailed_costs
```

No new router file — appended to the existing `costs/router.py`.

---

## K. Migration `p128`

**File:** `migrations/versions/p128a1b2c3d4e5_add_subscription_pricing_tiers.py`  
**Revises:** `p127a1b2c3d4e5`

```python
def upgrade():
    op.create_table(
        "subscription_pricing_tiers",
        sa.Column("tier_id",         PGUUID, primary_key=True),
        sa.Column("tenant_id",       PGUUID, sa.ForeignKey("tenants.tenant_id"),        nullable=False),
        sa.Column("subscription_id", PGUUID, sa.ForeignKey("subscriptions.subscription_id"), nullable=False),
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
        sa.Column("created_by",      PGUUID, sa.ForeignKey("user_accounts.user_id"), nullable=True),
        sa.Column("updated_by",      PGUUID, sa.ForeignKey("user_accounts.user_id"), nullable=True),
    )
    op.create_index("ix_sub_pricing_tiers_subscription_id",
                    "subscription_pricing_tiers", ["subscription_id"])
    # RLS (verbatim pattern from CLAUDE.md)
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

def downgrade():
    for table in ["subscription_pricing_tiers"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
    op.drop_index("ix_sub_pricing_tiers_subscription_id", "subscription_pricing_tiers")
    op.drop_table("subscription_pricing_tiers")
```

---

## L. File Change Summary

| File | Change type | What changes |
|---|---|---|
| `costs/models.py` | Add class | `SubscriptionPricingTier` (new ORM model) |
| `migrations/versions/p128*.py` | New file | CREATE TABLE + RLS |
| `costs/schemas.py` | Add classes + extend | `SubscriptionPricingTierCreate`, `SubscriptionPricingTierRead`, `UnusedComponentSavings`, `EnterpriseDowngradeCandidate`, `TieredDowngradeCandidate`; extend `OptimisationOpportunityRead` |
| `costs/repository.py` | Add imports + add functions | 6 new functions; add `SubscriptionUserAssignment`, `UsageMetric`, `UsageRecord` imports |
| `costs/service.py` | Extend function + add functions | 3 new blocks in `get_optimisation_opportunity()`; 3 new tier CRUD functions; `_compute_tier_downgrade_savings()` helper |
| `costs/router.py` | Add endpoints | 3 new endpoints for pricing-tier CRUD |

**No other files change.** No other domains are touched.  
**No ingestion changes in this PR** — the `breakdown_dimension`/`breakdown_value` population is a separate ingestion concern; the costs engine gracefully skips subscriptions without breakdown data.

---

## M. Invariants and Guard Rules

| Guard | Where enforced | Reason |
|---|---|---|
| Skip module/feed savings when no breakdown data | `repository.py` (query returns only subs with data); `service.py` (`active_count = counts.get(...)`; `if active_count is None: continue`) | No data = unknown, not zero |
| Skip module savings for non-MODULE_BASED | `service.py` candidate filter | Dimensional type safety |
| Skip feed savings for non-PER_DATASET | `service.py` candidate filter | Dimensional type safety |
| Skip ENTERPRISE_WIDE downgrade for bu_count > 1 | `service.py` | Only flag when truly single-BU usage |
| Skip TIERED downgrade when util_pct >= 50% | `service.py` | Threshold below which downgrade is plausible |
| Skip TIERED quantum when no tier rows | `_compute_tier_downgrade_savings()` returns None | No fabrication |
| Skip TIERED quantum when usage > lower tier ceiling | `_compute_tier_downgrade_savings()` | Cannot fit in lower tier |
| Skip TIERED quantum when savings <= 0 | `_compute_tier_downgrade_savings()` | Sanity check |
| Do NOT add ENTERPRISE_WIDE savings to total | `service.py` | Alert-only, no quantum |
| Apply `volume_discount_factor` to module/feed savings | `service.py` | Same economics as seat reduction |
| Do NOT apply `volume_discount_factor` to tier savings | `service.py` | Contracted tier costs, not estimates |
| All monetary aggregation in reporting_currency | `service.py` via `_normalise_sub_cost()` | R-CST-01 |
| Re-select after flush in `create_pricing_tier()` | `repository.py` | CLAUDE.md repo-layer re-select rule |
