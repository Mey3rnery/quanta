"""Budgets: suppliers and quote requests

Revision ID: d13a1b2f868f
Revises: 5cdd3e58937e
Create Date: 2026-12-13 23:04:57.280542
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db


revision: str = 'd13a1b2f868f'
down_revision: str | None = '5cdd3e58937e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('suppliers',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('cnpj', sa.String(length=20), nullable=False),
    sa.Column('contact', sa.String(length=200), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('phone', sa.String(length=60), nullable=False),
    sa.Column('site', sa.String(length=300), nullable=False),
    sa.Column('address', sa.String(length=300), nullable=False),
    sa.Column('sells', sa.Text(), nullable=False),
    sa.Column('notes', sa.Text(), nullable=False),
    sa.Column('archived', sa.Boolean(), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name='fk_suppliers_user', ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('budget_requests',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('budget_id', sa.Integer(), nullable=False),
    sa.Column('supplier_id', sa.Integer(), nullable=True),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('how', sa.String(length=8), nullable=False),
    sa.Column('state', sa.String(length=10), nullable=False),
    sa.Column('item_ids', sa.JSON(), nullable=False),
    sa.Column('subject', sa.String(length=300), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('due', sa.Date(), nullable=True),
    sa.Column('sent_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('sent_by_id', sa.Integer(), nullable=True),
    sa.Column('sent_sha', sa.String(length=64), nullable=False),
    sa.Column('message_id', sa.String(length=300), nullable=False),
    sa.Column('reminded_at', quanta.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('reply', sa.JSON(), nullable=True),
    sa.Column('proposal', sa.JSON(), nullable=True),
    sa.Column('answered_at', quanta.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('filename', sa.String(length=255), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('media_type', sa.String(length=100), nullable=False),
    sa.ForeignKeyConstraint(['budget_id'], ['budgets.id'], name='fk_budget_requests_budget', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['sent_by_id'], ['users.id'], name='fk_budget_requests_user', ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id'], name='fk_budget_requests_supplier', ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('budget_requests', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_budget_requests_budget_id'), ['budget_id'], unique=False)

    op.create_table('supplier_stars',
    sa.Column('supplier_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id'], name='fk_supplier_stars_supplier', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_supplier_stars_user', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('supplier_id', 'user_id')
    )
    with op.batch_alter_table('budget_prices', schema=None) as batch_op:
        batch_op.add_column(sa.Column('request_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_budget_prices_request', 'budget_requests', ['request_id'], ['id'], ondelete='SET NULL')



def downgrade() -> None:
    with op.batch_alter_table('budget_prices', schema=None) as batch_op:
        batch_op.drop_constraint('fk_budget_prices_request', type_='foreignkey')
        batch_op.drop_column('request_id')

    op.drop_table('supplier_stars')
    with op.batch_alter_table('budget_requests', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_budget_requests_budget_id'))

    op.drop_table('budget_requests')
    op.drop_table('suppliers')
