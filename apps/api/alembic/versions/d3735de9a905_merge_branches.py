"""merge branches

Revision ID: d3735de9a905
Revises: add_intelligence_storage, da1ebb975432
Create Date: 2026-08-16 06:21:27.799741

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd3735de9a905'
down_revision: Union[str, None] = ('add_intelligence_storage', 'da1ebb975432')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
