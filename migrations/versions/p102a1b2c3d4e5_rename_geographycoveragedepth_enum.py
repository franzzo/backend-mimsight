"""Rename Postgres enum type geographycoveragedepth → marketcoveragedepth.

The Python enum class was already renamed to MarketCoverageDepth (no explicit
name= param on the mapped_column, so SQLAlchemy derives the Postgres type name
from the class name: marketcoveragedepth). The DB type name was never updated
because Postgres cannot rename enum types via a simple ALTER COLUMN — it
requires ALTER TYPE ... RENAME TO. This migration closes that gap.

No data change. Postgres automatically updates every column using this type
(product_market_coverages.coverage_depth) when the type is renamed.

Revision ID: p102a1b2c3d4e5
Revises: p101a1b2c3d4e5
"""

from alembic import op

revision = "p102a1b2c3d4e5"
down_revision = "p101a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE geographycoveragedepth RENAME TO marketcoveragedepth")


def downgrade() -> None:
    op.execute("ALTER TYPE marketcoveragedepth RENAME TO geographycoveragedepth")
