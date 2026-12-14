"""Instruments read by the app

Revision ID: b2e4a6c8d0f3
Revises: a1d3f5b7c9e2
Create Date: 2026-12-13 21:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db


revision: str = 'b2e4a6c8d0f3'
down_revision: str | None = 'a1d3f5b7c9e2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('instruments',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('lab_id', sa.Integer(), nullable=False),
    sa.Column('equipment_id', sa.Integer(), nullable=True),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('dialect', sa.String(length=20), nullable=False),
    sa.Column('where', sa.String(length=8), nullable=False),
    sa.Column('conn', sa.JSON(), nullable=False),
    sa.Column('quantities', sa.JSON(), nullable=False),
    sa.Column('identity', sa.String(length=120), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['lab_id'], ['labs.id'], name='fk_instruments_lab', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['equipment_id'], ['equipment.id'], name='fk_instruments_equipment', ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'))
    op.create_index('ix_instruments_lab_id', 'instruments', ['lab_id'])
    op.create_index('ix_instruments_equipment_id', 'instruments', ['equipment_id'])
    op.create_table('instrument_feeds',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('instrument_id', sa.Integer(), nullable=False),
    sa.Column('channel_id', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.String(length=100), nullable=False),
    sa.Column('every', sa.Integer(), nullable=False),
    sa.Column('last_at', quanta.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('error', sa.String(length=300), nullable=False),
    sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], name='fk_instrument_feeds_instrument', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['channel_id'], ['sensor_channels.id'], name='fk_instrument_feeds_channel', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'))
    op.create_index('ix_instrument_feeds_instrument_id', 'instrument_feeds', ['instrument_id'])
    op.create_index('ix_instrument_feeds_channel_id', 'instrument_feeds', ['channel_id'])
    op.create_table('measures',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('instrument_id', sa.Integer(), nullable=True),
    sa.Column('lab_id', sa.Integer(), nullable=True),
    sa.Column('instrument', sa.String(length=100), nullable=False),
    sa.Column('identity', sa.String(length=120), nullable=False),
    sa.Column('quantity', sa.String(length=100), nullable=False),
    sa.Column('text', sa.String(length=40), nullable=False),
    sa.Column('value', sa.Float(), nullable=False),
    sa.Column('unit', sa.String(length=20), nullable=False),
    sa.Column('stable', sa.Boolean(), nullable=True),
    sa.Column('raw', sa.Text(), nullable=False),
    sa.Column('via', sa.String(length=8), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=True),
    sa.Column('at', quanta.db.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['instrument_id'], ['instruments.id'], name='fk_measures_instrument', ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['lab_id'], ['labs.id'], name='fk_measures_lab', ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_measures_user', ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'))
    for c in ('instrument_id', 'lab_id', 'user_id', 'at'):
        op.create_index(f'ix_measures_{c}', 'measures', [c])


def downgrade() -> None:
    op.drop_table('measures')
    op.drop_table('instrument_feeds')
    op.drop_table('instruments')
