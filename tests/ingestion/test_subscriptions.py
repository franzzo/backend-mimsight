"""Integration tests for the SUBSCRIPTIONS ingestion loader.

Verifies that after loading a minimal valid row through the pipeline:
  - Contract, Subscription, and SubscriptionCostHistory are created
  - created_by is populated on all records (catches Fix 1 regression)
  - escalation_flag is set on the initial cost history (Fix 2)
  - All non-nullable, explicitly-set columns are not None
"""

import io
import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from app.domains.contracts.models import Contract, Subscription, SubscriptionCostHistory
from app.domains.ingestion.loaders.subscriptions import _load_subscriptions
from app.domains.ingestion.parsers import parse_upload_bytes
from app.domains.ingestion.row_models.subscriptions import ValidatedSubscriptionRow
from app.shared.enums import CostAllocationMethod, EscalationFlag, IngestionMode, OwnershipRole, PaymentFrequency

# ─── Deterministic test IDs ───────────────────────────────────────────────────

TENANT_ID = uuid.UUID(int=1)
USER_ID = uuid.UUID(int=2)
VENDOR_ID = uuid.UUID(int=3)
PRODUCT_ID = uuid.UUID(int=4)
BU_ID = uuid.UUID(int=5)


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _make_batch(mode: IngestionMode = IngestionMode.APPEND) -> MagicMock:
    batch = MagicMock()
    batch.tenant_id = TENANT_ID
    batch.ingestion_mode = mode
    return batch


def _make_session() -> AsyncMock:
    """AsyncMock session that assigns PKs eagerly on session.add().

    With a real DB, SQLAlchemy calls Python-side column defaults (default=new_uuid)
    during flush. With AsyncMock, flush is a no-op, so PKs stay None.
    Assigning them in add() side_effect reproduces the real behaviour.
    """
    session = AsyncMock()

    # _find_existing_contract returns None (no pre-existing contracts)
    execute_result = MagicMock()
    execute_result.scalars.return_value.first.return_value = None
    execute_result.scalars.return_value.all.return_value = []
    session.execute.return_value = execute_result

    added: list = []

    def _add(obj):
        if isinstance(obj, Contract) and not getattr(obj, "contract_id", None):
            obj.contract_id = uuid.uuid4()
        elif isinstance(obj, Subscription) and not getattr(obj, "subscription_id", None):
            obj.subscription_id = uuid.uuid4()
        elif isinstance(obj, SubscriptionCostHistory) and not getattr(obj, "cost_history_id", None):
            obj.cost_history_id = uuid.uuid4()
        added.append(obj)

    # In Python 3.13+, AsyncMock child attributes are AsyncMock by default.
    # session.add() is synchronous in real AsyncSession, so use an explicit
    # MagicMock so the side_effect fires without an await.
    session.add = MagicMock(side_effect=_add)
    session._added = added
    return session


BACKUP_OWNER_ID = uuid.UUID(int=7)


