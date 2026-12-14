"""Budgets: what the seller asks to deliver

Revision ID: 2c9e5fa81b47
Revises: 7be0c41d93a2
Create Date: 2026-12-14 14:20:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '2c9e5fa81b47'
down_revision: str | None = '7be0c41d93a2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('budget_prices', schema=None) as batch_op:
        batch_op.add_column(sa.Column('freight', sa.Float(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('budget_prices', schema=None) as batch_op:
        batch_op.drop_column('freight')
