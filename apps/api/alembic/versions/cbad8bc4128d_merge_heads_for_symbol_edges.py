"""merge heads for symbol edges

Revision ID: cbad8bc4128d
Revises: add_symbol_edges_extend_symbol, d3735de9a905
Create Date: 2026-09-09 01:50:22.645005

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'cbad8bc4128d'
down_revision: Union[str, None] = ('add_symbol_edges_extend_symbol', 'd3735de9a905')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
