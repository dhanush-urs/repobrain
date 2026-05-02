"""add_guided_demos_table

Revision ID: c2d3e4f5a6b7
Revises: b1b2c3d4e5f6
Create Date: 2026-04-28 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c2d3e4f5a6b7'
down_revision: Union[str, None] = 'b1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'guided_demos',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('repository_id', sa.String(length=36), nullable=False),
        sa.Column('result_json', sa.Text(), nullable=True),
        sa.Column('generation_mode', sa.String(length=50), nullable=False, server_default='deterministic'),
        sa.Column('llm_model', sa.String(length=100), nullable=True),
        sa.Column('generated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('repository_id', name='uq_guided_demos_repository_id'),
    )
    op.create_index('ix_guided_demos_repository_id', 'guided_demos', ['repository_id'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_guided_demos_repository_id', table_name='guided_demos')
    op.drop_table('guided_demos')
