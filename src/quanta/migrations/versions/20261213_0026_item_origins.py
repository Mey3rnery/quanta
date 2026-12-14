"""samples made from more than one item (a heterostructure, a mixture)

Revision ID: c5f7b9d1e3a4
Revises: b4e6a8c0d2f3
Create Date: 2026-12-13 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c5f7b9d1e3a4'
down_revision: str | None = 'b4e6a8c0d2f3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'inventory_item_origins',
        sa.Column('item_id', sa.Integer(), nullable=False),
        sa.Column('origin_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['item_id'], ['inventory_items.id'], name='fk_item_origins_item_id', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['origin_id'], ['inventory_items.id'], name='fk_item_origins_origin_id', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('item_id', 'origin_id'),
    )
    op.create_index('ix_inventory_item_origins_origin_id', 'inventory_item_origins', ['origin_id'])


def downgrade() -> None:
    op.drop_table('inventory_item_origins')
