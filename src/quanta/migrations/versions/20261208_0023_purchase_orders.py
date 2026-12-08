"""inventory: purchase orders, quotes and price per unit

Revision ID: f2c8a6e1b9d3
Revises: e4b7c9d2a1f6
Create Date: 2026-12-08 22:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db

revision: str = 'f2c8a6e1b9d3'
down_revision: str | None = 'e4b7c9d2a1f6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('inventory_items') as b:
        b.add_column(sa.Column('unit_price', sa.Float(), nullable=True))
    op.create_table(
        'inventory_orders',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('lab_id', sa.Integer(), nullable=False),
        sa.Column('item_id', sa.Integer(), nullable=True),
        sa.Column('kind', sa.String(16), nullable=False, server_default='chemical'),
        sa.Column('name', sa.String(300), nullable=False),
        sa.Column('cas', sa.String(20), nullable=False, server_default=''),
        sa.Column('quantity', sa.Float(), nullable=False, server_default='1'),
        sa.Column('unit', sa.String(12), nullable=False, server_default='g'),
        sa.Column('packages', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('supplier', sa.String(120), nullable=False, server_default=''),
        sa.Column('catalog_number', sa.String(80), nullable=False, server_default=''),
        sa.Column('price', sa.Float(), nullable=True),
        sa.Column('currency', sa.String(3), nullable=False, server_default='BRL'),
        sa.Column('project_id', sa.Integer(), nullable=True),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('reference', sa.String(120), nullable=False, server_default=''),
        sa.Column('status', sa.String(12), nullable=False, server_default='requested'),
        sa.Column('status_note', sa.Text(), nullable=False, server_default=''),
        sa.Column('requested_by_id', sa.Integer(), nullable=True),
        sa.Column('decided_by_id', sa.Integer(), nullable=True),
        sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column('approved_at', quanta.db.UTCDateTime(timezone=True), nullable=True),
        sa.Column('ordered_at', quanta.db.UTCDateTime(timezone=True), nullable=True),
        sa.Column('received_at', quanta.db.UTCDateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['lab_id'], ['labs.id'], name='fk_inventory_orders_lab_id_labs', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['item_id'], ['inventory_items.id'], name='fk_inventory_orders_item_id_inventory_items', ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_inventory_orders_project_id_projects', ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name='fk_inventory_orders_requested_by_id_users', ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], name='fk_inventory_orders_decided_by_id_users', ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_inventory_orders_lab_id', 'inventory_orders', ['lab_id'])
    op.create_index('ix_inventory_orders_status', 'inventory_orders', ['status'])
    op.create_table(
        'inventory_order_quotes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('order_id', sa.Integer(), nullable=False),
        sa.Column('supplier', sa.String(120), nullable=False),
        sa.Column('price', sa.Float(), nullable=False),
        sa.Column('notes', sa.Text(), nullable=False, server_default=''),
        sa.Column('chosen', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('filename', sa.String(255), nullable=False, server_default=''),
        sa.Column('sha256', sa.String(64), nullable=False, server_default=''),
        sa.Column('media_type', sa.String(100), nullable=False, server_default=''),
        sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['order_id'], ['inventory_orders.id'], name='fk_inventory_order_quotes_order_id_inventory_orders', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_inventory_order_quotes_order_id', 'inventory_order_quotes', ['order_id'])


def downgrade() -> None:
    op.drop_index('ix_inventory_order_quotes_order_id', table_name='inventory_order_quotes')
    op.drop_table('inventory_order_quotes')
    op.drop_index('ix_inventory_orders_status', table_name='inventory_orders')
    op.drop_index('ix_inventory_orders_lab_id', table_name='inventory_orders')
    op.drop_table('inventory_orders')
    with op.batch_alter_table('inventory_items') as b:
        b.drop_column('unit_price')
