"""phase2_rls_auth — add password_hash, tenant_id on child tables, RLS policies, and dedicated app DB role

Revision ID: a1b2c3d4e5f6
Revises: 176c0bf8e533
Create Date: 2026-02-08 22:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "176c0bf8e533"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# All tenant-scoped tables that will have RLS enabled.
# subscription_cost_histories and scenario_actions get tenant_id added
# in this migration for defense-in-depth RLS.
TABLES_WITH_TENANT_ID = [
    "business_units",
    "user_accounts",
    "contracts",
    "subscriptions",
    "subscription_cost_histories",
    "usage_records",
    "overlap_analyses",
    "optimisation_scenarios",
    "scenario_actions",
    "renewal_milestones",
    "data_ingestion_batches",
    "tenant_vendor_notes",
    "tenant_configurations",
    "audit_logs",
]


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. Schema changes
    # ------------------------------------------------------------------

    # Add password_hash column to user_accounts
    op.add_column(
        "user_accounts",
        sa.Column("password_hash", sa.String(length=255), nullable=True),
    )

    # Add tenant_id to subscription_cost_histories (was missing, needed for RLS)
    op.add_column(
        "subscription_cost_histories",
        sa.Column("tenant_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        op.f("ix_subscription_cost_histories_tenant_id"),
        "subscription_cost_histories",
        ["tenant_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_subscription_cost_histories_tenant_id",
        "subscription_cost_histories",
        "tenants",
        ["tenant_id"],
        ["tenant_id"],
    )
    # Backfill from parent subscription
    op.execute("""
        UPDATE subscription_cost_histories sch
        SET tenant_id = s.tenant_id
        FROM subscriptions s
        WHERE sch.subscription_id = s.subscription_id
          AND sch.tenant_id IS NULL;
    """)

    # Add tenant_id to scenario_actions (was missing, needed for RLS)
    op.add_column(
        "scenario_actions",
        sa.Column("tenant_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        op.f("ix_scenario_actions_tenant_id"),
        "scenario_actions",
        ["tenant_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_scenario_actions_tenant_id",
        "scenario_actions",
        "tenants",
        ["tenant_id"],
        ["tenant_id"],
    )
    # Backfill from parent scenario
    op.execute("""
        UPDATE scenario_actions sa
        SET tenant_id = os.tenant_id
        FROM optimisation_scenarios os
        WHERE sa.scenario_id = os.scenario_id
          AND sa.tenant_id IS NULL;
    """)

    # ------------------------------------------------------------------
    # 2. Create dedicated application database role (non-superuser)
    # ------------------------------------------------------------------
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mktintel_app') THEN
                CREATE ROLE mktintel_app WITH LOGIN PASSWORD 'mktintel_app_dev'
                    NOSUPERUSER NOCREATEDB NOCREATEROLE;
            END IF;
        END $$;
    """)

    op.execute("""
        DO $$
        BEGIN
            EXECUTE format('GRANT CONNECT ON DATABASE %I TO mktintel_app', current_database());
        END $$;
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO mktintel_app;")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO mktintel_app;"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO mktintel_app;"
    )
    op.execute(
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO mktintel_app;"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT USAGE, SELECT ON SEQUENCES TO mktintel_app;"
    )

    # ------------------------------------------------------------------
    # 3. Enable RLS + create tenant isolation policies
    # ------------------------------------------------------------------
    # Ensure the mktintel role exists (may not on cloud-managed Postgres
    # where the superuser is named differently, e.g. "postgres" on Railway).
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mktintel') THEN
                CREATE ROLE mktintel NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOLOGIN;
            END IF;
        END $$;
    """)
    for table in TABLES_WITH_TENANT_ID:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;")

        # Tenant isolation: rows visible only when tenant_id matches session var.
        # current_setting(..., true) returns NULL when the variable is not set,
        # so queries without the session var set will see zero rows (safe default).
        op.execute(f"""
            CREATE POLICY tenant_isolation_policy ON {table}
                USING (tenant_id = current_setting('app.current_tenant_id', true)::uuid)
                WITH CHECK (tenant_id = current_setting('app.current_tenant_id', true)::uuid);
        """)

        # Superuser bypass: the mktintel role runs migrations and seed scripts.
        # FORCE ROW LEVEL SECURITY would otherwise block even the table owner.
        op.execute(f"""
            CREATE POLICY superuser_bypass_policy ON {table}
                FOR ALL
                TO mktintel
                USING (true)
                WITH CHECK (true);
        """)


def downgrade() -> None:
    # Remove RLS policies and disable RLS
    for table in TABLES_WITH_TENANT_ID:
        op.execute(f"DROP POLICY IF EXISTS superuser_bypass_policy ON {table};")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {table};")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    # Revoke app role privileges and drop role
    op.execute(
        "REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM mktintel_app;"
    )
    op.execute(
        "REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM mktintel_app;"
    )
    op.execute("REVOKE USAGE ON SCHEMA public FROM mktintel_app;")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mktintel_app') THEN
                DROP ROLE mktintel_app;
            END IF;
        END $$;
    """)

    # Drop added columns
    op.drop_constraint(
        "fk_scenario_actions_tenant_id", "scenario_actions", type_="foreignkey",
    )
    op.drop_index(
        op.f("ix_scenario_actions_tenant_id"), table_name="scenario_actions",
    )
    op.drop_column("scenario_actions", "tenant_id")

    op.drop_constraint(
        "fk_subscription_cost_histories_tenant_id",
        "subscription_cost_histories",
        type_="foreignkey",
    )
    op.drop_index(
        op.f("ix_subscription_cost_histories_tenant_id"),
        table_name="subscription_cost_histories",
    )
    op.drop_column("subscription_cost_histories", "tenant_id")

    op.drop_column("user_accounts", "password_hash")
