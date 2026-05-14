"""Fix taxonomy_geographic_markets.code column width from VARCHAR(50) to VARCHAR(100).

Pre-existing drift: the code column was created as VARCHAR(50) when the geographies
table was first introduced (p97). All other taxonomy code columns are VARCHAR(100).
The model has declared String(100) since creation. All existing codes are well under
50 chars, so this ALTER is safe with no data risk.
"""

import sqlalchemy as sa
from alembic import op

revision = "p112a1b2c3d4e5"
down_revision = "p111a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "taxonomy_geographic_markets",
        "code",
        type_=sa.String(100),
        existing_type=sa.String(50),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "taxonomy_geographic_markets",
        "code",
        type_=sa.String(50),
        existing_type=sa.String(100),
        existing_nullable=False,
    )
