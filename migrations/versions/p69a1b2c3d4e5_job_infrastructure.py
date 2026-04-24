"""Job infrastructure: job_runs (idempotency + dead-letter + observability)
   and scheduled_jobs (DB-driven per-tenant dispatcher).

Revision ID: p69a1b2c3d4e5
Revises: p68a1b2c3d4e5
Create Date: 2026-04-24

Design notes:
  job_runs   — one row per task execution; status RUNNING→SUCCESS/ERROR.
               No UNIQUE constraint on job_key so zombie RUNNING rows don't
               block the next day's retry.  Idempotency guard is a SELECT
               WHERE status = 'SUCCESS' — only successful runs are skipped.
  scheduled_jobs — per-tenant schedule config.  Dispatcher cron reads rows
               WHERE next_run_at <= now() every 15 min and enqueues one arq
               job per row.  No RLS — platform-admin-visible admin table.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB


revision = "p69a1b2c3d4e5"
down_revision = "p68a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── job_runs ──────────────────────────────────────────────────────────────
    op.create_table(
        "job_runs",
        sa.Column("run_id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("job_key", sa.String(200), nullable=False),
        sa.Column("task_name", sa.String(100), nullable=False),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="RUNNING"),
        sa.Column("attempt", sa.Integer, nullable=False, server_default="1"),
        sa.Column("started_at", sa.TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("NOW()")),
        sa.Column("finished_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("error_msg", sa.Text, nullable=True),
        sa.Column("result_summary", JSONB, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("NOW()")),
        sa.CheckConstraint(
            "status IN ('RUNNING','SUCCESS','ERROR')",
            name="ck_job_runs_status",
        ),
    )
    op.create_index("ix_job_runs_job_key", "job_runs", ["job_key"])
    op.create_index(
        "ix_job_runs_tenant_started",
        "job_runs",
        ["tenant_id", sa.text("started_at DESC")],
    )
    op.create_index(
        "ix_job_runs_status_started",
        "job_runs",
        ["status", sa.text("started_at DESC")],
    )

    # ── scheduled_jobs ────────────────────────────────────────────────────────
    op.create_table(
        "scheduled_jobs",
        sa.Column("job_id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("task_name", sa.String(100), nullable=False),
        sa.Column("tenant_id", UUID(as_uuid=True),
                  sa.ForeignKey("tenants.tenant_id", ondelete="CASCADE"),
                  nullable=True),
        sa.Column("priority_queue", sa.String(20), nullable=False,
                  server_default="default"),
        sa.Column("cron_expression", sa.String(50), nullable=False),
        sa.Column("next_run_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("last_run_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False,
                  server_default=sa.text("NOW()")),
        sa.CheckConstraint(
            "priority_queue IN ('critical','default','low')",
            name="ck_scheduled_jobs_queue",
        ),
    )
    op.create_index(
        "ix_scheduled_jobs_next_run_active",
        "scheduled_jobs",
        ["next_run_at"],
        postgresql_where=sa.text("is_active = true"),
    )
    op.create_index("ix_scheduled_jobs_tenant_id", "scheduled_jobs", ["tenant_id"])


def downgrade() -> None:
    op.drop_table("scheduled_jobs")
    op.drop_table("job_runs")
