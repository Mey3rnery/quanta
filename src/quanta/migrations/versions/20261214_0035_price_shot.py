"""Budgets: the picture of the store's page, beside the page itself

Revision ID: 7be0c41d93a2
Revises: d13a1b2f868f
Create Date: 2026-12-14 11:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '7be0c41d93a2'
down_revision: str | None = 'd13a1b2f868f'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('budget_prices', schema=None) as batch_op:
        batch_op.add_column(sa.Column('shot', sa.String(length=64), nullable=False, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('budget_prices', schema=None) as batch_op:
        batch_op.drop_column('shot')
