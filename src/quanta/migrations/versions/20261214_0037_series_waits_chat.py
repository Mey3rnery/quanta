"""Bookings that repeat, waiting for a slot, reactions and pinned messages in the chat

Revision ID: 91d7c30be5f4
Revises: 2c9e5fa81b47
Create Date: 2026-12-14 15:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db

revision: str = '91d7c30be5f4'
down_revision: str | None = '2c9e5fa81b47'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('booking_waits',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('equipment_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('start', quanta.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('end', quanta.db.UTCDateTime(timezone=True), nullable=False),
    sa.Column('told_at', quanta.db.UTCDateTime(timezone=True), nullable=True),
    sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['equipment_id'], ['equipment.id'], name='fk_booking_waits_equipment', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_booking_waits_user', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_booking_waits_equipment_id'), 'booking_waits', ['equipment_id'], unique=False)
    op.create_table('message_reactions',
    sa.Column('message_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('emoji', sa.String(length=16), nullable=False),
    sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['message_id'], ['messages.id'], name='fk_message_reactions_message', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_message_reactions_user', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('message_id', 'user_id', 'emoji')
    )
    with op.batch_alter_table('bookings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('series', sa.String(length=32), nullable=True))
        batch_op.create_index(batch_op.f('ix_bookings_series'), ['series'], unique=False)
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.add_column(sa.Column('pinned_at', quanta.db.UTCDateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('messages', schema=None) as batch_op:
        batch_op.drop_column('pinned_at')
    with op.batch_alter_table('bookings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_bookings_series'))
        batch_op.drop_column('series')
    op.drop_table('message_reactions')
    op.drop_index(op.f('ix_booking_waits_equipment_id'), table_name='booking_waits')
    op.drop_table('booking_waits')
