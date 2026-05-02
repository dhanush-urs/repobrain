"""add_self_healing_fields

Adds failure tracking and retry metadata to repo_jobs and repositories.

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
Create Date: 2026-05-01 18:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd3e4f5a6b7c8'
down_revision: Union[str, None] = 'c2d3e4f5a6b7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # repo_jobs: failure classification + retry tracking
    op.add_column('repo_jobs', sa.Column(
        'failure_type', sa.String(length=50), nullable=True,
        comment='auth | not_found | timeout | parser_error | embedding_error | unknown',
    ))
    op.add_column('repo_jobs', sa.Column(
        'failed_stage', sa.String(length=50), nullable=True,
        comment='clone | classify | ingest | parse | embed',
    ))
    op.add_column('repo_jobs', sa.Column(
        'retry_count', sa.Integer(), nullable=False, server_default='0',
    ))
    op.add_column('repo_jobs', sa.Column(
        'last_error', sa.Text(), nullable=True,
    ))

    # repositories: last error surface + retry counter
    op.add_column('repositories', sa.Column(
        'last_error', sa.Text(), nullable=True,
    ))
    op.add_column('repositories', sa.Column(
        'failure_type', sa.String(length=50), nullable=True,
    ))
    op.add_column('repositories', sa.Column(
        'retry_count', sa.Integer(), nullable=False, server_default='0',
    ))


def downgrade() -> None:
    op.drop_column('repositories', 'retry_count')
    op.drop_column('repositories', 'failure_type')
    op.drop_column('repositories', 'last_error')

    op.drop_column('repo_jobs', 'last_error')
    op.drop_column('repo_jobs', 'retry_count')
    op.drop_column('repo_jobs', 'failed_stage')
    op.drop_column('repo_jobs', 'failure_type')
