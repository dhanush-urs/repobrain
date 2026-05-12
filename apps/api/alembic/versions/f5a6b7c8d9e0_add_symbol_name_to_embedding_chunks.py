"""add_symbol_name_to_embedding_chunks

Revision ID: f5a6b7c8d9e0
Revises: e4f5a6b7c8d9
Create Date: 2026-05-02 14:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'f5a6b7c8d9e0'
down_revision: Union[str, None] = 'e4f5a6b7c8d9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('embedding_chunks',
        sa.Column('symbol_name', sa.String(length=255), nullable=True)
    )
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_embedding_chunks_symbol_name
        ON embedding_chunks (symbol_name)
        WHERE symbol_name IS NOT NULL
    """)


def downgrade() -> None:
    op.drop_index('ix_embedding_chunks_symbol_name', table_name='embedding_chunks')
    op.drop_column('embedding_chunks', 'symbol_name')
