"""add repository pipeline run

Revision ID: i8j9k0l1m2n3
Revises: h7i8j9k0l1m2
Create Date: 2026-05-27

Adds repository_pipeline_runs table for state consistency.
"""
from alembic import op
import sqlalchemy as sa

revision = "i8j9k0l1m2n3"
down_revision = "h7i8j9k0l1m2"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "repository_pipeline_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("repository_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("current_stage", sa.String(length=50), nullable=False),
        sa.Column("stage_status", sa.String(length=50), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worker_id", sa.String(length=255), nullable=True),
        sa.Column("runtime_hash", sa.String(length=255), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("degraded_reason", sa.Text(), nullable=True),
        sa.Column("stage_metrics", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["repository_id"], ["repositories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id")
    )
    op.create_index(op.f("ix_repository_pipeline_runs_repository_id"), "repository_pipeline_runs", ["repository_id"], unique=False)
    op.create_index(op.f("ix_repository_pipeline_runs_job_id"), "repository_pipeline_runs", ["job_id"], unique=False)
    op.create_index(op.f("ix_repository_pipeline_runs_current_stage"), "repository_pipeline_runs", ["current_stage"], unique=False)
    op.create_index(op.f("ix_repository_pipeline_runs_stage_status"), "repository_pipeline_runs", ["stage_status"], unique=False)

def downgrade() -> None:
    op.drop_index(op.f("ix_repository_pipeline_runs_stage_status"), table_name="repository_pipeline_runs")
    op.drop_index(op.f("ix_repository_pipeline_runs_current_stage"), table_name="repository_pipeline_runs")
    op.drop_index(op.f("ix_repository_pipeline_runs_job_id"), table_name="repository_pipeline_runs")
    op.drop_index(op.f("ix_repository_pipeline_runs_repository_id"), table_name="repository_pipeline_runs")
    op.drop_table("repository_pipeline_runs")
