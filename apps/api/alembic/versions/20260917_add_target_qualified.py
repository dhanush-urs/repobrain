"""Add target_qualified and status columns to dependency_edges.

Revision ID: 20260917_add_tq
Revises: cbad8bc4128d
Create Date: 2026-09-17
"""
from alembic import op
import sqlalchemy as sa


revision = "20260917_add_tq"
down_revision = "cbad8bc4128d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dependency_edges",
        sa.Column("target_qualified", sa.Text(), nullable=True),
    )
    op.add_column(
        "dependency_edges",
        sa.Column("status", sa.String(20), nullable=False, server_default="UNRESOLVED"),
    )


def downgrade() -> None:
    op.drop_column("dependency_edges", "target_qualified")
    op.drop_column("dependency_edges", "status")
