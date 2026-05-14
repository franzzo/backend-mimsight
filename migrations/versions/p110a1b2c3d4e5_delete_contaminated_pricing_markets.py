"""Delete 17 contaminated entries from taxonomy_pricing_markets.

Removes three conceptually distinct groups that were incorrectly included:
  - 11 commodity benchmark hubs (TTF, HENRY_HUB, CUSHING_WTI, LME_LONDON, etc.)
  - 3 exchange venues (COMEX_NYMEX, CBOT_CHICAGO, SHFE_SHANGHAI)
  - 3 geographic market zones (NORTH_SEA, MEDITERRANEAN, FREIGHT_GLOBAL)

All 17 entries have zero rows in product_market_coverages (verified before deletion).
The 20 remaining geographic country/region entries are the legitimate content.
"""

from alembic import op

revision = "p110a1b2c3d4e5"
down_revision = "p109a1b2c3d4e5"
branch_labels = None
depends_on = None

_CONTAMINATED_CODES = (
    # Commodity benchmark hubs
    "TTF", "NBP", "HENRY_HUB", "JKM_ASIA", "QATAR_LNG", "CUSHING_WTI",
    "ESPO", "URALS", "LME_LONDON", "NWE_CHEMICALS", "EUROPEAN_POWER",
    # Exchange venues
    "COMEX_NYMEX", "CBOT_CHICAGO", "SHFE_SHANGHAI",
    # Geographic market zones
    "NORTH_SEA", "MEDITERRANEAN", "FREIGHT_GLOBAL",
)


def upgrade() -> None:
    codes_list = ", ".join(f"'{c}'" for c in _CONTAMINATED_CODES)
    op.execute(
        f"DELETE FROM taxonomy_pricing_markets WHERE code IN ({codes_list})"
    )


def downgrade() -> None:
    pass
