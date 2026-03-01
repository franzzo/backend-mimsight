"""Fix tenant_fx_rates RLS — add FORCE RLS, superuser_bypass_policy, WITH CHECK, safe current_setting

The original migration (c3d4e5f6a7b8) created tenant_fx_rates with an incomplete
RLS setup: it enabled row-level security but omitted FORCE ROW LEVEL SECURITY and
the superuser_bypass_policy. Without FORCE RLS the table owner (postgres on Railway)
bypasses RLS automatically, making the policy ineffective — any tenant could read
another tenant's FX rates.

This migration corrects the live DB to match the canonical RLS pattern.

Revision ID: c64b17f9a67c
Revises: 9b3f51602f99
Create Date: 2026-03-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c64b17f9a67c'
down_revision: Union[str, None] = '9b3f51602f99'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop ANY existing policies on tenant_fx_rates — old naming or canonical naming.
    # The original migration (c3d4e5f6a7b8) was updated to include the full canonical
    # pattern, so on a fresh Railway deploy the canonical policies already exist by the
    # time this migration runs.  Without IF EXISTS drops here, the CREATE below fails
    # with DuplicateObjectError.
    op.execute("DROP POLICY IF EXISTS tenant_fx_rates_tenant_isolation ON tenant_fx_rates;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON tenant_fx_rates;")
    op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON tenant_fx_rates;")

    # Re-apply canonical RLS pattern (idempotent)
    op.execute("ALTER TABLE tenant_fx_rates FORCE ROW LEVEL SECURITY;")
    op.execute("""
        CREATE POLICY tenant_isolation_policy ON tenant_fx_rates
            USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
            WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
    """)
    op.execute("""
        CREATE POLICY superuser_bypass_policy ON tenant_fx_rates
            FOR ALL TO mktintel
            USING (true) WITH CHECK (true);
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON tenant_fx_rates;")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON tenant_fx_rates;")
    op.execute("ALTER TABLE tenant_fx_rates NO FORCE ROW LEVEL SECURITY;")
    # Restore the original (incomplete) policy so downgrade is reversible
    op.execute(
        "CREATE POLICY tenant_fx_rates_tenant_isolation ON tenant_fx_rates "
        "USING (tenant_id = current_setting('app.current_tenant_id')::uuid);"
    )
