"""Add missing columns to dependency_edges for rich call data.

Revision ID: 20260918_add_missing
Revises: 20260917_add_tq
Create Date: 2026-09-18
"""
from alembic import op
import sqlalchemy as sa


revision = "20260918_add_missing"
down_revision = "20260917_add_tq"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dependency_edges",
        sa.Column("source_symbol", sa.String(255), nullable=True),
    )
    op.add_column(
        "dependency_edges",
        sa.Column("target_symbol", sa.String(255), nullable=True),
    )
    op.add_column(
        "dependency_edges",
        sa.Column("receiver", sa.String(255), nullable=True),
    )
    op.add_column(
        "dependency_edges",
        sa.Column("source_column", sa.Integer(), nullable=True),
    )
    op.add_column(
        "dependency_edges",
        sa.Column("target_line", sa.Integer(), nullable=True),
    )
    op.add_column(
        "dependency_edges",
        sa.Column("target_column", sa.Integer(), nullable=True),
    )
    op.add_column(
        "dependency_edges",
        sa.Column("confidence", sa.Float(), nullable=True),
    )
    op.add_column(
        "dependency_edges",
        sa.Column("source_context", sa.Text(), nullable=True),
    )
    op.add_column(
        "dependency_edges",
        sa.Column("target_context", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("dependency_edges", "source_symbol")
    op.drop_column("dependency_edges", "target_symbol")
    op.drop_column("dependency_edges", "receiver")
    op.drop_column("dependency_edges", "source_column")
    op.drop_column("dependency_edges", "target_line")
    op.drop_column("dependency_edges", "target_column")
    op.drop_column("dependency_edges", "confidence")
    op.drop_column("dependency_edges", "source_context")
    op.drop_column("dependency_edges", "target_context")
