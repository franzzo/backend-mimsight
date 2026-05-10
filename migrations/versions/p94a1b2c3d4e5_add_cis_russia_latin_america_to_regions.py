"""Add CIS_RUSSIA and LATIN_AMERICA to taxonomy_regions.

Physical + Financial Commodities trading requires two regions absent from the
current 5-code set:

  CIS_RUSSIA   — Russia and CIS states are a distinct crude oil assessment
                 geography. Argus publishes Argus Russian Crude and Argus CIS
                 assessments. Urals crude pricing is distinct from North Sea or
                 Middle East benchmarks.

  LATIN_AMERICA — Brazil (pre-salt crude), Colombia, Mexico, Venezuela, and
                  Argentina (agricultural) are distinct physical commodity
                  origins tracked by dedicated niche vendors.

Without these, vendors serving these geographies are forced into EUROPE or
GLOBAL — incorrect classifications that skew the Key Insight Engine regional
split recommendation logic.

Follows the p51 ON CONFLICT DO NOTHING pattern per taxonomy/CLAUDE.md.

Revision ID: p94a1b2c3d4e5
Revises: p93a1b2c3d4e5
"""

import uuid
from alembic import op
from sqlalchemy import text

revision = "p94a1b2c3d4e5"
down_revision = "p93a1b2c3d4e5"
branch_labels = None
depends_on = None

_ROWS = [
    {
        "id": str(uuid.uuid4()),
        "code": "CIS_RUSSIA",
        "label": "Russia / CIS",
        "description": (
            "Russia and CIS states — distinct crude oil assessment geography "
            "covering Urals, ESPO, and CIS-origin commodities."
        ),
        "display_order": 6,
    },
    {
        "id": str(uuid.uuid4()),
        "code": "LATIN_AMERICA",
        "label": "Latin America",
        "description": (
            "Latin America — covers Brazil pre-salt crude, Colombian/Mexican "
            "crude, Venezuelan heavy oil, and Argentine agricultural markets."
        ),
        "display_order": 7,
    },
]


def upgrade() -> None:
    conn = op.get_bind()
    for row in _ROWS:
        conn.execute(
            text(
                """
                INSERT INTO taxonomy_regions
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
        UPDATE taxonomy_regions
           SET deleted_at = NOW(), is_active = false, updated_at = NOW()
         WHERE code IN ('CIS_RUSSIA', 'LATIN_AMERICA')
           AND deleted_at IS NULL
        """
    )