def _build_xlsx(headers: list[str], data_rows: list[list[str]]) -> bytes:
    """Build a Tier 2 xlsx with labels in Row 1, machine keys in Row 2,
    description hints in Row 3, and data in Row 4+."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    # Row 1: label row (display headers — ignored by parser)
    ws.append([h.replace("_", " ").title() for h in headers])
    # Row 2: name row (machine keys — used by parser)
    ws.append(headers)
    # Row 3: description row (hints — skipped by parser)
    ws.append(["# description"] * len(headers))
    # Row 4+: data rows
    for row in data_rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_row(**overrides) -> ValidatedSubscriptionRow:
    defaults = dict(
        row_number=1,
        vendor_name="TestVendor",
        vendor_id=VENDOR_ID,
        product_name="TestProduct",
        product_id=PRODUCT_ID,
        business_unit_name="Trading",
        business_unit_id=BU_ID,
        contract_start_date="2025-01-01",
        contract_end_date="2025-12-31",
        annual_cost=Decimal("12000.00"),
        currency_code="USD",
        licensed_seats=None,
        internal_owner_email=None,
        internal_owner_id=None,
        auto_renewal=False,
        notice_period_days=None,
        commodity_focus=None,
    )
    defaults.update(overrides)
    return ValidatedSubscriptionRow(**defaults)


# ─── Tests ───────────────────────────────────────────────────────────────────


@patch("app.domains.ingestion.loaders.subscriptions.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.overlaps.service.compute_overlaps", new_callable=AsyncMock)
async def test_subscription_created_by_populated(mock_overlaps, mock_audit):
    """Contract, Subscription, and SubscriptionCostHistory all have created_by set."""
    session = _make_session()
    batch = _make_batch()
    row = _make_row()

    await _load_subscriptions(session, [row], batch, USER_ID)

    contracts = [o for o in session._added if isinstance(o, Contract)]
    subs = [o for o in session._added if isinstance(o, Subscription)]
    histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]

    assert len(contracts) == 1, "Expected one Contract"
    assert len(subs) == 1, "Expected one Subscription"
    assert len(histories) == 1, "Expected one SubscriptionCostHistory"

    # Fix 1 — created_by must be set on all created records
    assert contracts[0].created_by == USER_ID, "Contract.created_by not set"
    assert subs[0].created_by == USER_ID, "Subscription.created_by not set"
    assert histories[0].created_by == USER_ID, "SubscriptionCostHistory.created_by not set"


@patch("app.domains.ingestion.loaders.subscriptions.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.overlaps.service.compute_overlaps", new_callable=AsyncMock)
async def test_subscription_escalation_flag_set(mock_overlaps, mock_audit):
    """Initial SubscriptionCostHistory has escalation_flag = NONE (Fix 2)."""
    session = _make_session()
    batch = _make_batch()
    row = _make_row()

    await _load_subscriptions(session, [row], batch, USER_ID)

    histories = [o for o in session._added if isinstance(o, SubscriptionCostHistory)]
    assert len(histories) == 1
    assert histories[0].escalation_flag == EscalationFlag.NONE


@patch("app.domains.ingestion.loaders.subscriptions.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.overlaps.service.compute_overlaps", new_callable=AsyncMock)
async def test_subscription_non_nullable_columns_populated(mock_overlaps, mock_audit):
    """All explicitly-set non-nullable columns have values after loading."""
    session = _make_session()
    batch = _make_batch()
    row = _make_row()

    await _load_subscriptions(session, [row], batch, USER_ID)

    c = next(o for o in session._added if isinstance(o, Contract))
    s = next(o for o in session._added if isinstance(o, Subscription))
    h = next(o for o in session._added if isinstance(o, SubscriptionCostHistory))

    # Contract non-nullable fields set by loader
    assert c.tenant_id == TENANT_ID
    assert c.vendor_id == VENDOR_ID
    assert c.contract_status is not None
    assert c.contract_start_date is not None
    assert c.contract_end_date is not None
    assert c.annual_contract_value is not None
    assert c.currency_code == "USD"
    assert c.auto_renewal is not None

    # Subscription non-nullable fields set by loader
    assert s.tenant_id == TENANT_ID
    assert s.product_id == PRODUCT_ID
    assert s.business_unit_id == BU_ID
    assert s.subscription_status is not None
    assert s.annual_cost == Decimal("12000.00")
    assert s.currency_code == "USD"
    assert s.start_date is not None
    assert s.end_date is not None

    # SubscriptionCostHistory non-nullable fields set by loader
    assert h.tenant_id == TENANT_ID
    assert h.period_start is not None
    assert h.period_end is not None
    assert h.annual_cost == Decimal("12000.00")
    assert h.currency_code == "USD"


@patch("app.domains.ingestion.loaders.subscriptions.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.overlaps.service.compute_overlaps", new_callable=AsyncMock)
async def test_subscription_commodity_focus_stored_in_notes(mock_overlaps, mock_audit):
    """commodity_focus is stored in Subscription.notes (Fix 5 — no silent drop)."""
    session = _make_session()
    batch = _make_batch()
    row = _make_row(commodity_focus="Crude Oil")

    await _load_subscriptions(session, [row], batch, USER_ID)

    subs = [o for o in session._added if isinstance(o, Subscription)]
    assert len(subs) == 1
    assert subs[0].notes == "Commodity focus: Crude Oil"


@patch("app.domains.ingestion.loaders.subscriptions.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.overlaps.service.compute_overlaps", new_callable=AsyncMock)
async def test_subscription_optional_columns_stored(mock_overlaps, mock_audit):
    """New optional columns (Goal 7) are stored on Contract and Subscription when provided."""
    session = _make_session()
    batch = _make_batch()
    row = _make_row(
        contract_reference="PO-2025-001",
        payment_frequency="QUARTERLY",
        auto_renewal_term_months=12,
        contract_notes="Negotiate renewal in Q4",
        cost_allocation_method="SHARED",
        business_justification="Required for trading desk operations",
        backup_owner_id=BACKUP_OWNER_ID,
        ownership_role="ACCOUNTABLE",
    )

    await _load_subscriptions(session, [row], batch, USER_ID)

    contracts = [o for o in session._added if isinstance(o, Contract)]
    subs = [o for o in session._added if isinstance(o, Subscription)]

    assert len(contracts) == 1, "Expected one Contract"
    assert len(subs) == 1, "Expected one Subscription"

    c = contracts[0]
    assert c.contract_reference == "PO-2025-001"
    assert c.payment_frequency == PaymentFrequency.QUARTERLY
    assert c.auto_renewal_term_months == 12
    assert c.contract_notes == "Negotiate renewal in Q4"
    assert c.backup_owner_id == BACKUP_OWNER_ID
    assert c.ownership_role == OwnershipRole.ACCOUNTABLE

    s = subs[0]
    assert s.cost_allocation_method == CostAllocationMethod.SHARED
    assert s.business_justification == "Required for trading desk operations"


@patch("app.domains.ingestion.loaders.subscriptions.write_audit_log", new_callable=AsyncMock)
@patch("app.domains.overlaps.service.compute_overlaps", new_callable=AsyncMock)
async def test_subscription_without_optional_columns_loads(mock_overlaps, mock_audit):
    """A row with only the original columns (no new optional fields) loads without error
    and defaults cost_allocation_method=DIRECT and ownership_role=RESPONSIBLE."""
    session = _make_session()
    batch = _make_batch()
    row = _make_row()  # no new optional fields

    await _load_subscriptions(session, [row], batch, USER_ID)

    contracts = [o for o in session._added if isinstance(o, Contract)]
    subs = [o for o in session._added if isinstance(o, Subscription)]

    assert len(contracts) == 1, "Expected one Contract"
    assert len(subs) == 1, "Expected one Subscription"

    # Optional fields absent — contract uses defaults
    c = contracts[0]
    assert c.contract_reference is None
    assert c.payment_frequency is None
    assert c.contract_notes is None
    assert c.backup_owner_id is None
    assert c.ownership_role == OwnershipRole.RESPONSIBLE  # loader default

    # Subscription defaults
    s = subs[0]
    assert s.cost_allocation_method == CostAllocationMethod.DIRECT  # loader default
    assert s.business_justification is None


def test_xlsx_parse_headers_from_row2_data_from_row4():
    """parse_upload_bytes() reads machine keys from Row 2 and data from Row 4+ (Goal 4 / Phase 3A).

    Constructs a Tier 2 xlsx in-memory using openpyxl and verifies the parsed
    row dicts match the input data exactly.
    """
    headers = [
        "vendor_name", "product_name", "business_unit_name",
        "contract_start_date", "contract_end_date", "annual_cost", "currency_code",
    ]
    data = [["Bloomberg", "Terminal", "Trading Desk", "2025-01-01", "2025-12-31", "12000", "USD"]]

    content = _build_xlsx(headers, data)

    rows, file_hash = parse_upload_bytes(content)

    assert len(rows) == 1
    assert rows[0]["vendor_name"] == "Bloomberg"
    assert rows[0]["product_name"] == "Terminal"
    assert rows[0]["business_unit_name"] == "Trading Desk"
    assert rows[0]["annual_cost"] == "12000"
    assert rows[0]["currency_code"] == "USD"
    assert len(file_hash) == 64  # SHA-256 hex digest
