"""stock used from a page of the notebook, and waste bottles

Revision ID: d6a8c0e2f4b5
Revises: c5f7b9d1e3a4
Create Date: 2026-12-13 16:00:00
"""

from collections.abc import Sequence

import quanta.db
import sqlalchemy as sa
from alembic import op

revision: str = 'd6a8c0e2f4b5'
down_revision: str | None = 'c5f7b9d1e3a4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('inventory_movements') as t:
        t.add_column(sa.Column('entry_id', sa.Integer(), nullable=True))
        t.create_foreign_key('fk_inventory_movements_entry_id', 'entries', ['entry_id'], ['id'], ondelete='SET NULL')
    op.create_table(
        'inventory_uses',
        sa.Column('id', sa.String(20), primary_key=True),
        sa.Column('entry_id', sa.Integer(), sa.ForeignKey('entries.id', ondelete='CASCADE', name='fk_inventory_uses_entry_id'), nullable=False),
        sa.Column('item_id', sa.Integer(), sa.ForeignKey('inventory_items.id', ondelete='CASCADE', name='fk_inventory_uses_item_id'), nullable=False),
        sa.Column('taken', sa.Float(), nullable=False, server_default='0'),
        sa.Column('problem', sa.String(200), nullable=False, server_default=''),
    )
    op.create_index('ix_inventory_uses_entry_id', 'inventory_uses', ['entry_id'])
    op.create_index('ix_inventory_uses_item_id', 'inventory_uses', ['item_id'])
    op.create_table(
        'inventory_waste_contents',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('bottle_id', sa.Integer(), sa.ForeignKey('inventory_items.id', ondelete='CASCADE', name='fk_waste_contents_bottle_id'), nullable=False),
        sa.Column('item_id', sa.Integer(), sa.ForeignKey('inventory_items.id', ondelete='SET NULL', name='fk_waste_contents_item_id')),
        sa.Column('name', sa.String(300), nullable=False),
        sa.Column('formula', sa.String(100), nullable=False, server_default=''),
        sa.Column('hazards', sa.JSON(), nullable=False, server_default='[]'),
        sa.Column('hazard_statements', sa.Text(), nullable=False, server_default=''),
        sa.Column('amount', sa.Float(), nullable=False),
        sa.Column('unit', sa.String(12), nullable=False),
        sa.Column('filled', sa.Float(), nullable=False, server_default='0'),
        sa.Column('warnings', sa.JSON(), nullable=False, server_default='[]'),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL', name='fk_waste_contents_user_id')),
        sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_inventory_waste_contents_bottle_id', 'inventory_waste_contents', ['bottle_id'])


def downgrade() -> None:
    op.drop_table('inventory_waste_contents')
    op.drop_table('inventory_uses')
    with op.batch_alter_table('inventory_movements') as t:
        t.drop_constraint('fk_inventory_movements_entry_id', type_='foreignkey')
        t.drop_column('entry_id')
