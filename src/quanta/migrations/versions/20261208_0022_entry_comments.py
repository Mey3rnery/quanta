"""notebook: comments under entries

Revision ID: e4b7c9d2a1f6
Revises: d9f1a2b3c4e5
Create Date: 2026-12-08 21:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db

revision: str = 'e4b7c9d2a1f6'
down_revision: str | None = 'd9f1a2b3c4e5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'entry_comments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('revision_number', sa.Integer(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['entry_id'], ['entries.id'], name='fk_entry_comments_entry_id_entries', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_entry_comments_user_id_users', ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_entry_comments_entry_id', 'entry_comments', ['entry_id'])


def downgrade() -> None:
    op.drop_index('ix_entry_comments_entry_id', table_name='entry_comments')
    op.drop_table('entry_comments')
