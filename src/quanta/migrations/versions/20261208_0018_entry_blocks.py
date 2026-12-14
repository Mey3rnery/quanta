"""notebook: block editor (blocks on revisions), entry templates, notebook files

Revision ID: 9d41f6c2e8a7
Revises: 7c3e2a91b0d4
Create Date: 2026-12-08 13:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db

revision: str = '9d41f6c2e8a7'
down_revision: str | None = '7c3e2a91b0d4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('revisions') as b:
        b.add_column(sa.Column('blocks', sa.Text(), nullable=False, server_default=''))
    op.create_table(
        'entry_templates',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('description', sa.String(length=300), nullable=False, server_default=''),
        sa.Column('icon', sa.String(length=8), nullable=False, server_default=''),
        sa.Column('blocks', sa.Text(), nullable=False),
        sa.Column('tags', sa.String(length=300), nullable=False, server_default=''),
        sa.Column('shared', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_by_id', sa.Integer(), nullable=True),
        sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
        sa.Column('updated_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name='fk_entry_templates_created_by_id_users',
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'notebook_files',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('filename', sa.String(length=255), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('media_type', sa.String(length=100), nullable=False),
        sa.Column('uploaded_by_id', sa.Integer(), nullable=True),
        sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], name='fk_notebook_files_uploaded_by_id_users',
                                ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_notebook_files_sha256', 'notebook_files', ['sha256'])


def downgrade() -> None:
    op.drop_index('ix_notebook_files_sha256', table_name='notebook_files')
    op.drop_table('notebook_files')
    op.drop_table('entry_templates')
    with op.batch_alter_table('revisions') as b:
        b.drop_column('blocks')
