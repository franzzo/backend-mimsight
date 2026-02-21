"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

# revision identifiers, used by Alembic
revision: str = ${repr(up_revision)}
down_revision: Union[str, None] = ${repr(down_revision)}
branch_labels: Union[str, Sequence[str], None] = ${repr(branch_labels)}
depends_on: Union[str, Sequence[str], None] = ${repr(depends_on)}

# ── MIGRATION CHECKLIST ───────────────────────────────────────────────────────
# If this migration creates a NEW TABLE that uses TenantScopedMixin
# (i.e. the model inherits TenantScopedMixin and has a tenant_id column),
# you MUST apply RLS in this same migration file — not as a follow-up patch.
#
# Required block for every new tenant-scoped table:
#
#   op.execute("ALTER TABLE <table> ENABLE ROW LEVEL SECURITY;")
#   op.execute("ALTER TABLE <table> FORCE ROW LEVEL SECURITY;")
#   op.execute("""
#       CREATE POLICY tenant_isolation_policy ON <table>
#           USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
#           WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
#   """)
#   op.execute("""
#       CREATE POLICY superuser_bypass_policy ON <table>
#           FOR ALL TO mktintel
#           USING (true) WITH CHECK (true);
#   """)
#
# And in downgrade(), reverse it:
#   op.execute("DROP POLICY IF EXISTS superuser_bypass_policy ON <table>;")
#   op.execute("DROP POLICY IF EXISTS tenant_isolation_policy ON <table>;")
#   op.execute("ALTER TABLE <table> NO FORCE ROW LEVEL SECURITY;")
#   op.execute("ALTER TABLE <table> DISABLE ROW LEVEL SECURITY;")
#
# Reference: migrations/README.md | migrations/versions/p12a1b2c3d4e5_rls_phase9_plus_tables.py
# ─────────────────────────────────────────────────────────────────────────────


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
