"""add_agent_results_table

Revision ID: e4f5a6b7c8d9
Revises: d3e4f5a6b7c8
Create Date: 2026-05-02 10:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e4f5a6b7c8d9'
down_revision: Union[str, None] = 'd3e4f5a6b7c8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Use IF NOT EXISTS to handle case where table was created outside migration
    op.execute("""
        CREATE TABLE IF NOT EXISTS agent_results (
            id VARCHAR(36) NOT NULL,
            repository_id VARCHAR(36) NOT NULL,
            result_json TEXT,
            status VARCHAR(50) NOT NULL DEFAULT 'pending',
            llm_used BOOLEAN NOT NULL DEFAULT false,
            llm_model VARCHAR(100),
            generated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now(),
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now(),
            PRIMARY KEY (id),
            FOREIGN KEY (repository_id) REFERENCES repositories (id) ON DELETE CASCADE,
            CONSTRAINT uq_agent_results_repository_id UNIQUE (repository_id)
        )
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_agent_results_repository_id
        ON agent_results (repository_id)
    """)


def downgrade() -> None:
    op.drop_index('ix_agent_results_repository_id', table_name='agent_results')
    op.drop_table('agent_results')
