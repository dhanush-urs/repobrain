"""Add the 10 intelligence and ORM evidence tables previously created via create_all().

Revision ID: 20261222_add_intel_orm_tables
Revises: 20261221_add_blueprints
Create Date: 2026-12-22
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20261222_add_intel_orm_tables"
down_revision = "20261221_add_blueprints"
branch_labels = None
depends_on = None

# Ordered parent-before-child so foreign keys succeed cleanly on a fresh database.
_TARGET_TABLES = (
    "repo_intelligence",
    "orm_evidence",
    "orm_model_evidence",
    "orm_column_evidence",
    "orm_relationship_evidence",
    "repository_evidence",
    "database_client_evidence",
    "database_engine_evidence",
    "orm_query_evidence",
    "raw_sql_evidence",
)


def upgrade() -> None:
    import app.db.models  # noqa: F401 — ensure every model is registered on Base.metadata
    from app.db.base import Base

    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    for tname in _TARGET_TABLES:
        if tname in existing:
            continue
        table = Base.metadata.tables.get(tname)
        if table is not None:
            table.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    for tname in reversed(_TARGET_TABLES):
        if tname in existing:
            op.drop_table(tname)
