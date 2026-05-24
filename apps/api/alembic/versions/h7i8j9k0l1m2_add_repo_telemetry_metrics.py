"""add repository telemetry metrics

Revision ID: h7i8j9k0l1m2
Revises: g6h7i8j9k0l1
Create Date: 2026-05-24

Adds telemetry fields like lifetime_retry_count, watchdog_heal_count, 
indexing_mode, and analysis_metrics to the repositories table.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "h7i8j9k0l1m2"
down_revision = "g6h7i8j9k0l1"
branch_labels = None
depends_on = None

def upgrade() -> None:
    # Use server_default for existing rows
    op.add_column("repositories", sa.Column("lifetime_retry_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("repositories", sa.Column("watchdog_heal_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("repositories", sa.Column("indexing_mode", sa.String(50), nullable=True))
    op.add_column("repositories", sa.Column("analysis_metrics", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("repositories", "analysis_metrics")
    op.drop_column("repositories", "indexing_mode")
    op.drop_column("repositories", "watchdog_heal_count")
    op.drop_column("repositories", "lifetime_retry_count")
