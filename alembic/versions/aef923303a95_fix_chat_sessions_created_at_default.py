"""fix chat_sessions created_at default

Revision ID: aef923303a95
Revises: 4b9a22f6f2ff
Create Date: 2026-11-09 23:00:00.000000

"""
from typing import Sequence, Union

from alembic import op

revision: str = 'aef923303a95'
down_revision: Union[str, Sequence[str], None] = '4b9a22f6f2ff'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE chat_sessions ALTER COLUMN created_at SET DEFAULT now()")


def downgrade() -> None:
    op.execute("ALTER TABLE chat_sessions ALTER COLUMN created_at DROP DEFAULT")
