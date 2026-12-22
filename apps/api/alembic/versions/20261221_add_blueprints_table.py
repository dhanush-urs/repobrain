"""Add persistent blueprints table.

Revision ID: 20261221_add_blueprints
Revises: 20260918_add_missing
Create Date: 2026-12-21
"""
from alembic import op
import sqlalchemy as sa


revision = "20261221_add_blueprints"
down_revision = "20260918_add_missing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "blueprints" not in inspector.get_table_names():
        op.create_table(
            "blueprints",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column(
                "repository_id",
                sa.String(length=36),
                sa.ForeignKey("repositories.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("commit_sha", sa.String(length=64), nullable=True),
            sa.Column("analysis_version", sa.String(length=32), nullable=False, server_default="2"),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
            sa.Column("generation_mode", sa.String(length=64), nullable=True),
            sa.Column("llm_model", sa.String(length=128), nullable=True),
            sa.Column("result_json", sa.Text(), nullable=False),
            sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_blueprints_repository_id", "blueprints", ["repository_id"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "blueprints" in inspector.get_table_names():
        op.drop_index("ix_blueprints_repository_id", table_name="blueprints")
        op.drop_table("blueprints")
