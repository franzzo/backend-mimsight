"""Seed PHYSICAL_CLIMATE_RISK subsegment for Kayrros wildfire/vegetation taxonomy gap.

Taxonomy Gap Report from Kayrros seeding identified:
  Gap 3: Wildfire risk subsegment — no matching code for physical climate risk
  → subsegment left NULL on 5 products:
      Wildfire Risk Monitor for French Public Sector
      Wildfire Risk Monitor for Insurance
      Wildfire Risk Monitor for Investors
      Vegetation Clearing for Firefighters
      Vegetation Management for Right-of-Way Operators

PHYSICAL_CLIMATE_RISK covers satellite-derived monitoring of climate-driven
physical hazards (wildfire spread, vegetation risk, extreme weather events).
Placed under ALTERNATIVE_SATELLITE — the segment that hosts all of Kayrros's
satellite analytics subsegments (SATELLITE_OIL_STORAGE, METHANE_DETECTION,
AIS_TRACKING). display_order=122 (next after p148's last entry at 121).

Revision ID: p159a1b2c3d4e5
Revises: p158a1b2c3d4e5
Create Date: 2026-06-11
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision: str = "p159a1b2c3d4e5"
down_revision: str | tuple | None = "p158a1b2c3d4e5"
branch_labels: str | tuple | None = None
depends_on: str | tuple | None = None


def upgrade() -> None:
    op.execute(sa.text("""
        INSERT INTO taxonomy_subsegments
            (id, code, label, description, display_order, is_active, segment_code,
             created_at, updated_at)
        VALUES (
            gen_random_uuid(),
            'PHYSICAL_CLIMATE_RISK',
            'Physical Climate Risk',
            'Satellite-derived monitoring of climate-driven physical hazards including '
            'wildfire spread, vegetation risk corridors, and extreme weather event impacts '
            'on physical assets and natural landscapes.',
            122,
            true,
            'ALTERNATIVE_SATELLITE',
            NOW(),
            NOW()
        )
        ON CONFLICT (code) DO NOTHING
    """))


def downgrade() -> None:
    op.execute(sa.text("""
        DELETE FROM taxonomy_subsegments
        WHERE code = 'PHYSICAL_CLIMATE_RISK'
    """))
