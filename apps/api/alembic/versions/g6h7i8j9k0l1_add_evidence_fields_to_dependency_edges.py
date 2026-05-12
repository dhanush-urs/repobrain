"""add evidence fields to dependency_edges

Revision ID: g6h7i8j9k0l1
Revises: f5a6b7c8d9e0
Create Date: 2026-05-03

Adds line numbers, code snippets, http_method, verified, and basis
columns to dependency_edges so graph results carry full evidence.
"""
from alembic import op
import sqlalchemy as sa

revision = "g6h7i8j9k0l1"
down_revision = "f5a6b7c8d9e0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("dependency_edges", sa.Column("line_start", sa.Integer(), nullable=True))
    op.add_column("dependency_edges", sa.Column("line_end", sa.Integer(), nullable=True))
    op.add_column("dependency_edges", sa.Column("decorator_line", sa.Integer(), nullable=True))
    op.add_column("dependency_edges", sa.Column("source_line", sa.Integer(), nullable=True))
    op.add_column("dependency_edges", sa.Column("http_method", sa.String(20), nullable=True))
    op.add_column("dependency_edges", sa.Column("code_snippet", sa.Text(), nullable=True))
    op.add_column("dependency_edges", sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("dependency_edges", sa.Column("basis", sa.String(50), nullable=True))


def downgrade() -> None:
    for col in ["line_start", "line_end", "decorator_line", "source_line",
                "http_method", "code_snippet", "verified", "basis"]:
        op.drop_column("dependency_edges", col)
