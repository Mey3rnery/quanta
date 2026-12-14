"""gas orders: supplier and order number on events

Revision ID: 7c3e2a91b0d4
Revises: 1a552946a5bd
Create Date: 2026-12-08 12:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '7c3e2a91b0d4'
down_revision: str | None = '1a552946a5bd'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('gas_events') as b:
        b.add_column(sa.Column('supplier', sa.String(length=120), nullable=False, server_default=''))
        b.add_column(sa.Column('order_number', sa.String(length=80), nullable=False, server_default=''))


def downgrade() -> None:
    with op.batch_alter_table('gas_events') as b:
        b.drop_column('order_number')
        b.drop_column('supplier')
