"""notebook: electronic signatures (author and witness) with optional RFC 3161 timestamp

Revision ID: d9f1a2b3c4e5
Revises: c3a8e5f17b42
Create Date: 2026-12-08 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db

revision: str = 'd9f1a2b3c4e5'
down_revision: str | None = 'c3a8e5f17b42'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'entry_signatures',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('revision_number', sa.Integer(), nullable=False),
        sa.Column('revision_hash', sa.String(length=64), nullable=False),
        sa.Column('role', sa.String(length=10), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False, server_default='signed'),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('username', sa.String(length=64), nullable=False),
        sa.Column('full_name', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('meaning', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('note', sa.String(length=500), nullable=False, server_default=''),
        sa.Column('requested_by_id', sa.Integer(), nullable=True),
        sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column('signed_at', quanta.db.UTCDateTime(timezone=True), nullable=True),
        sa.Column('sig_hash', sa.String(length=64), nullable=False, server_default=''),
        sa.Column('tsa_url', sa.String(length=300), nullable=False, server_default=''),
        sa.Column('tsa_token', sa.LargeBinary(), nullable=True),
        sa.Column('tsa_time', quanta.db.UTCDateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['entry_id'], ['entries.id'], name='fk_entry_signatures_entry_id_entries', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_entry_signatures_user_id_users', ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name='fk_entry_signatures_requested_by_id_users',
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_entry_signatures_entry_id', 'entry_signatures', ['entry_id'])


def downgrade() -> None:
    op.drop_index('ix_entry_signatures_entry_id', table_name='entry_signatures')
    op.drop_table('entry_signatures')
