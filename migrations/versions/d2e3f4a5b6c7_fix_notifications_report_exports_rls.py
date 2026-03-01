"""Fix notifications and report_exports RLS — upgrade to canonical pattern

The original migration (e5f6a7b8c9d0) created RLS policies for these two
tables using an incomplete pre-canonical pattern:
  - Old policy names: notifications_tenant_isolation, report_exports_tenant_isolation
  - Missing: FORCE ROW LEVEL SECURITY (table owner bypasses RLS silently)
  - Missing: superuser_bypass_policy (migrations/seeds fail with RLS on)
  - Missing: WITH CHECK clause (only blocked reads, not writes)
  - Not idempotent: no DROP POLICY IF EXISTS before CREATE POLICY

This migration corrects the live DB by dropping the old incomplete policies
and applying the full canonical pattern to both tables.

Revision ID: d2e3f4a5b6c7
Revises: c64b17f9a67c
Create Date: 2026-03-01
"""

from typing import Sequence, Union

from alembic import op

revision: str = "d2e3f4a5b6c7"
down_revision: Union[str, None] = "c64b17f9a67c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop ALL policy names — old (e5f6a7b8c9d0) and canonical — so this
    # migration is safe whether the live DB has old policies or canonical ones
    # (the latter can occur on a fresh deploy after e5f6a7b8c9d0 was fixed).
    for table in ["notifications", "report_exports"]:
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")
        op.execute(f"""
            CREATE POLICY tenant_isolation_policy ON {table}
                USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
                WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
        """)
        op.execute(f"""
            CREATE POLICY superuser_bypass_policy ON {table}
                FOR ALL TO mktintel
                USING (true) WITH CHECK (true);
        """)


def downgrade() -> None:
    # Restore the old (incomplete) policies from e5f6a7b8c9d0 so the migration
    # chain remains reversible.
    for table in ["report_exports", "notifications"]:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"CREATE POLICY {table}_tenant_isolation ON {table} "
            f"USING (tenant_id = current_setting('app.current_tenant_id')::uuid);"
        )
