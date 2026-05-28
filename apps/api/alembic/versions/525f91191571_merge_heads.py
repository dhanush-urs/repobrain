"""merge_heads

Revision ID: 525f91191571
Revises: 4442b712f21e, i8j9k0l1m2n3
Create Date: 2026-05-27 07:48:25.916307

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '525f91191571'
down_revision: Union[str, None] = ('4442b712f21e', 'i8j9k0l1m2n3')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
