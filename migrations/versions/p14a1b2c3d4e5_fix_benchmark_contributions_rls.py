"""Remove erroneous tenant RLS from benchmark_contributions.

Background:
  p12a1b2c3d4e5 applied tenant_isolation_policy to benchmark_contributions,
  but that table deliberately does NOT inherit TenantScopedMixin. The model
  docstring states:

    "Deliberately does NOT extend TenantScopedMixin — tenant_id is stored
    manually as a FK so that queries can filter by contributor but the RLS
    middleware does NOT auto-scope this table (aggregation must be global)."

  With tenant_isolation_policy active and FORCE ROW LEVEL SECURITY on:
    - When the session var is set: only one tenant's contributions are visible
      → cross-tenant benchmark aggregation is broken.
    - When the session var is unset: tenant_id = NULL → zero rows returned
      → every benchmark query returns nothing.

  Fix: disable RLS entirely on benchmark_contributions. The table owner
  (mktintel) already has unconditional access; the mktintel_app role must
  also have unrestricted read access for cross-tenant aggregation to function.

  The superuser_bypass_policy is also dropped: with RLS disabled there is no
  need for a bypass, and leaving it in place would be misleading.

Revision ID: p14a1b2c3d4e5
Revises: p13a1b2c3d4e5
Create Date: 2026-02-21
"""

from typing import Union

from alembic import op

revision: str = "p14a1b2c3d4e5"
down_revision: Union[str, tuple, None] = "p13a1b2c3d4e5"
branch_labels = None
depends_on = None

TABLE = "benchmark_contributions"


def upgrade() -> None:
    # Drop the policies that p12 incorrectly applied to this non-tenant table.
    op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {TABLE};")
    op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {TABLE};")

    # Remove FORCE and ENABLE that p12 set. The table is not tenant-scoped;
    # unrestricted access by all application roles is the intended behaviour.
    op.execute(f"ALTER TABLE {TABLE} NO FORCE ROW LEVEL SECURITY;")
    op.execute(f"ALTER TABLE {TABLE} DISABLE ROW LEVEL SECURITY;")


def downgrade() -> None:
    # Re-apply the (erroneous) p12 state so that downgrade is reversible.
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY;")
    op.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY;")
    op.execute(f"""
        CREATE POLICY tenant_isolation_policy ON {TABLE}
            USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
    """)
    op.execute(f"""
        CREATE POLICY superuser_bypass_policy ON {TABLE}
            FOR ALL TO mktintel
            USING (true) WITH CHECK (true);
    """)
