"""Watched folders

Revision ID: e7b9d1f3a5c6
Revises: d6a8c0e2f4b5
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

import quanta.db

revision: str = 'e7b9d1f3a5c6'
down_revision: Union[str, Sequence[str], None] = 'd6a8c0e2f4b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

WHEN = quanta.db.UTCDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        'watched_folders',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('lab_id', sa.Integer(), sa.ForeignKey('labs.id', ondelete='CASCADE', name='fk_watched_folders_lab_id'), nullable=False),
        sa.Column('equipment_id', sa.Integer(), sa.ForeignKey('equipment.id', ondelete='SET NULL', name='fk_watched_folders_equipment_id')),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL', name='fk_watched_folders_user_id')),
        sa.Column('mode', sa.String(10), nullable=False),
        sa.Column('path', sa.String(1000), nullable=False, server_default=''),
        sa.Column('token_hash', sa.String(64), nullable=False, server_default=''),
        sa.Column('pattern', sa.String(300), nullable=False, server_default=''),
        sa.Column('quiet', sa.Integer(), nullable=False, server_default='30'),
        sa.Column('share', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('take_old', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('started', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('last_seen', WHEN),
        sa.Column('error', sa.String(300), nullable=False, server_default=''),
        sa.Column('created_at', WHEN, nullable=False),
    )
    op.create_index('ix_watched_folders_lab_id', 'watched_folders', ['lab_id'])
    op.create_index('ix_watched_folders_token_hash', 'watched_folders', ['token_hash'])
    op.create_table(
        'watched_files',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('folder_id', sa.Integer(), sa.ForeignKey('watched_folders.id', ondelete='CASCADE', name='fk_watched_files_folder_id'), nullable=False),
        sa.Column('path', sa.String(1000), nullable=False),
        sa.Column('size', sa.BigInteger(), nullable=False),
        sa.Column('mtime', sa.BigInteger(), nullable=False),
        sa.Column('skew', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('since', WHEN, nullable=False),
        sa.Column('state', sa.String(10), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False, server_default=''),
        sa.Column('error', sa.String(300), nullable=False, server_default=''),
        sa.Column('dataset_id', sa.Integer(), sa.ForeignKey('datasets.id', ondelete='SET NULL', name='fk_watched_files_dataset_id')),
        sa.Column('updated_at', WHEN, nullable=False),
    )
    op.create_index('ix_watched_files_folder_id', 'watched_files', ['folder_id'])


def downgrade() -> None:
    op.drop_table('watched_files')
    op.drop_table('watched_folders')
