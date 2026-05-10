"""Add 7 commodities-domain-specific codes to taxonomy_capabilities.

The existing 7 capability codes (CHARTING, COLLABORATION, CUSTOM_ALERTS,
EXPORT_FORMATS, PORTFOLIO_TOOLS, SCREENING, WHITE_LABELING) are generic SaaS
features that do not differentiate commodities market intelligence products.

These 7 new codes capture functional capabilities critical to Physical +
Financial Commodities procurement decisions:

  MOC_WINDOW_ACCESS       — Platts/Argus Market on Close pricing window;
                            non-substitutable for physical contract pricing.
  SETTLEMENT_PRICES       — Exchange settlement prices for daily P&L
                            mark-to-market; non-negotiable for risk desks.
  REGULATORY_REPORTING_FEED — Data formatted for REMIT, EMIR, MiFID II
                            regulatory submissions.
  PHYSICAL_FLOW_TRACKING  — Vessel/cargo/pipeline flow data (Kpler, Vortexa);
                            distinguishes flow intelligence from analytics tools.
  API_ACCESS              — Programmatic API access for system integration;
                            drives API_INTEGRATED embeddedness indicator.
  FORWARD_CURVE_DELIVERY  — Structured forward price curves for derivatives
                            pricing and hedging workflows.
  EXCEL_INTEGRATION       — Native Excel plug-in for trading desk workflows;
                            common integration point distinct from web platform.

Follows the p51 ON CONFLICT DO NOTHING pattern per taxonomy/CLAUDE.md.

Revision ID: p95a1b2c3d4e5
Revises: p94a1b2c3d4e5
"""

import uuid
from alembic import op
from sqlalchemy import text

revision = "p95a1b2c3d4e5"
down_revision = "p94a1b2c3d4e5"
branch_labels = None
depends_on = None

_ROWS = [
    {
        "id": str(uuid.uuid4()),
        "code": "MOC_WINDOW_ACCESS",
        "label": "MOC Window Access",
        "description": (
            "Access to Market on Close (MOC) pricing window data from Platts "
            "or Argus. Non-substitutable for physical contracts priced against "
            "MOC assessments."
        ),
        "display_order": 8,
    },
    {
        "id": str(uuid.uuid4()),
        "code": "SETTLEMENT_PRICES",
        "label": "Settlement Prices",
        "description": (
            "Exchange settlement prices (ICE, CME, LME) for daily P&L "
            "mark-to-market. Non-negotiable for risk management desks."
        ),
        "display_order": 9,
    },
    {
        "id": str(uuid.uuid4()),
        "code": "REGULATORY_REPORTING_FEED",
        "label": "Regulatory Reporting Feed",
        "description": (
            "Data formatted and structured for regulatory submissions — "
            "REMIT (EU energy), EMIR (derivatives), MiFID II (investment firms)."
        ),
        "display_order": 10,
    },
    {
        "id": str(uuid.uuid4()),
        "code": "PHYSICAL_FLOW_TRACKING",
        "label": "Physical Flow Tracking",
        "description": (
            "Vessel, cargo, and pipeline flow tracking for physical commodity "
            "trading intelligence. Distinguishes flow-intelligence platforms "
            "(Kpler, Vortexa) from analytics tools."
        ),
        "display_order": 11,
    },
    {
        "id": str(uuid.uuid4()),
        "code": "API_ACCESS",
        "label": "API Access",
        "description": (
            "Programmatic API access for integration into trading systems, "
            "risk models, and internal platforms. Drives API_INTEGRATED "
            "embeddedness indicator."
        ),
        "display_order": 12,
    },
    {
        "id": str(uuid.uuid4()),
        "code": "FORWARD_CURVE_DELIVERY",
        "label": "Forward Curve Delivery",
        "description": (
            "Structured forward price curves for derivatives pricing, "
            "hedging workflows, and mark-to-market of forward positions."
        ),
        "display_order": 13,
    },
    {
        "id": str(uuid.uuid4()),
        "code": "EXCEL_INTEGRATION",
        "label": "Excel Integration",
        "description": (
            "Native Excel plug-in or add-in for direct data access within "
            "trading desk spreadsheet workflows."
        ),
        "display_order": 14,
    },
]


def upgrade() -> None:
    conn = op.get_bind()
    for row in _ROWS:
        conn.execute(
            text(
                """
                INSERT INTO taxonomy_capabilities
                    (id, code, label, description, display_order, is_active,
                     created_at, updated_at)
                VALUES
                    (:id, :code, :label, :description, :display_order, true,
                     NOW(), NOW())
                ON CONFLICT (code) DO NOTHING
                """
            ),
            row,
        )


def downgrade() -> None:
    op.execute(
        """
        UPDATE taxonomy_capabilities
           SET deleted_at = NOW(), is_active = false, updated_at = NOW()
         WHERE code IN (
             'MOC_WINDOW_ACCESS', 'SETTLEMENT_PRICES', 'REGULATORY_REPORTING_FEED',
             'PHYSICAL_FLOW_TRACKING', 'API_ACCESS', 'FORWARD_CURVE_DELIVERY',
             'EXCEL_INTEGRATION'
         )
         AND deleted_at IS NULL
        """
    )
